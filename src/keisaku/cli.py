"""The keisaku command line: a thin typer layer over the engine.

Every command that needs the manifest finds it through
`manifest.locate_manifest`: the `--manifest` option, then `KEISAKU_MANIFEST`,
then `./keisaku.yaml`, then `~/.config/keisaku/keisaku.yaml`. When none is
found, the command says where it looked and suggests `keisaku init`.

The commands are the engine's own functions with a sentence of output each:
`refresh` writes state files, `status` reads, `aggregate` writes the three
projections, and `set` writes one judgment through the editorial path, the
same one the agent tool uses.
"""

import json
import os
import signal
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Annotated, Any, NoReturn

import typer

from keisaku import clock
from keisaku.editorial import write_editorial
from keisaku.emit import emit_projections
from keisaku.ingest.closeout import is_blocked, load_state_block
from keisaku.manifest import (
    MANIFEST_ENV,
    MANIFEST_FILENAME,
    MISSING,
    KeisakuManifest,
    ProjectEntry,
    load_manifest,
    locate_manifest,
    no_manifest_message,
    projections_dir,
)
from keisaku.manifest_edit import ManifestEditError, add_project, new_manifest
from keisaku.refresh import RefreshReport, refresh_all, resolve_repo_root, run_refresh
from keisaku.statefile import decode_json
from keisaku.status_projection import compose_status, family_names, status_row

app = typer.Typer(no_args_is_help=True)

_ManifestOption = Annotated[
    Path | None,
    typer.Option(
        "--manifest",
        metavar="FILE",
        help=f"The manifest to use. Default: ${MANIFEST_ENV}, then ./{MANIFEST_FILENAME}, "
        f"then ~/.config/keisaku/{MANIFEST_FILENAME}.",
    ),
]


@app.callback()
def main() -> None:
    """警策 keisaku: where each of your Ho System projects stands, derived from the
    documents the projects already keep.

    Start with `keisaku init`, register each project with `keisaku add PATH`,
    then run `keisaku refresh` and `keisaku status`.
    """


# ── Shared helpers ──────────────────────────────────────────────────────────


def _fail(message: str) -> NoReturn:
    typer.echo(f"keisaku: {message}", err=True)
    raise typer.Exit(1)


# The install line the README gives, with both extras.
TOOL_INSTALL = (
    'uv tool install --python ">=3.11" '
    '"keisaku[server,watch] @ git+https://github.com/sageframe-no-kaji/keisaku"'
)


def missing_extra(what: str, extra: str) -> str:
    """The message for a command whose optional dependencies are not
    installed: how to add them to a tool install, and to a checkout."""
    return (
        f"{what} needs the '{extra}' extra.\n"
        f"  Installed as a tool, install it again with the extras: {TOOL_INSTALL}\n"
        f"  In a checkout of the repository: uv sync --extra {extra}"
    )


def _manifest_file(explicit: Path | None) -> Path:
    """The manifest's path by the one lookup, or a helpful exit."""
    located = locate_manifest(explicit)
    if located is None:
        _fail(no_manifest_message())
    return located


def _load(explicit: Path | None) -> tuple[Path, KeisakuManifest]:
    """The manifest's path and its contents, or a helpful exit."""
    path = _manifest_file(explicit)
    try:
        return path, load_manifest(path)
    except ValueError as exc:
        hint = "" if path.exists() else f"\nRun `keisaku init {path.parent}` to write one there."
        _fail(f"{exc}{hint}")


# ── init and add ────────────────────────────────────────────────────────────


def _require_outside_read_only(path: Path) -> None:
    """Exit before writing `path` when the manifest found by the usual
    lookup registers a read-only project whose folder holds it. A manifest
    that cannot be read protects nothing and is reported by the commands
    that use it."""
    located = locate_manifest()
    if located is None or not located.is_file():
        return
    try:
        manifest = load_manifest(located)
    except ValueError:
        return
    try:
        manifest.require_writable_source(path)
    except ValueError as exc:
        _fail(f"{exc} ({located} registers it)")


@app.command()
def init(
    directory: Annotated[
        Path,
        typer.Argument(
            metavar="DIR",
            help="The folder to write keisaku.yaml in. Default: the current folder.",
            show_default=False,
        ),
    ] = Path("."),
) -> None:
    """Write a starter keisaku.yaml. Its comments explain each part.

    Refused inside a project that the manifest keisaku finds now registers
    as read-only: keisaku never writes into such a folder."""
    # Resolved before anything is checked or created: `..` after a folder
    # that does not exist yet would otherwise create it on the way.
    path = directory.expanduser().resolve() / MANIFEST_FILENAME
    _require_outside_read_only(path)
    try:
        new_manifest(path)
    except ManifestEditError as exc:
        _fail(f"{exc}; keisaku never overwrites a manifest. Edit the one that is there.")
    typer.echo(f"Wrote {path}.")
    located = locate_manifest()
    if located is not None and located.expanduser().resolve() == path.resolve():
        typer.echo("Next, register a project: keisaku add PATH")
        return
    typer.echo(
        f"keisaku finds it when you run commands in {path.parent}. From anywhere else, "
        f"pass --manifest {path} or set {MANIFEST_ENV}={path}."
    )
    typer.echo(f"Next, register a project: keisaku add PATH --manifest {path}")


def _as_written(folder: Path, manifest_dir: Path) -> str:
    """How a project path goes into the manifest. A path given with `~` or
    as an absolute path is written as given. A relative path was typed from
    the current folder, so it is written to mean the same from the
    manifest's folder: relative when the project sits under it, absolute
    otherwise."""
    if folder.is_absolute() or str(folder).startswith("~"):
        return str(folder)
    absolute = (Path.cwd() / folder).resolve()
    base = manifest_dir.resolve()
    if absolute.is_relative_to(base):
        return str(absolute.relative_to(base))
    return str(absolute)


def _join(items: Sequence[str]) -> str:
    if len(items) <= 2:
        return " and ".join(items)
    return ", ".join(items[:-1]) + f", and {items[-1]}"


def survey(root: Path, contract_path: Path | None = None) -> str:
    """One line on what keisaku can read in a project folder: a README, a
    git repository, a state-summary block, and which of them are missing."""
    found: list[str] = []
    missing: list[str] = []
    (found if (root / "README.md").is_file() else missing).append("a README.md")
    has_git = (resolve_repo_root(root) / ".git").exists()
    (found if has_git else missing).append("a git repository")
    block = load_state_block(root, contract_path).block
    if block is not None:
        stage = f" (stage {block.stage.value})" if block.stage else ""
        found.append(f"a state-summary block{stage}")
    else:
        missing.append("a state-summary block")
    line = f"Found {_join(found)}." if found else "Found nothing keisaku reads."
    if missing:
        line += f" Missing {_join(missing)}"
        if block is None:
            where = contract_path or "ho-process/kamae-6-<name>-state-memory.md"
            line += f"; keisaku looks for the block in {where}"
        line += "."
    return line


@app.command()
def add(
    path: Annotated[Path, typer.Argument(metavar="PATH", help="The project's folder.")],
    project_id: Annotated[
        str | None,
        typer.Option(
            "--id", metavar="ID", help="The project's id. Default: its folder name in kebab-case."
        ),
    ] = None,
    read_only: Annotated[
        bool,
        typer.Option(
            "--read-only",
            help="Never write into this folder: keisaku reads the project and keeps no "
            "state file or judgments for it.",
        ),
    ] = False,
    manifest_path: _ManifestOption = None,
) -> None:
    """Register a project in the manifest and say what keisaku can read in it."""
    manifest_file = _manifest_file(manifest_path)
    if not manifest_file.exists():
        _fail(f"manifest not found: {manifest_file}")
    folder = path.expanduser()
    if not (folder if folder.is_absolute() else Path.cwd() / folder).is_dir():
        _fail(f"{path} is not a folder")
    written = _as_written(path, manifest_file.expanduser().absolute().parent)
    try:
        manifest = add_project(manifest_file, written, project_id=project_id, read_only=read_only)
    except ManifestEditError as exc:
        _fail(str(exc))
    entry = manifest.projects[-1]
    note = ", read-only" if read_only else ""
    typer.echo(f"Added {entry.registered_id()} ({written}{note}) to {manifest_file}.")
    typer.echo(survey(entry.root(), entry.contract_path))


# ── refresh ─────────────────────────────────────────────────────────────────


def _echo_report(report: RefreshReport, entries: Sequence[ProjectEntry], elapsed: float) -> None:
    for written in report.written:
        typer.echo(f"wrote {written}")
    for failed, reason in report.failed:
        typer.echo(f"! not refreshed, left as it was: {failed} ({reason})")
    for root in report.no_git:
        typer.echo(f"! skipped {root}: no git repository, so nothing to derive from")
    for root in report.read_only:
        typer.echo(f"read-only, not written: {root}")
    missing = [
        entry.root()
        for entry in entries
        if entry.root() not in report.read_only and entry.root_problem() == MISSING
    ]
    for root in missing:
        typer.echo(f"! skipped {root}: no such folder")
    skipped = len(report.failed) + len(report.no_git) + len(report.read_only) + len(missing)
    unchanged = len(entries) - len(report.written) - skipped
    typer.echo(
        f"{len(report.written)} state file(s) written, {unchanged} unchanged, in {elapsed:.2f}s"
    )


def _refresh_one(target: Path, manifest_path: Path | None) -> None:
    """Refresh the project at `target`: as its manifest entry when a manifest
    registers it, else on its own, the way a project with no manifest is."""
    root = resolve_repo_root(target)
    located = locate_manifest(manifest_path)
    if located is not None:
        _, manifest = _load(manifest_path)
        entry = next((e for e in manifest.projects if e.root().resolve() == root), None)
        if entry is not None:
            started = time.perf_counter()
            report = refresh_all(manifest, [entry])
            _echo_report(report, [entry], time.perf_counter() - started)
            return
        try:
            manifest.require_writable_source(root)
        except ValueError as exc:
            _fail(str(exc))
    try:
        records = run_refresh(root)
    except (ValueError, OSError) as exc:
        _fail(f"not refreshed, left as it was: {root / '.keisaku.json'} ({exc})")
    for record in records:
        stage = record.state.stage.value if record.state and record.state.stage else "unknown"
        typer.echo(f"{record.id}: stage {stage}")
    typer.echo(f"wrote {root / '.keisaku.json'}")


@app.command()
def refresh(
    path: Annotated[
        Path | None,
        typer.Argument(
            metavar="PATH",
            help="One project's folder. Default: every project in the manifest. A folder "
            "no manifest registers is refreshed on its own.",
        ),
    ] = None,
    manifest_path: _ManifestOption = None,
) -> None:
    """Re-derive each project's .keisaku.json from its own files.

    keisaku reads the README, the git history, and the description, keeps
    the judgments already in the file, and writes it only when something
    changed. Read-only projects are never written.
    """
    if path is not None:
        _refresh_one(path, manifest_path)
        return
    _, manifest = _load(manifest_path)
    started = time.perf_counter()
    report = refresh_all(manifest)
    _echo_report(report, manifest.projects, time.perf_counter() - started)


# ── status ──────────────────────────────────────────────────────────────────


def _clip(text: str | None, width: int) -> str:
    if not text:
        return "—"
    return text if len(text) <= width else text[: width - 1] + "…"


_HEADLINE_WIDTH = 56


def _status_line(row: dict[str, Any], id_width: int) -> str:
    return (
        f"{row['id']:<{id_width}}  {row['stage'] or '—':<10}  "
        f"{_clip(row['headline'], _HEADLINE_WIDTH):<{_HEADLINE_WIDTH}}  {row['as_of'] or '—'}"
    )


@app.command()
def status(manifest_path: _ManifestOption = None) -> None:
    """Show each project's stage and headline, read fresh. Writes nothing.

    One row per project in manifest order. A holdup prints under its row,
    marked !! when it is blocked. The drift report (sources that are
    missing, stale, or malformed) follows the table.
    """
    _, manifest = _load(manifest_path)
    started = time.perf_counter()
    agg = compose_status(manifest)
    elapsed = time.perf_counter() - started
    today, names = clock.today(), family_names(agg)
    rows = [status_row(record, today, names) for record in agg.members]

    id_width = max((len(row["id"]) for row in rows), default=7)
    id_width = max(id_width, len("project"))
    typer.echo(f"{'project':<{id_width}}  {'stage':<10}  {'headline':<{_HEADLINE_WIDTH}}  as of")
    for row in rows:
        typer.echo(_status_line(row, id_width))
        holdup = row["holdup"]
        if holdup:
            marker = "!!" if is_blocked(holdup) else " ! holdup:"
            typer.echo(f"  {marker} {holdup}")
    for item in agg.drift.items():
        typer.echo(f"! {item}")
    typer.echo(
        f"{len(rows)} project(s) · {len(agg.edges)} edge(s) · "
        f"{len(agg.drift.items())} drift item(s) · read in {elapsed:.2f}s"
    )


# ── aggregate ───────────────────────────────────────────────────────────────


@app.command("aggregate")
def aggregate_command(
    manifest_path: _ManifestOption = None,
    out: Annotated[
        Path | None,
        typer.Option(
            "--out",
            metavar="DIR",
            help="Where to write the projections. Default: aggregate/ beside the manifest.",
        ),
    ] = None,
) -> None:
    """Write the three projections: full.json, status.json, and public.json.

    full.json and status.json are private: every project and its hot state.
    public.json is the portfolio feed, holding only projects judged public
    and only their public fields.
    """
    manifest_file, manifest = _load(manifest_path)
    started = time.perf_counter()
    try:
        emitted = emit_projections(manifest, out or projections_dir(manifest_file))
    except ValueError as exc:
        _fail(str(exc))
    elapsed = time.perf_counter() - started

    for path in emitted.paths:
        typer.echo(f"wrote {path}")
    agg = emitted.full
    inferred = sum(1 for edge in agg.edges if edge.inferred)
    typer.echo(
        f"{len(agg.records)} record(s) · {len(agg.edges)} edge(s) ({inferred} inferred) · "
        f"{len(agg.drift.items())} drift item(s) · {len(emitted.status.members)} status row(s) · "
        f"composed in {elapsed:.2f}s"
    )


# ── set ─────────────────────────────────────────────────────────────────────


def parse_value(text: str) -> Any:
    """A judgment's value as typed: JSON when it parses (7, true, null,
    ["a", "b"], {"k": "v"}), otherwise the text itself. JSON that cannot be
    read whole (a key twice in one object, a number or a nesting past the
    interpreter's limits) is refused rather than read in part."""
    try:
        return decode_json(text)
    except json.JSONDecodeError:
        return text
    except ValueError as exc:
        _fail(f"the value cannot be read as written: {exc}")


@app.command("set")
def set_command(
    work_id: Annotated[
        str, typer.Argument(metavar="ID", help="The project's id, as `keisaku status` shows it.")
    ],
    field: Annotated[
        str,
        typer.Argument(
            metavar="FIELD",
            help="The judgment to write: importance, hero, visibility, availability, usage, "
            "types, themes, door, featured, relationships, extra, and so on.",
        ),
    ],
    value: Annotated[
        str,
        typer.Argument(
            metavar="VALUE",
            help="The value, read as JSON when it parses (7, true, '[\"tool\"]'), otherwise "
            "as plain text. null or an empty list withdraws the judgment.",
        ),
    ],
    folder: Annotated[
        Path | None,
        typer.Option(
            "--path",
            metavar="FOLDER",
            help="The project's folder, when more than one registered project answers to ID: "
            "the write goes to the one registered at FOLDER.",
        ),
    ] = None,
    manifest_path: _ManifestOption = None,
) -> None:
    """Write one judgment into a project's state file. It survives every refresh.

    Only judgment fields accept a value. Fields keisaku derives, such as
    repo or last_updated, refuse it, because the next refresh would
    overwrite it. The project must have been refreshed once, so that its
    state file exists. An ID that more than one registered project answers
    to is refused unless --path names the folder of the one meant.
    """
    _, manifest = _load(manifest_path)
    parsed = parse_value(value)
    try:
        written = write_editorial(manifest, work_id, field, parsed, root=folder)
    except ValueError as exc:
        _fail(str(exc))
    if parsed is None or parsed == [] or parsed == {}:
        typer.echo(f"Withdrew {field} on {work_id}.")
    else:
        typer.echo(f"Set {field} on {work_id}: {json.dumps(parsed, ensure_ascii=False)}")
    if written != work_id:
        typer.echo(f"The project's id is now {written}.")


# ── mcp ─────────────────────────────────────────────────────────────────────


@app.command()
def mcp(manifest_path: _ManifestOption = None) -> None:
    """Serve the agent tools to an MCP client over stdio.

    Six tools: overview, needs_me, work_state, graph, drift, and
    set_editorial. Every read is derived at call time; the manifest is
    found once, here, and read again at every call.
    """
    manifest_file = _manifest_file(manifest_path)
    # The SDK import is heavy beside the other commands; only `mcp` pays it.
    from keisaku import mcp_server

    mcp_server.configure(manifest_file)
    mcp_server.server.run()


# ── watch ───────────────────────────────────────────────────────────────────

# The watch's command, when --after is not given.
AFTER_ENV = "KEISAKU_AFTER_REGENERATE"


@app.command()
def watch(
    manifest_path: _ManifestOption = None,
    out: Annotated[
        Path | None,
        typer.Option(
            "--out",
            metavar="DIR",
            help="Where to write the projections. Default: aggregate/ beside the manifest.",
        ),
    ] = None,
    once: Annotated[
        bool,
        typer.Option(
            "--once",
            help="Regenerate once, run the command, and exit: 0 when both succeed, else 1.",
        ),
    ] = False,
    after: Annotated[
        str | None,
        typer.Option(
            "--after",
            metavar="CMD",
            help=f"A shell command to run after every regeneration. Default: ${AFTER_ENV}. "
            "An empty value runs nothing.",
        ),
    ] = None,
    after_timeout: Annotated[
        float,
        typer.Option(
            "--after-timeout",
            metavar="SECONDS",
            min=0.01,
            help="Kill the command after this long.",
        ),
    ] = 120.0,
    debounce: Annotated[
        float,
        typer.Option(
            "--debounce",
            metavar="SECONDS",
            min=0.0,
            help="How long changes must stop before keisaku regenerates.",
        ),
    ] = 3.0,
    poll: Annotated[
        float | None,
        typer.Option(
            "--poll",
            metavar="SECONDS",
            min=0.01,
            help="Check file times at this interval instead of listening for filesystem "
            "events, for folders where events do not arrive (a network mount, say).",
        ),
    ] = None,
    refresh: Annotated[
        bool,
        typer.Option(
            "--refresh",
            help="Before each regeneration, refresh every project's .keisaku.json from its "
            "files and git history, writing only what changed. Never use it where the "
            "projects have no .git folder.",
        ),
    ] = False,
) -> None:
    """Keep the projections current as projects change. Needs the 'watch' extra.

    Whenever a project's state-summary block, a state file, or the manifest
    changes, keisaku writes the three projections again and then runs one
    command you choose. The command runs through /bin/sh with KEISAKU_STATUS_PATH,
    KEISAKU_AGGREGATE_DIR, and KEISAKU_GENERATED_AT in its environment.
    SIGTERM or Ctrl-C stops the watch cleanly.
    """
    try:
        import keisaku.watch as watcher
    except ImportError:
        _fail(missing_extra("watch", "watch"))

    try:
        watcher.configure_logging()
    except ValueError as exc:
        _fail(f"watch: bad log level: {exc}")

    # The flag wins over the variable; an empty flag switches a variable off.
    command = (after if after is not None else os.environ.get(AFTER_ENV)) or None
    manifest_file = _manifest_file(manifest_path)
    out_dir = out or projections_dir(manifest_file)

    # SIGTERM (a service manager stopping the watch) and SIGINT request a
    # stop. The loop finishes what it is doing and returns, and the command
    # exits 0. Under --once the request also skips or kills the command (exit
    # 1), so no command outlives the watch in its own session. The handler
    # only sets a flag and writes to a pipe: it takes no lock, so a signal
    # landing anywhere in the loop's wait cannot wedge the process.
    stop = watcher.StopRequest()
    previous = {sig: signal.signal(sig, stop.handle) for sig in (signal.SIGTERM, signal.SIGINT)}
    try:
        if once:
            ok = watcher.run_once(manifest_file, out_dir, command, after_timeout, refresh, stop)
            raise typer.Exit(0 if ok else 1)
        watcher.run_watch(
            manifest_file,
            out_dir,
            after=command,
            timeout=after_timeout,
            debounce=debounce,
            poll=poll,
            refresh=refresh,
            stop=stop,
        )
    except watcher.WatchConfigError as exc:
        _fail(f"watch: {exc}")
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)
        stop.close()  # after the handlers are restored, so none can write to it


# ── serve ───────────────────────────────────────────────────────────────────


# Where the dashboard listens unless told otherwise: this computer only.
SERVE_HOST = "127.0.0.1"
SERVE_PORT = 8730


@app.command()
def serve(
    manifest_path: _ManifestOption = None,
    host: Annotated[
        str,
        typer.Option(
            "--host",
            metavar="HOST",
            help="The address to listen on. The default answers only on this computer. "
            "Another address shows every project's private state to whoever can reach it.",
        ),
    ] = SERVE_HOST,
    port: Annotated[int, typer.Option("--port", metavar="PORT", help="The port.")] = SERVE_PORT,
) -> None:
    """Serve the local dashboard: Projects in View and Edit, the desk, the families
    editor, and each project's Ho chain. Needs the 'server' extra."""
    manifest_file = _manifest_file(manifest_path)
    try:
        import uvicorn

        from keisaku.web import create_app
    except ImportError:
        _fail(missing_extra("the dashboard", "server"))
    try:
        dashboard = create_app(manifest_file, bind_host=host)
    except ValueError as exc:
        _fail(str(exc).splitlines()[0])
    shown = f"[{host}]" if ":" in host else host
    typer.echo(f"keisaku: the dashboard is at http://{shown}:{port}/ (Ctrl-C stops it)")
    uvicorn.run(dashboard, host=host, port=port, log_level="warning")


if __name__ == "__main__":  # pragma: no cover
    app()
