"""The aggregate's readers: one manifest entry's records, and the drift ledger.

Every feed reads a project the same way. The persisted feed reads its
`.keisaku.json`, possibly stale, and staleness is reported, never silently
repaired; the live feed derives it fresh. Both stamp the record with what its
manifest entry says about it, and both record the gaps they meet in a
`DriftReport` rather than throwing.

A `read_only` project has no state file of keisaku's: its record is derived
fresh at every read and carries no judgments, so any `.keisaku.json` found in
its folder is ignored.
"""

import json
from dataclasses import asdict, dataclass, field

from pydantic import ValidationError

from keisaku.ingest.closeout import load_state_block
from keisaku.manifest import ProjectEntry
from keisaku.models import WorkRecord
from keisaku.overlay import overlay_live
from keisaku.refresh import derive_entry_record
from keisaku.statefile import read_state_file, read_works, state_file_path


@dataclass
class DriftReport:
    """The ledger of every stale or missing source, with a greppable
    vocabulary. Private: staleness and holdups never reach the feed."""

    missing: list[str] = field(default_factory=list)
    stale: list[str] = field(default_factory=list)
    contract_flags: list[str] = field(default_factory=list)
    tree_issues: list[str] = field(default_factory=list)
    graph: list[str] = field(default_factory=list)

    def items(self) -> list[str]:
        """Every drift item, one flat list, report order."""
        return [
            *self.missing,
            *self.stale,
            *self.contract_flags,
            *self.tree_issues,
            *self.graph,
        ]

    def dump(self) -> dict[str, list[str]]:
        return asdict(self)


class RepoOrigin(str):
    """A drift-report origin label (the project folder's name) that carries
    its manifest entry along, so composition knows exactly which
    registration a record came from."""

    entry: ProjectEntry

    def __new__(cls, entry: ProjectEntry) -> "RepoOrigin":
        origin = super().__new__(cls, entry.root().name)
        origin.entry = entry
        return origin


def stamp_entry(entry: ProjectEntry, record: WorkRecord) -> WorkRecord:
    """Stamp a record with what its manifest entry says about it: the
    companion relation, whose one home is the manifest. Every feed calls this
    as it loads an entry's records, so composition reads the relation off the
    records it is handed."""
    record.companion_of = entry.companion_of
    record.companion_role = entry.role
    return record


def load_entry_records(entry: ProjectEntry, drift: DriftReport) -> list[tuple[WorkRecord, str]]:
    """One entry's persisted records, each paired with its origin. A
    read-only entry's one record is derived fresh instead.

    Per entry, not per manifest, so a live feed can swap a single entry's
    disk read for a fresh derivation without duplicating the drift flags.
    """
    records: list[tuple[WorkRecord, str]] = []
    root = entry.root()
    if not root.exists():
        drift.missing.append(f"missing-root: {entry.path}")
        return records
    if entry.read_only:
        return [(stamp_entry(entry, derive_entry_record(entry)), RepoOrigin(entry))]
    path = state_file_path(root)
    if not path.exists():
        drift.missing.append(f"missing-state-file: {root.name}")
        return records
    try:
        envelope = read_state_file(path)
    except json.JSONDecodeError as exc:
        drift.missing.append(f"unreadable-state-file: {root.name} ({exc.msg})")
        return records
    for raw in read_works(envelope):
        try:
            records.append((stamp_entry(entry, WorkRecord.model_validate(raw)), RepoOrigin(entry)))
        except ValidationError:
            label = raw.get("id", "?") if isinstance(raw, dict) else "?"
            drift.missing.append(f"unreadable-state-file: {root.name} (invalid record {label})")
    return records


def load_overlaid_records(entry: ProjectEntry, drift: DriftReport) -> list[tuple[WorkRecord, str]]:
    """One entry's persisted records with the live hot layer overlaid: the
    persisted feed every face reads. The Kamae 6 is parsed once per entry,
    and only when the entry has records to carry it.

    The overlay adds a derived headline, so these records are for reading
    only. A writer persists records read from the file, never these.
    """
    records = load_entry_records(entry, drift)
    if not records:
        return records
    parse = load_state_block(entry.root(), entry.contract_path)
    return [(overlay_live(record, parse), origin) for record, origin in records]
