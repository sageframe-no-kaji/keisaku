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

This module sits above both `refresh` (derivation) and `aggregate` (the
readers), which keeps the import direction acyclic.
"""

import json

from keisaku.aggregate import DriftReport, RepoOrigin, load_entry_records, stamp_entry
from keisaku.ingest.closeout import load_state_block
from keisaku.manifest import KeisakuManifest, ProjectEntry
from keisaku.merge import merge
from keisaku.models import WorkRecord
from keisaku.overlay import overlay_live
from keisaku.refresh import derive_entry_record
from keisaku.statefile import read_state_file, state_file_path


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
            records = merge(read_state_file(path), [derived])
        except json.JSONDecodeError as exc:
            drift.missing.append(f"unreadable-state-file: {root.name} ({exc.msg})")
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


def home_entry(manifest: KeisakuManifest, work_id: str) -> ProjectEntry | None:
    """The manifest entry whose record carries `work_id`: where a write lands
    is where the lookup looks. For a writable project that is its state file,
    so a project not yet refreshed has no home; a read-only project's record
    is derived. None for an unknown id.
    """
    for entry in manifest.projects:
        scratch = DriftReport()  # the lookup reports nothing; the feeds flag for themselves
        for record, _ in load_entry_records(entry, scratch):
            if record.id == work_id:
                return entry
    return None
