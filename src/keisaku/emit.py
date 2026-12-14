"""Compose the three projections and write them atomically.

- `full.json`: every record and every field, the edge view, the drift
  report. Private.
- `status.json`: one row per project for an always-on consumer. Private.
- `public.json`: the portfolio feed, the one file meant to leave the
  machine (`projection.py`, `docs/portfolio-feed.md`).

The full and public projections are composed from the persisted feed (each
state file with its live hot layer); the status projection from the overlay
feed, which also gives a row to a project not yet refreshed. Each file is
written through a temporary file and `os.replace`, so a reader never sees a
half-written projection. The folder is normally `aggregate/` beside the
manifest (`manifest.projections_dir`); keisaku never writes one into a
read-only project's folder.
"""

import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from keisaku.aggregate import Aggregate, compose, full_envelope
from keisaku.manifest import KeisakuManifest
from keisaku.projection import public_envelope
from keisaku.statefile import write_atomically
from keisaku.status_projection import StatusAggregate, compose_status, status_envelope

FULL_FILENAME = "full.json"
STATUS_FILENAME = "status.json"
PUBLIC_FILENAME = "public.json"


@dataclass
class Emission:
    """What one emit produced: the persisted-feed aggregate (full and
    public), the overlay-feed aggregate (status), and the files written, in
    order."""

    full: Aggregate
    status: StatusAggregate
    paths: list[Path]


def render(envelope: dict[str, Any]) -> str:
    """A projection as written: indented JSON, UTF-8 kept, one trailing
    newline."""
    return json.dumps(envelope, indent=2, ensure_ascii=False) + "\n"


def projection_paths(manifest: KeisakuManifest, out_dir: Path) -> list[Path]:
    """The three files a projection run writes into `out_dir`, in order.
    Raises ValueError when any lies inside a read-only project: the check
    every writer of the projections makes before it creates the folder or
    anything in it."""
    paths = [out_dir / name for name in (FULL_FILENAME, PUBLIC_FILENAME, STATUS_FILENAME)]
    for path in paths:
        manifest.require_writable_source(path)
    return paths


def emit_projections(
    manifest: KeisakuManifest, out_dir: Path, today: date | None = None
) -> Emission:
    """Write `full.json`, `public.json`, and `status.json` into `out_dir`,
    creating it when needed. `today` dates the status projection's
    `age_days`; the default is the real date. Raises ValueError, writing
    nothing and creating no folder, when `out_dir` lies inside a read-only
    project (`projection_paths`). The folder is resolved first and created
    by its real path: a path written with `..` after a folder that does not
    exist yet would otherwise create that folder on the way."""
    out_dir = out_dir.resolve()
    paths = projection_paths(manifest, out_dir)
    full = compose(manifest)
    status = compose_status(manifest)
    envelopes = [full_envelope(full), public_envelope(full), status_envelope(status, today)]
    out_dir.mkdir(parents=True, exist_ok=True)
    for path, envelope in zip(paths, envelopes, strict=True):
        write_atomically(path, render(envelope))
    return Emission(full=full, status=status, paths=paths)
