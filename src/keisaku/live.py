"""The live read: derive fresh, persist nothing.

Agents and the command line get current truth, so a live read derives every
project from its own files rather than trusting a state file to be fresh. A
sources-newer check would cost what the derivation costs, so it would buy
nothing. Each project is derived, merged in memory with the judgments in its
state file, overlaid with its live hot layer, and stamped with its manifest
entry.

Reads are pure: nothing here writes a state file, so a read never dirties a
project's working tree. The drift ledger still points at the persisted
record's gaps: `missing-state-file` flags an entry whose `.keisaku.json` is
absent even while the live read serves its derived truth, because the flag
says what a refresh should fix and the read says what is true right now.

`compose_live` returns the status projection's aggregate shape: the union
plus `members`, the records that are the overview's rows. The overview and
`status.json` share one membership and one row builder (`status_row`); only
the feed differs, fully live here and hot over cold-persisted there.
`compose_focused` is the fast path for one project.

This module sits above `refresh` (derivation), `aggregate` (the readers and
the pipeline), and `status_projection` (the membership), which keeps the
import direction acyclic.
"""

from keisaku.aggregate import (
    Aggregate,
    DriftReport,
    RepoOrigin,
    assemble,
    load_entry_records,
    load_overlaid_records,
    stamp_entry,
    valid_works,
)
from keisaku.ingest.closeout import load_state_block
from keisaku.manifest import KeisakuManifest, ProjectEntry
from keisaku.merge import merge
from keisaku.models import WorkRecord
from keisaku.overlay import overlay_live
from keisaku.refresh import derive_entry_record, live_id
from keisaku.statefile import StateFileError, read_state_file, state_file_path
from keisaku.status_projection import StatusAggregate, with_members


def live_entry_records(entry: ProjectEntry, drift: DriftReport) -> list[tuple[WorkRecord, str]]:
    """One entry's records, freshly derived and merged in memory with the
    judgments in its state file, the live hot layer overlaid. A read-only
    entry has no judgments to merge. Gaps on disk still flag: the persisted
    record is what is missing, not the truth.

    These records carry a derived headline and are for reading only.
    """
    root = entry.root()
    if not root.exists():
        drift.missing.append(f"missing-root: {entry.path}")
        return []
    derived = derive_entry_record(entry)
    records = [derived]
    if not entry.read_only:
        path = state_file_path(root)
        if not path.exists():
            drift.missing.append(f"missing-state-file: {root.name}")
        try:
            envelope = read_state_file(path)
        except StateFileError as exc:
            drift.missing.append(f"unreadable-state-file: {root.name} ({exc.reason})")
        else:
            # Only the records that validate are merged: an invalid one is
            # flagged and left out, as the persisted read leaves it out.
            works = [raw for raw, _ in valid_works(envelope, root.name, drift)]
            records = merge({"works": works} if envelope is not None else None, [derived])
    parse = load_state_block(root, entry.contract_path)
    return [
        (stamp_entry(entry, overlay_live(record, parse)), RepoOrigin(entry)) for record in records
    ]


def live_records(manifest: KeisakuManifest, drift: DriftReport) -> list[tuple[WorkRecord, str]]:
    """Every manifest project read live, in manifest order, each record
    paired with its origin."""
    records: list[tuple[WorkRecord, str]] = []
    for entry in manifest.projects:
        records.extend(live_entry_records(entry, drift))
    return records


def home_entries(manifest: KeisakuManifest, work_id: str) -> list[ProjectEntry]:
    """Every manifest entry with a record that carries `work_id`, in manifest
    order: where a write would land is where the lookup looks. For a
    writable project that is its state file, so a project not yet refreshed
    has no home; a read-only project's record is derived.
    """
    homes: list[ProjectEntry] = []
    for entry in manifest.projects:
        scratch = DriftReport()  # the lookup reports nothing; the feeds flag for themselves
        if any(record.id == work_id for record, _ in load_entry_records(entry, scratch)):
            homes.append(entry)
    return homes


def home_entry(manifest: KeisakuManifest, work_id: str) -> ProjectEntry | None:
    """The one manifest entry whose record carries `work_id`, for a writer.
    None for an unknown id. Raises ValueError when several entries carry it:
    a write names only the id, so it cannot tell which home was meant, and
    landing in the first would put the judgment on the wrong project.
    """
    homes = home_entries(manifest, work_id)
    if len(homes) > 1:
        raise ValueError(
            f"{work_id!r} is the id of more than one project "
            f"({', '.join(str(entry.path) for entry in homes)}). Give one of them another "
            "id first: an `id` on its manifest entry, or, where an id judgment caused the "
            "collision, the `id` in that project's .keisaku.json"
        )
    return homes[0] if homes else None


def _focused_homes(manifest: KeisakuManifest, work_id: str) -> list[ProjectEntry]:
    """The entries a focused read derives live, in manifest order: those
    whose persisted records carry `work_id`, and, so that a project
    registered but not yet refreshed is found as the full live read finds
    it, those with no readable record whose live derivation would carry it.
    Empty for an id no registered project carries."""
    homes: list[ProjectEntry] = []
    for entry in manifest.projects:
        records = load_entry_records(entry, DriftReport())  # the feeds flag for themselves
        if any(record.id == work_id for record, _ in records) or (
            not records and entry.root().exists() and live_id(entry) == work_id
        ):
            homes.append(entry)
    return homes


def compose_live(manifest: KeisakuManifest) -> StatusAggregate:
    """The full live read: every project derived fresh, then the view
    pipeline over the union. `members` are the records in manifest order,
    the status projection's membership."""
    drift = DriftReport()
    members = live_records(manifest, drift)
    agg = assemble(manifest, members, drift)
    return with_members(agg, [record for record, _ in members])


def compose_focused(manifest: KeisakuManifest, work_id: str) -> Aggregate:
    """The single-project fast path: derive the project's home entries live
    (more than one when the id collides, which the drift report flags; a
    project not yet refreshed is found by the id its derivation would give
    it), read every other project from disk, then the view pipeline over the
    union. Sound because `relationships` is editorial: a sibling's state file
    carries its declared edges exactly as a live derivation would, and the
    siblings' derived fields are not what this call is for. An unknown id
    degrades to the plain persisted compose; the caller reports the miss.
    """
    homes = _focused_homes(manifest, work_id)
    drift = DriftReport()
    origins: list[tuple[WorkRecord, str]] = []
    for entry in manifest.projects:
        if any(entry is home for home in homes):
            origins.extend(live_entry_records(entry, drift))
        else:
            origins.extend(load_overlaid_records(entry, drift))
    return assemble(manifest, origins, drift)
