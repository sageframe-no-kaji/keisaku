"""The per-project state file: `.keisaku.json` at the project root.

Regenerated, never hand-edited: a lockfile-style artifact. Shape:
``{"keisaku": <state-file-version>, "works": [<record>, ...]}``. This module
owns that envelope, so the writer (refresh) and the readers (aggregate, the
faces) share one home for its shape.

**No hot layer.** The file holds cold facts and judgments only. `state` is
never written, a headline only when authored, and the closeout contract's
flags not at all: the state-summary block is the one home of the hot layer,
and every reader derives it live (`overlay.py`).
"""

import fcntl
import json
import os
import tempfile
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from keisaku.ingest.closeout import is_closeout_issue
from keisaku.models import (
    NOT_PERSISTED,
    WorkRecord,
    dump_record,
    field_key,
    is_empty_declaration,
)

STATE_FILENAME = ".keisaku.json"

# The state file's envelope version, separate from `models.SPEC_VERSION`,
# which versions the projections.
STATE_FILE_VERSION = 1


def state_file_path(repo_root: Path) -> Path:
    """The `.keisaku.json` path for a project root."""
    return repo_root / STATE_FILENAME


# The folders this thread holds a lock on, by device and inode.
_held = threading.local()


@contextmanager
def state_edit(path: Path) -> Iterator[None]:
    """Serialize a read, merge, and replace of the file at `path` across
    editor and refresh processes.

    Locks the real folder the file lives in: `path` with every symbolic
    link resolved, its final component included, which is the folder an
    atomic write replaces the file in (`write_atomically`). Its inode
    survives the replacement, and the lock needs no bookkeeping files in
    the project. A lock is one folder however the path to it is spelled:
    a thread that already holds the lock on that folder, by device and
    inode, does not take it a second time (a second open of the folder
    would wait on the first forever), and every other holder still waits.
    """
    fd = os.open(path.resolve().parent, os.O_RDONLY)
    try:
        stat = os.fstat(fd)
        folder = (stat.st_dev, stat.st_ino)
        held: set[tuple[int, int]] = getattr(_held, "folders", None) or set()
        _held.folders = held
        if folder in held:
            yield
            return
        fcntl.flock(fd, fcntl.LOCK_EX)
        held.add(folder)
        try:
            yield
        finally:
            held.discard(folder)
    finally:
        os.close(fd)


class StateFileError(ValueError):
    """A state file that exists but cannot be read as an envelope: it cannot
    be opened or decoded, is not JSON, or is JSON of another shape; or, for
    a writer, one holding a record that keisaku would have to change in
    order to rewrite it. `reason` says which, in a few words for the drift
    report. Nothing ever rewrites a file that raised this: the file is
    someone's judgments, kept as it is for recovery."""

    def __init__(self, path: Path, reason: str) -> None:
        super().__init__(f"unreadable state file {path}: {reason}")
        self.reason = reason


class RepeatedKeyError(ValueError):
    """A JSON object that names one key twice. A decoder keeps only the
    last, so what the person wrote is no longer what is read."""

    def __init__(self, key: str) -> None:
        super().__init__(f"the key {key!r} appears twice in one object")
        self.key = key


def _unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """An `object_pairs_hook` that refuses an object naming a key twice,
    before the decoder collapses it."""
    seen: set[str] = set()
    for key, _ in pairs:
        if key in seen:
            raise RepeatedKeyError(key)
        seen.add(key)
    return dict(pairs)


def decode_json(text: str) -> Any:
    """Decode JSON text exactly as written, or raise ValueError: a syntax
    error, a key repeated in one object (`RepeatedKeyError`), a number past
    the interpreter's digit limit, or nesting deeper than the decoder goes.
    The interpreter's limits are left as they are; such a text is not read."""
    try:
        return json.loads(text, object_pairs_hook=_unique_keys)
    except RecursionError as exc:
        raise ValueError("nested too deeply to read") from exc


def read_state_file(path: Path) -> dict[str, Any] | None:
    """Read the raw envelope dict, or None if the file does not exist.

    Returns the raw dict (not a model) because the merge lifts editorial
    fields off it verbatim: it must see what is actually on disk, hand edits
    included. The text is decoded exactly as written (`decode_json`): an
    object that names a key twice, which a plain decoder would silently
    collapse, makes the file unreadable. The envelope's shape is checked here, at the boundary: an
    object holding a `works` list and, optionally, this envelope's version
    number under `keisaku`, and nothing else, which is exactly what the
    writer writes. Anything else (no `works`, another key beside it, another
    version) may hold someone's judgments in a shape keisaku does not know,
    so it is not read as an envelope at all. The records in `works` are not
    checked here, so a reader can keep the valid ones beside an invalid one
    (`read_state_for_rewrite` checks them for a writer). Raises
    StateFileError for a file that is not such an envelope.
    """
    if not path.exists():
        return None
    try:
        data = decode_json(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise StateFileError(path, exc.strerror or type(exc).__name__) from exc
    except UnicodeDecodeError as exc:
        raise StateFileError(path, "not UTF-8") from exc
    except json.JSONDecodeError as exc:
        raise StateFileError(path, exc.msg) from exc
    except ValueError as exc:  # a repeated key, a number or a nesting past a limit
        raise StateFileError(path, str(exc)) from exc
    if not isinstance(data, dict):
        raise StateFileError(path, "not a JSON object")
    if "works" not in data:
        raise StateFileError(path, "no works list")
    if not isinstance(data["works"], list):
        raise StateFileError(path, "works is not a list")
    version = data.get("keisaku", STATE_FILE_VERSION)
    if type(version) is not int or version != STATE_FILE_VERSION:
        raise StateFileError(path, f"envelope version {version!r}, not {STATE_FILE_VERSION}")
    if unknown := sorted(set(data) - {"keisaku", "works"}):
        raise StateFileError(path, f"unknown envelope key {', '.join(map(repr, unknown))}")
    return data


def _same_scalar(given: Any, kept: Any) -> bool:
    """Whether a value read from a file comes out of the model as the same
    JSON value. A whole number written as `4.0` is the number 4; text is
    not a number, and true is not 1."""
    numbers = (int, float)
    if isinstance(given, bool) or isinstance(kept, bool):
        return type(given) is type(kept) and given == kept
    if isinstance(given, numbers) and isinstance(kept, numbers):
        return bool(given == kept)
    return type(given) is type(kept) and given == kept


def _not_kept(given: Any, kept: Any, where: str) -> tuple[list[str], list[str]]:
    """Compare a value as written in a file with the same value read into
    the model and dumped again. Returns the paths of keys the dump does not
    carry, and of values it carries in another form. A key written as null
    is the same as one left out; a key the dump adds (a default the model
    fills in) loses nothing."""
    if isinstance(given, dict):
        if not isinstance(kept, dict):
            return [], [where]
        dropped: list[str] = []
        changed: list[str] = []
        for key, value in given.items():
            path = f"{where}.{key}" if where else str(key)
            if value is None:
                continue
            if key not in kept:
                dropped.append(path)
                continue
            more_dropped, more_changed = _not_kept(value, kept[key], path)
            dropped += more_dropped
            changed += more_changed
        return dropped, changed
    if isinstance(given, list):
        if not isinstance(kept, list) or len(given) != len(kept):
            return [], [where]
        dropped, changed = [], []
        for index, (value, out) in enumerate(zip(given, kept, strict=True)):
            more_dropped, more_changed = _not_kept(value, out, f"{where}[{index}]")
            dropped += more_dropped
            changed += more_changed
        return dropped, changed
    return ([], []) if _same_scalar(given, kept) else ([], [where])


def _as_written(work: dict[str, Any]) -> dict[str, Any]:
    """A raw record with the forms the file may use for the same content
    made plain: a top-level null or empty list or mapping is a judgment not
    made, and `provenance` is another name for `_keisaku`."""
    plain = {k: v for k, v in work.items() if not (v is None or is_empty_declaration(v))}
    alias = field_key("provenance")
    if "provenance" in plain and alias not in plain:
        plain[alias] = plain.pop("provenance")
    return plain


def lost_in_rewrite(work: dict[str, Any], record: WorkRecord) -> tuple[list[str], list[str]]:
    """What reading `work` into `record` lost: the paths of keys the model
    does not carry, at any depth, and of values it carries in another
    form. Every field is compared, the never-persisted ones included, so a
    key the model does not know is found wherever it is; a mapping the
    record keeps open (`extra`, the provenance's `sources` and
    `derived_defaults`) is carried as written and loses nothing."""
    kept = record.model_dump(mode="json", by_alias=True, exclude_none=True)
    return _not_kept(_as_written(work), kept, "")


def unwritable(record: WorkRecord) -> str | None:
    """Why the model cannot serialise `record` at all (a value nested past
    the serialiser's depth, say), or None. A record that validates but
    cannot be written out would stop every projection that carries it, so
    a reader leaves it out and reports it instead."""
    try:
        json.dumps(record.model_dump(mode="json", by_alias=True))
    except (ValueError, RecursionError) as exc:
        return str(exc) or type(exc).__name__
    return None


def _paths(paths: list[str]) -> str:
    return ", ".join(map(repr, paths))


def rewrite_problem(work: Any) -> str | None:
    """Why rewriting a raw record would lose or change part of it, or None:
    it is not a record, it does not validate (a value of the wrong type or
    shape at any level, an incomplete `_keisaku`), or reading it into the
    record and writing it out again would not reproduce it
    (`lost_in_rewrite`): a key the record does not declare, at any depth,
    or a value the model would store in another form.

    What a rewrite then does by design is not a loss: it leaves out the
    fields that are never persisted (`models.NOT_PERSISTED`, `state`
    among them) and the state-summary contract's flags, and it fills in a
    default the model gives (an edge's `edge_class`, a `documents` edge's
    strength)."""
    if not isinstance(work, dict):
        return f"an entry is not a record: {work!r:.40}"
    name = work.get("id", "?")
    try:
        record = WorkRecord.model_validate(work)
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(part) for part in first["loc"])
        return f"record {name!r} is not valid at {where}: {first['msg']}"
    try:
        dropped, changed = lost_in_rewrite(work, record)
    except (ValueError, RecursionError) as exc:  # the model cannot write it out at all
        return f"record {name!r} cannot be written out again: {exc}"
    if dropped:
        return f"record {name!r} has a key keisaku does not know: {_paths(sorted(dropped))}"
    if changed:
        return f"record {name!r} has a value keisaku would write in another form: {_paths(changed)}"
    return None


def read_state_for_rewrite(path: Path) -> dict[str, Any] | None:
    """`read_state_file` for a writer that will replace the file: also
    checks every record in it is one keisaku can carry through a rewrite
    unchanged (`rewrite_problem`). A file that is not is someone's
    judgments in a shape keisaku cannot read whole, so it raises
    StateFileError and the writer leaves it as it is. A reader that only
    reads uses `read_state_file`, which keeps the valid records beside an
    invalid one."""
    envelope = read_state_file(path)
    for work in (envelope or {}).get("works") or []:
        if (problem := rewrite_problem(work)) is not None:
            raise StateFileError(path, problem)
    return envelope


def read_works(envelope: dict[str, Any] | None) -> list[dict[str, Any]]:
    """The envelope's raw work dicts, any `state` dropped. The writer never
    puts the hot layer in the file, so a `state` found there was put in by
    hand, and no reader may mistake it for the live block. Non-dict entries
    pass through for the caller's validation to flag.
    """
    works: list[Any] = (envelope or {}).get("works") or []
    return [
        {k: v for k, v in work.items() if k != "state"} if isinstance(work, dict) else work
        for work in works
    ]


def persisted_dump(record: WorkRecord) -> dict[str, Any]:
    """A record as the state file carries it: `dump_record` less the
    never-persisted fields and less the closeout contract's flags, which are
    read live. The derivation records no headline default, so a headline on
    a record headed for the file is always a judgment and is kept.
    """
    data = {k: v for k, v in dump_record(record).items() if k not in NOT_PERSISTED}
    provenance = data.get("_keisaku")
    if isinstance(provenance, dict):
        issues = provenance.get("contract_issues") or []
        provenance["contract_issues"] = [i for i in issues if not is_closeout_issue(i)]
    return data


def _render(records: list[WorkRecord]) -> str:
    envelope = {
        "keisaku": STATE_FILE_VERSION,
        "works": [persisted_dump(r) for r in records],
    }
    return json.dumps(envelope, indent=2, ensure_ascii=False) + "\n"


def write_atomically(path: Path, text: str) -> None:
    """Write via a temp file in the same directory, then `os.replace` onto the
    target: a reader never sees a truncated or half-written file, and the temp
    file never outlives the call. The file lands 0644: mkstemp creates it 0600
    and `os.replace` keeps the mode, which would hide the file from a reader
    running as another user.

    The target is `path` with its links resolved, the file `state_edit`
    locks the folder of: a manifest or state file reached through a link
    is written where it really is, and the link stays a link.
    """
    path = path.resolve()
    handle, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as fh:
            os.fchmod(fh.fileno(), 0o644)
            fh.write(text)
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def write_state_file(path: Path, records: list[WorkRecord]) -> None:
    """Write the envelope for a list of records, atomically."""
    write_atomically(path, _render(records))


def _sans_generated_at(envelope: dict[str, Any]) -> dict[str, Any]:
    """The envelope with every record's `_keisaku.generated_at` dropped: the
    wall-clock stamp sits outside the content."""
    works = []
    for work in envelope.get("works") or []:
        if isinstance(work, dict) and isinstance(work.get("_keisaku"), dict):
            provenance = {k: v for k, v in work["_keisaku"].items() if k != "generated_at"}
            work = {**work, "_keisaku": provenance}
        works.append(work)
    return {**envelope, "works": works}


def write_state_file_if_changed(path: Path, records: list[WorkRecord]) -> bool:
    """Write the envelope only when its content differs from the file on disk,
    ignoring `generated_at`. Every derivation stamps a fresh clock, so an
    unconditional write would dirty every project's state file on every
    regeneration. Returns whether it wrote. The write is atomic.
    """
    text = _render(records)
    existing = read_state_file(path)
    if existing is not None and _sans_generated_at(existing) == _sans_generated_at(
        json.loads(text)
    ):
        return False
    write_atomically(path, text)
    return True
