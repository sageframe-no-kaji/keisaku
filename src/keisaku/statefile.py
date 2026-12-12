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

from keisaku.ingest.closeout import is_closeout_issue
from keisaku.models import NOT_PERSISTED, WorkRecord, dump_record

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


def read_state_file(path: Path) -> dict[str, Any] | None:
    """Read the raw envelope dict, or None if the file does not exist.

    Returns the raw dict (not a model) because the merge lifts editorial
    fields off it verbatim: it must see what is actually on disk, hand edits
    included.
    """
    if not path.exists():
        return None
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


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
