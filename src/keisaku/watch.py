"""`keisaku watch`: regenerate the projections when a hot source changes,
then run one command.

The optional long-running trigger. It sits on the hot sources (each
project's state-summary file and state file, and the manifest), and when one
changes it writes the three projections through `emit_projections` and runs
one command the operator configures, with the projections' paths in its
environment. Keisaku knows nothing about where that command sends anything:
no network code lives here, and keisaku holds no address and no credential.

It lives behind the `watch` extra (loguru, watchdog); the command line
imports this module only when the `watch` command runs.
"""

import contextlib
import os
import select
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from fnmatch import fnmatch
from pathlib import Path
from types import FrameType, TracebackType
from typing import Protocol

from loguru import logger
from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers import Observer
from watchdog.observers.api import BaseObserver, ObservedWatch

from keisaku.emit import Emission, emit_projections, projection_paths
from keisaku.ingest.closeout import PROCESS_ROOTS
from keisaku.manifest import KeisakuManifest, load_manifest
from keisaku.refresh import refresh_all
from keisaku.statefile import state_file_path

LOG_LEVEL_ENV = "KEISAKU_LOG_LEVEL"
STATUS_PATH_ENV = "KEISAKU_STATUS_PATH"
AGGREGATE_DIR_ENV = "KEISAKU_AGGREGATE_DIR"
GENERATED_AT_ENV = "KEISAKU_GENERATED_AT"

# The Kamae 6 filename the state-summary block is found by, when a project
# declares no `contract_path`; and the mark a file-sync tool puts in the name
# of a conflict copy, a file nobody chose.
K6_PATTERN = "kamae-6-*-state-memory.md"
CONFLICT_MARK = ".sync-conflict-"

# How long the event-mode loop sleeps when nothing is pending: the latency a
# change pays on top of the debounce window before the loop notices the flag
# the observer thread set.
IDLE_TICK = 1.0

# The watchdog event types that mean "this path's content or presence moved".
# `opened` and `closed_no_write` (inotify) are reads, and keisaku's own
# regeneration reads every Kamae 6, so counting them would loop forever.
_COUNTED = frozenset({"created", "deleted", "modified", "moved", "closed", "attrib"})

# Exit codes reported for a command that never produced its own, by the
# shell's conventions: 124 for a timeout (as coreutils `timeout`), 127 for
# "could not run".
TIMEOUT_CODE = 124
SPAWN_FAILED_CODE = 127
# A command skipped or killed because a stop was requested under --once:
# 128 + SIGTERM.
ABORTED_CODE = 143

# How often a stoppable wait on the command checks for the stop request.
_ABORT_POLL = 0.05

_LOG_FORMAT = "{time:YYYY-MM-DD HH:mm:ss} | {level: <7} | {message}"


# ── The stop request ────────────────────────────────────────────────────────


class StopFlag(Protocol):
    """What the loop and the command's wait read: whether a stop was asked
    for, and a sleep that a stop request cuts short. `threading.Event` fits
    it; the command line uses `StopRequest`, which a signal handler may set."""

    def is_set(self) -> bool: ...  # pragma: no cover - protocol

    def wait(self, timeout: float | None = None) -> bool: ...  # pragma: no cover - protocol


class StopRequest:
    """A stop that a signal handler can request without blocking.

    Python runs a signal handler on the main thread, between two steps of
    whatever that thread is doing, and the watch's main thread spends its
    time inside `wait`. A handler that took a lock could interrupt the
    thread while it holds that very lock, and wait for it forever: the
    process would then ignore every later signal too. `threading.Event`
    takes such a lock in both `set` and `wait`.

    So `request` takes no lock and calls nothing that can block: it sets a
    plain attribute and writes one byte to a non-blocking pipe. `wait`
    sleeps in `select` on the pipe's other end, so the byte ends the sleep
    at once, wherever in `wait` the signal landed. A stop, once requested,
    stays requested.
    """

    def __init__(self) -> None:
        self._requested = False
        self._read, self._write = os.pipe()
        os.set_blocking(self._read, False)
        os.set_blocking(self._write, False)

    def request(self) -> None:
        """Ask the watch to stop. Safe to call from a signal handler and
        from any thread."""
        self._requested = True
        write = self._write
        if write < 0:
            return  # closed: nothing is waiting any more
        # A full pipe already holds a byte, which is all a waiter needs.
        with contextlib.suppress(OSError):
            os.write(write, b"\0")

    def handle(self, _signum: int, _frame: FrameType | None) -> None:
        """The signal handler: request the stop, and nothing else."""
        self.request()

    def is_set(self) -> bool:
        return self._requested

    def wait(self, timeout: float | None = None) -> bool:
        """Sleep up to `timeout` seconds (None: until a request), returning
        early when a stop is requested. True when one has been."""
        if self._requested:
            return True
        if self._read >= 0:
            # A signal during select runs its handler, which writes the byte,
            # and select is resumed and sees it (PEP 475).
            select.select([self._read], [], [], timeout)
        return self._requested

    def close(self) -> None:
        """Release the pipe. Restore the signal handlers first: a request
        after this writes nothing."""
        read, write = self._read, self._write
        self._read = self._write = -1
        for fd in (read, write):
            if fd >= 0:
                os.close(fd)

    def __enter__(self) -> "StopRequest":
        return self

    def __exit__(
        self,
        _type: type[BaseException] | None,
        _value: BaseException | None,
        _traceback: TracebackType | None,
    ) -> None:
        self.close()


def _stderr_sink(message: str) -> None:
    # Resolved at write time, not at configure time: whatever stderr the
    # process holds now (a test runner swaps it) is where the line goes.
    sys.stderr.write(message)
    sys.stderr.flush()


def configure_logging(level: str | None = None) -> None:
    """One stderr sink at `level`, else `KEISAKU_LOG_LEVEL`, else INFO. No
    log file: a service manager captures stderr. An unknown level name
    raises ValueError, a configuration error."""
    name = (level or os.environ.get(LOG_LEVEL_ENV) or "INFO").upper()
    logger.remove()
    logger.add(
        _stderr_sink,
        level=name,
        format=_LOG_FORMAT,
        colorize=False,
        backtrace=False,
        diagnose=False,  # never print local variable values into a log
    )


@dataclass
class Regeneration:
    """What one regeneration did: the unit `--once` and the loop both run."""

    paths: list[Path]
    generated_at: str
    after_code: int | None  # None: no command configured
    elapsed: float
    rows: int
    records: int
    refreshed: list[Path] = field(default_factory=list)
    refreshed_mtimes: dict[Path, int] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        """Projections written and the command (if any) exited 0."""
        return self.after_code in (None, 0)


def after_env(emission: Emission, out_dir: Path) -> dict[str, str]:
    """The command's environment: the watch's own, plus the status file's
    path, the output folder (`full.json` and `public.json` sit beside the
    status file), and the emission's `generated_at`."""
    out = out_dir.resolve()
    return {
        **os.environ,
        STATUS_PATH_ENV: str(out / "status.json"),
        AGGREGATE_DIR_ENV: str(out),
        GENERATED_AT_ENV: emission.status.generated_at,
    }


def _spawn(cmd: str, env: dict[str, str]) -> "subprocess.Popen[bytes]":
    """The one place the command is started: `/bin/sh -c`, stdio inherited,
    its own session."""
    return subprocess.Popen(cmd, shell=True, env=env, start_new_session=True)


def _kill_group(child: "subprocess.Popen[bytes]") -> None:
    with contextlib.suppress(ProcessLookupError):  # the group exited in the gap
        os.killpg(child.pid, signal.SIGKILL)
    child.wait()


def _wait(child: "subprocess.Popen[bytes]", timeout: float, abort: StopFlag | None) -> int | None:
    """The child's exit code, or None when `abort` was set first. Without an
    abort event this is a plain bounded wait (the loop lets a running
    command finish); with one, the wait checks it every few hundredths of a
    second."""
    if abort is None:
        return child.wait(timeout=timeout)
    deadline = time.monotonic() + timeout
    while not abort.is_set():
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise subprocess.TimeoutExpired(child.args, timeout)
        try:
            return child.wait(timeout=min(_ABORT_POLL, remaining))
        except subprocess.TimeoutExpired:
            continue
    return None


def run_after(
    cmd: str | None,
    env: dict[str, str],
    timeout: float,
    abort: StopFlag | None = None,
) -> int | None:
    """Run the post-regeneration command through `/bin/sh -c`, stdio
    inherited, bounded by `timeout` seconds. Returns its exit code, or None
    when no command is configured. Never raises: a non-zero exit, a timeout
    (reported as 124), or a spawn failure (127) is logged at error, because
    the projections it was told about are already on disk.

    The command runs in its own session, so a terminal's Ctrl-C reaches the
    watch and not the child (the watch then finishes waiting on it), and so
    a timeout kills the whole process group, never orphaning a grandchild
    the shell started. `abort` (set by `--once`'s signal handler) skips a
    command not yet started and kills a running one's group (143). However
    this returns or raises, no command is left running.
    """
    if not cmd:
        return None
    if abort is not None and abort.is_set():
        logger.error("watch: stop requested; after-command not started")
        return ABORTED_CODE
    started = time.perf_counter()
    try:
        child = _spawn(cmd, env)
    except OSError as exc:
        logger.error("watch: after-command could not start: {}", exc)
        return SPAWN_FAILED_CODE
    try:
        code = _wait(child, timeout, abort)
    except subprocess.TimeoutExpired:
        _kill_group(child)
        logger.error("watch: after-command timed out after {}s and was killed", timeout)
        return TIMEOUT_CODE
    finally:
        if child.poll() is None:  # aborted, or an exception escaped the wait
            _kill_group(child)
    if code is None:
        logger.error("watch: stop requested; after-command killed")
        return ABORTED_CODE
    elapsed = time.perf_counter() - started
    if code == 0:
        logger.info("watch: after-command exited 0 in {:.2f}s", elapsed)
    else:
        logger.error("watch: after-command exited {} in {:.2f}s", code, elapsed)
    return code


def regenerate(
    manifest_path: Path,
    out_dir: Path,
    after: str | None,
    timeout: float,
    refresh: bool = False,
    abort: StopFlag | None = None,
) -> Regeneration:
    """Reload the manifest from disk, optionally refresh every project's
    state file (`--refresh`), emit the three projections, then run the
    command. Raises on a regeneration failure; the files on disk stay whole,
    because every projection write is a temporary file and a rename. The
    command's failure is reported in the result, never raised. Each step
    logs in order, so the log reads in sequence around the command's own
    output.
    """
    started = time.perf_counter()
    manifest = load_manifest(manifest_path)
    refreshed: list[Path] = []
    if refresh:
        report = refresh_all(manifest)
        refreshed = report.written
        for path, reason in report.failed:
            logger.error("watch: refresh failed for {} (left as it was): {}", path, reason)
        if report.no_git:
            logger.warning(
                "watch: refresh skipped {} entr(ies) with no git repository", len(report.no_git)
            )
        logger.info("watch: refreshed {} state file(s)", len(refreshed))
    # These exact versions are the ones emit will read. A newer edit made
    # during the emit or the command must still wake the loop.
    refreshed_mtimes = _mtimes(refreshed)
    emission = emit_projections(manifest, out_dir)
    elapsed = time.perf_counter() - started
    rows, records = len(emission.status.members), len(emission.full.records)
    logger.info(
        "watch: regenerated {} status rows, {} records in {:.2f}s -> {}",
        rows,
        records,
        elapsed,
        out_dir,
    )
    code = run_after(after, after_env(emission, out_dir), timeout, abort)
    return Regeneration(
        paths=emission.paths,
        generated_at=emission.status.generated_at,
        after_code=code,
        elapsed=elapsed,
        rows=rows,
        records=records,
        refreshed=refreshed,
        refreshed_mtimes=refreshed_mtimes,
    )


def run_once(
    manifest_path: Path,
    out_dir: Path,
    after: str | None,
    timeout: float,
    refresh: bool,
    stop: StopFlag | None = None,
) -> bool:
    """`--once`: one regeneration, one command, no loop. True when the
    projections were written and the command (if any) exited 0. A set
    `stop` (the command line's SIGTERM and SIGINT handler) skips or kills
    the command, so the process never exits leaving it running on its own."""
    try:
        result = regenerate(manifest_path, out_dir, after, timeout, refresh, stop)
    except Exception:
        logger.exception("watch: regeneration failed")
        return False
    return result.ok


# ── The watch set and the hot-source rule ───────────────────────────────────


@dataclass
class WatchSet:
    """What the watch subscribes to. `directories` are watched without
    recursion. `contract_files` are the state-summary files that exist or
    are declared. `k6_dirs` are the process folders (`ho-process/`, and
    `ho-process-private/` for the nested-private posture) of the projects
    that declare no `contract_path`, where a Kamae 6 appearing for the first
    time counts. `skipped` are project folders that do not exist or cannot be read.
    `editorial_files` are the writable projects' state files. Every path is
    absolute with its directory part resolved."""

    directories: set[Path]
    contract_files: set[Path]
    k6_dirs: set[Path]
    manifest: Path
    skipped: list[Path] = field(default_factory=list)
    entries: int = 0  # the project entries in the manifest it was resolved from
    editorial_files: set[Path] = field(default_factory=set)

    def pending(self) -> set[Path]:
        """Holder folders that did not exist at resolution. Their creation
        counts as a change, so the next resolution can watch them."""
        holders = {
            *self.k6_dirs,
            *(path.parent for path in self.contract_files | self.editorial_files),
        }
        return holders - self.directories


def _real(path: Path) -> Path:
    """`path` with its directory resolved and its name kept, so a symlinked
    temporary root (/var to /private/var, say) matches the paths the event
    backends report, without following a symlinked file to its target."""
    return path.parent.resolve() / path.name


def _nearest_existing(path: Path) -> Path:
    """`path`, or its nearest existing ancestor: the project folder at the
    latest, since a missing project folder is skipped before this is asked."""
    while not path.is_dir():
        path = path.parent
    return path


def resolve_watch_set(manifest: KeisakuManifest, manifest_path: Path) -> WatchSet:
    """Resolve the hot sources the way the closeout ingest finds them: a
    declared `contract_path` under the project folder, else a Kamae 6 under
    the project's process folders. Each project contributes its folder and
    the folder that holds, or will hold, its state-summary file (or that
    folder's nearest existing ancestor). A project folder that does not exist
    is skipped. The manifest's own folder is watched too. Shared folders are
    watched once.

    A read-only project's state file is not watched: keisaku ignores any
    state file in a read-only folder, so a change to one changes nothing.
    """
    manifest_file = _real(manifest_path.absolute())
    watch_set = WatchSet(
        directories={manifest_file.parent},
        contract_files=set(),
        k6_dirs=set(),
        manifest=manifest_file,
        entries=len(manifest.projects),
    )
    for entry in manifest.projects:
        root = entry.root()
        if entry.root_problem() is not None:
            watch_set.skipped.append(root)
            continue
        root = root.resolve()
        watch_set.directories.add(root)
        if not entry.read_only:
            watch_set.editorial_files.add(state_file_path(root))
        if entry.contract_path is not None:
            contract = _real(root / entry.contract_path)
            watch_set.contract_files.add(contract)
            watch_set.directories.add(_nearest_existing(contract.parent))
            continue
        for process_root in PROCESS_ROOTS:
            holder = root / process_root
            watch_set.k6_dirs.add(holder)
            watch_set.contract_files.update(_real(k6) for k6 in holder.glob(K6_PATTERN))
            watch_set.directories.add(_nearest_existing(holder))
    return watch_set


def is_ignored_name(name: str) -> bool:
    """The names never counted: a sync tool's conflict copy, and any dotfile
    (editor swap files, a sync tool's temporary files). Only a watched state
    file may have a dotfile name."""
    return CONFLICT_MARK in name or name.startswith(".")


def is_hot_source(path: Path, watch_set: WatchSet) -> bool:
    """Whether a changed path should trigger a regeneration: the manifest, a
    resolved state-summary or state file, a Kamae 6 inside a project's
    process folder, or the creation of a holder folder that did not exist
    yet. Everything else in the watched folders is ignored, a watched
    folder's own event included, unless a missing holder below it has
    started to appear."""
    path = _real(path)
    if path in watch_set.editorial_files:
        return CONFLICT_MARK not in path.name
    if is_ignored_name(path.name):
        return False
    if path == watch_set.manifest or path in watch_set.contract_files:
        return True
    if path.parent in watch_set.k6_dirs and fnmatch(path.name, K6_PATTERN):
        return True
    pending = watch_set.pending()
    if path in watch_set.directories:
        # A watched folder's own event is news only when it stands in for a
        # pending holder and the next step toward that holder now exists:
        # the macOS event backend drops a non-recursive watch's child-folder
        # creation and reports only the parent as modified.
        return any(
            path in held.parents and (path / held.relative_to(path).parts[0]).is_dir()
            for held in pending
        )
    return any(path == held or path in held.parents for held in pending)


def poll_snapshot(watch_set: WatchSet) -> dict[Path, int]:
    """The `--poll` view: `{path: mtime_ns}` over every existing
    state-summary file, every Kamae 6 inside a project's process folder,
    every state file, and the manifest. A file appearing, disappearing, or
    moving its mtime is a change."""
    candidates = {watch_set.manifest, *watch_set.contract_files}
    for k6_dir in watch_set.k6_dirs:
        candidates.update(_real(k6) for k6 in k6_dir.glob(K6_PATTERN))
    candidates = {path for path in candidates if not is_ignored_name(path.name)}
    candidates.update(path for path in watch_set.editorial_files if CONFLICT_MARK not in path.name)
    return _mtimes(candidates)


def _mtimes(paths: Iterable[Path]) -> dict[Path, int]:
    snapshot: dict[Path, int] = {}
    for path in paths:
        try:
            snapshot[path] = path.stat().st_mtime_ns
        except OSError:
            continue  # declared but absent, or gone between the glob and the stat
    return snapshot


# ── Change sources ──────────────────────────────────────────────────────────


class ChangeSource(Protocol):
    """Where "something hot changed" comes from. The loop owns the timing; a
    source only answers `drain()`: did anything qualifying happen since the
    last drain."""

    def start(self) -> None: ...  # pragma: no cover - protocol

    def stop(self) -> None: ...  # pragma: no cover - protocol

    def drain(self) -> bool: ...  # pragma: no cover - protocol

    def retarget(self, watch_set: WatchSet) -> None: ...  # pragma: no cover - protocol

    def accept_refresh(self, mtimes: dict[Path, int]) -> None: ...  # pragma: no cover - protocol


class PollSource:
    """`--poll SECONDS`: compare `poll_snapshot` at the interval, on the
    loop's own clock. No dependency, deterministic, and the path the tests
    drive."""

    def __init__(self, watch_set: WatchSet, interval: float, clock: Callable[[], float]) -> None:
        self.watch_set = watch_set
        self._interval = interval
        self._clock = clock
        self._snapshot: dict[Path, int] = {}
        self._last = 0.0

    def start(self) -> None:
        self._snapshot = poll_snapshot(self.watch_set)
        self._last = self._clock()

    def stop(self) -> None:
        """Nothing to release: the poll holds no thread or handle."""

    def drain(self) -> bool:
        now = self._clock()
        if now - self._last < self._interval:
            return False
        self._last = now
        snapshot = poll_snapshot(self.watch_set)
        changed = snapshot != self._snapshot
        self._snapshot = snapshot
        return changed

    def accept_refresh(self, mtimes: dict[Path, int]) -> None:
        self._snapshot.update(mtimes)

    def retarget(self, watch_set: WatchSet) -> None:
        # A new baseline: the regeneration that follows a resolution covers
        # anything that moved before it.
        self.watch_set = watch_set
        self._snapshot = poll_snapshot(watch_set)


class _Handler(FileSystemEventHandler):
    """Runs on the observer thread: filter and flag, nothing else."""

    def __init__(self, source: "WatchdogSource") -> None:
        super().__init__()
        self._source = source

    def on_any_event(self, event: FileSystemEvent) -> None:
        if event.event_type not in _COUNTED:
            return
        # A write-then-rename lands as `moved` with the real name in
        # dest_path; either end of an event can be the hot one.
        for raw in (event.src_path, event.dest_path):
            if raw:
                self._source.consider(Path(os.fsdecode(raw)))


class WatchdogSource:
    """The default mechanism: watchdog's native observer (FSEvents on macOS,
    inotify on Linux), one non-recursive watch per folder in the set."""

    def __init__(self, watch_set: WatchSet, observer: BaseObserver | None = None) -> None:
        self.watch_set = watch_set
        self._observer = observer if observer is not None else Observer()
        self._handler = _Handler(self)
        self._watches: dict[Path, ObservedWatch] = {}
        self._lock = threading.Lock()
        self._changes: set[Path] = set()
        self._refreshed: dict[Path, int] = {}

    def consider(self, path: Path) -> None:
        """Flag `path` if it is a hot source (called from the observer thread)."""
        if CONFLICT_MARK in path.name:
            logger.debug("watch: ignored conflict file {}", path)
            return
        if is_hot_source(path, self.watch_set):
            logger.debug("watch: change {}", path)
            with self._lock:
                self._changes.add(_real(path))

    def start(self) -> None:
        self._schedule(self.watch_set.directories)
        self._observer.start()

    def stop(self) -> None:
        self._observer.stop()
        self._observer.join(timeout=5.0)

    def drain(self) -> bool:
        with self._lock:
            changes, self._changes = self._changes, set()
        for path in changes:
            if path not in self._refreshed or _mtimes([path]) != {path: self._refreshed[path]}:
                self._refreshed.pop(path, None)
                return True
        return False

    def accept_refresh(self, mtimes: dict[Path, int]) -> None:
        self._refreshed.update(mtimes)

    def retarget(self, watch_set: WatchSet) -> None:
        current = set(self._watches)
        for directory in sorted(current - watch_set.directories):
            watch = self._watches.pop(directory)
            try:
                self._observer.unschedule(watch)
            except (KeyError, OSError) as exc:  # its emitter already went away
                logger.warning("watch: could not unwatch {}: {!r}", directory, exc)
        self.watch_set = watch_set
        self._refreshed = {
            p: t for p, t in self._refreshed.items() if p in watch_set.editorial_files
        }
        self._schedule(watch_set.directories - current)

    def _schedule(self, directories: set[Path]) -> None:
        for directory in sorted(directories):
            try:
                self._watches[directory] = self._observer.schedule(
                    self._handler, str(directory), recursive=False
                )
            except OSError as exc:  # deleted since resolution; the next resolution heals it
                logger.warning("watch: cannot watch {}: {}", directory, exc)


# ── The debounce ────────────────────────────────────────────────────────────


class Debouncer:
    """One deadline over an injectable monotonic clock: each qualifying
    event moves it to `now + window`; it fires once when it passes, then
    clears."""

    def __init__(self, window: float, clock: Callable[[], float]) -> None:
        self._window = window
        self._clock = clock
        self._deadline: float | None = None

    @property
    def dirty(self) -> bool:
        return self._deadline is not None

    def touch(self) -> None:
        self._deadline = self._clock() + self._window

    def due(self) -> bool:
        if self._deadline is None or self._clock() < self._deadline:
            return False
        self._deadline = None
        return True

    def wait(self, idle: float) -> float:
        """How long the loop may sleep: `idle`, or less when a deadline is near."""
        if self._deadline is None:
            return idle
        return max(0.0, min(idle, self._deadline - self._clock()))


# ── The loop ────────────────────────────────────────────────────────────────


class WatchConfigError(Exception):
    """A configuration error before the first regeneration: a manifest that
    does not load, an output folder inside a read-only project, an output
    folder that cannot be created. The command line turns it into exit code
    1."""


def _attempt(
    manifest_path: Path,
    out_dir: Path,
    after: str | None,
    timeout: float,
    refresh: bool,
    source: ChangeSource,
) -> None:
    # The watch never dies on data: a failed regeneration is logged, and the
    # next change tries again.
    try:
        result = regenerate(manifest_path, out_dir, after, timeout, refresh)
        if result.refreshed_mtimes:
            source.accept_refresh(result.refreshed_mtimes)
    except Exception:
        logger.exception("watch: regeneration failed")


def _reresolve(manifest_path: Path, current: WatchSet, source: ChangeSource) -> WatchSet | None:
    """Reload the manifest and resolve the set again; retarget the source
    when it moved. A broken save, or a manifest that has lost the `projects`
    key it had, keeps the previous set. An explicit empty list is a valid
    change: the last project was removed on purpose."""
    try:
        manifest = load_manifest(manifest_path)
    except (ValueError, OSError) as exc:  # half-saved, invalid, unreadable, mid-replace
        logger.error("watch: manifest failed to load; keeping the previous watch set: {}", exc)
        return None
    if current.entries and "projects" not in manifest.model_fields_set:
        # A zero-byte, comments-only, or truncated save has no projects key.
        # Removing the last project through an editor writes `projects: []`.
        logger.error(
            "watch: manifest has no project entries (was {}); keeping the previous watch set",
            current.entries,
        )
        return None
    fresh = resolve_watch_set(manifest, manifest_path)
    for root in fresh.skipped:
        if root not in current.skipped:
            logger.warning("watch: root missing {}", root)
    if fresh != current:
        source.retarget(fresh)
        logger.info("watch: watch set re-resolved — {} directories", len(fresh.directories))
    return fresh


def run_watch(
    manifest_path: Path,
    out_dir: Path,
    *,
    after: str | None,
    timeout: float,
    debounce: float,
    poll: float | None,
    refresh: bool,
    stop: StopFlag,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], object] | None = None,
    source: ChangeSource | None = None,
) -> None:
    """The long-running watch. Regenerates at startup, then after every
    debounced burst of hot-source changes, until `stop` is set; a
    regeneration in flight, and its command, finish first. Raises
    WatchConfigError only before the first regeneration. `clock`, `sleep`,
    and `source` can be injected, so the loop runs in tests without real
    time.
    """
    try:
        manifest = load_manifest(manifest_path)
        # The output folder is checked before anything is created: one
        # inside a read-only project is a configuration error, not a folder
        # to make and then leave empty.
        real = out_dir.resolve()
        projection_paths(manifest, real)
        real.mkdir(parents=True, exist_ok=True)
    except (ValueError, OSError) as exc:
        raise WatchConfigError(str(exc)) from exc

    watch_set = resolve_watch_set(manifest, manifest_path)
    for root in watch_set.skipped:
        logger.warning("watch: root missing {}", root)
    if source is None:
        source = PollSource(watch_set, poll, clock) if poll else WatchdogSource(watch_set)
    idle = poll or IDLE_TICK
    wait = sleep if sleep is not None else stop.wait
    logger.info(
        "watch: started — {} directories, {} contract files, {}, debounce {}s",
        len(watch_set.directories),
        len(watch_set.contract_files),
        f"polling every {poll}s" if poll else "filesystem events",
        debounce,
    )

    debouncer = Debouncer(debounce, clock)
    source.start()
    try:
        _attempt(manifest_path, out_dir, after, timeout, refresh, source)  # startup heals
        while not stop.is_set():
            if source.drain():
                debouncer.touch()
            if debouncer.due():
                fresh = _reresolve(manifest_path, watch_set, source)
                if fresh is not None:
                    watch_set = fresh
                    _attempt(manifest_path, out_dir, after, timeout, refresh, source)
                continue  # changes made during the regeneration are drained next pass
            wait(debouncer.wait(idle))
    finally:
        source.stop()
        logger.info("watch: stopped")
