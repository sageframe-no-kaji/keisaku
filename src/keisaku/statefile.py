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
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from keisaku.ingest.closeout import is_closeout_issue
from keisaku.models import NOT_PERSISTED, WorkRecord, dump_record, field_key

STATE_FILENAME = ".keisaku.json"

# The state file's envelope version, separate from `models.SPEC_VERSION`,
# which versions the projections.
STATE_FILE_VERSION = 1


def state_file_path(repo_root: Path) -> Path:
    """The `.keisaku.json` path for a project root."""
    return repo_root / STATE_FILENAME


@contextmanager
def state_edit(path: Path) -> Iterator[None]:
    """Serialize a state-file read, merge, and replace across editor and
    refresh processes.

    Locks the containing directory: its inode survives an atomic file
    replacement, and the lock needs no bookkeeping files in the project.
    """
    fd = os.open(path.parent, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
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


def read_state_file(path: Path) -> dict[str, Any] | None:
    """Read the raw envelope dict, or None if the file does not exist.

    Returns the raw dict (not a model) because the merge lifts editorial
    fields off it verbatim: it must see what is actually on disk, hand edits
    included. The envelope's shape is checked here, at the boundary: an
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
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise StateFileError(path, exc.strerror or type(exc).__name__) from exc
    except UnicodeDecodeError as exc:
        raise StateFileError(path, "not UTF-8") from exc
    except json.JSONDecodeError as exc:
        raise StateFileError(path, exc.msg) from exc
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


# Every key a record may carry: each field's name and its key in the file.
_RECORD_KEYS = frozenset(WorkRecord.model_fields) | frozenset(
    field_key(name) for name in WorkRecord.model_fields
)


def _rewrite_problem(work: Any) -> str | None:
    """Why rewriting a raw record would lose or change part of it, or None:
    it is not a record, it does not validate (a value of the wrong type or
    shape at any level, an incomplete `_keisaku`), or it carries a key the
    record does not declare, which the rewrite would drop."""
    if not isinstance(work, dict):
        return f"an entry is not a record: {work!r:.40}"
    name = work.get("id", "?")
    if unknown := sorted(set(work) - _RECORD_KEYS):
        return f"record {name!r} has a key keisaku does not know: {', '.join(map(repr, unknown))}"
    try:
        WorkRecord.model_validate(work)
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(part) for part in first["loc"])
        return f"record {name!r} is not valid at {where}: {first['msg']}"
    return None


def read_state_for_rewrite(path: Path) -> dict[str, Any] | None:
    """`read_state_file` for a writer that will replace the file: also
    checks every record in it is one keisaku can carry through a rewrite
    unchanged (`_rewrite_problem`). A file that is not is someone's
    judgments in a shape keisaku cannot read whole, so it raises
    StateFileError and the writer leaves it as it is. A reader that only
    reads uses `read_state_file`, which keeps the valid records beside an
    invalid one."""
    envelope = read_state_file(path)
    for work in (envelope or {}).get("works") or []:
        if (problem := _rewrite_problem(work)) is not None:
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
    """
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
