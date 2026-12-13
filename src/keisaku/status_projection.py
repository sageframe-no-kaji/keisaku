"""The status projection: `status.json`, one row per project.

A private face, the same class as the dashboard and the agent tools: it
carries the hot text (`next`, `holdup`, `headline`, the last layer), so it
never leaves the operator's own machines. It is shaped to no consumer; a
consumer that wants another shape translates in its own step.

**Feed: hot live, cold persisted.** For every manifest project, the
persisted `.keisaku.json` supplies the cold facts and the judgments, and the
state-summary block is read again at emit time and overlaid (`overlay_live`,
the one overlay every face shares), with the headline derived from the live
NEXT unless an authored one beats it. No git walk, so it works against a
synced copy where the state file is present and `.git` is not. A project with
no readable state file still gets a row: its registered id, its folder's
name, its hot layer live, everything else null, and `missing-state-file` in
the ledger.

**Membership.** Every manifest project, in manifest order, visibility
ignored: privacy is a verdict about the feed, not about existence. A
companion keeps its own row.

**Chains.** Beside the rows, the envelope carries each project's Kamae chain
inventory (`chain.read_chain`): relative paths, ho titles and statuses, for
the dashboard's chain pane. The project folders themselves (`chain_roots`)
stay in memory for the local dashboard and are never written out.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field, fields
from datetime import date
from pathlib import Path
from typing import Any

from keisaku import clock
from keisaku.aggregate import (
    Aggregate,
    DriftReport,
    RepoOrigin,
    age_days,
    assemble,
    is_stale,
    load_entry_records,
    load_overlaid_records,
    stamp_entry,
)
from keisaku.chain import read_chain
from keisaku.headline import derive_last_date, derive_last_headline
from keisaku.ingest.closeout import load_state_block
from keisaku.levels import classify
from keisaku.manifest import KeisakuManifest, ProjectEntry
from keisaku.models import SPEC_VERSION, WorkRecord, is_public
from keisaku.overlay import overlay_live

# The per-project row, in emitted order. Every key is always present; nulls
# are allowed, so a consumer never has to probe for a key.
STATUS_FIELDS = (
    "id",
    "name",
    "stage",
    "family",
    "family_name",
    "types",
    "themes",
    "door",
    "featured",
    "companion_of",
    "role",
    "visibility",
    "headline",
    "last",
    "last_headline",
    "last_date",
    "next",
    "holdup",
    "blocked",
    "as_of",
    "age_days",
    "stale",
    "last_updated",
    "contract_issues",
)


@dataclass
class StatusAggregate(Aggregate):
    """The composed union plus `members`: the records that are the
    projection's rows, in manifest order. `chains` holds each project's
    chain inventory by id; `chain_roots` holds the folder each was read
    from, for the local dashboard only."""

    members: list[WorkRecord] = field(default_factory=list)
    chains: dict[str, dict[str, Any]] = field(default_factory=dict)
    chain_roots: dict[str, Path] = field(default_factory=dict)


def with_members(agg: Aggregate, members: list[WorkRecord]) -> StatusAggregate:
    """The assembled union, carrying its row members. Shared by this feed and
    the live one (`live.compose_live`): one membership, two feeds."""
    composed: dict[str, Any] = {f.name: getattr(agg, f.name) for f in fields(agg)}
    return StatusAggregate(**composed, members=members)


class PendingRecord(WorkRecord):
    """A display-only row for a registered project with no readable record
    yet: its registered id and its folder's name."""


def _pending_row(entry: ProjectEntry) -> PendingRecord:
    row = PendingRecord(id=entry.registered_id(), name=entry.root().name)
    stamp_entry(entry, row)
    return row


def entry_members(
    entry: ProjectEntry, drift: DriftReport, *, live: bool = True
) -> list[tuple[WorkRecord, str]]:
    """One entry's rows: its persisted records with the live block overlaid,
    or the pending row when the folder holds no readable record. The disk
    gaps flag as they do for every persisted feed. `live=False` skips the
    state-summary block (no parse, no git) for a caller that needs only
    identity and judgments: the same rows, cold.
    """
    persisted = (load_overlaid_records if live else load_entry_records)(entry, drift)
    root = entry.root()
    if persisted or entry.root_problem() is not None:
        return persisted
    row: WorkRecord = _pending_row(entry)
    if live:
        row = overlay_live(row, load_state_block(root, entry.contract_path))
    return [(row, RepoOrigin(entry))]


def cold_members(manifest: KeisakuManifest) -> list[WorkRecord]:
    """Every manifest project's rows read cold: ids, names, and judgments
    without the hot layer, with the tag levels resolved as compose resolves
    them. For an editor that needs identities fast."""
    drift = DriftReport()  # the callers report nothing from here
    records = [
        record
        for entry in manifest.projects
        for record, _ in entry_members(entry, drift, live=False)
    ]
    classify(manifest, records, drift.levels)
    return records


def pending_registration(manifest: KeisakuManifest, work_id: str) -> PendingRecord | None:
    """The pending row for a registered project with no readable record, by
    id. An entry with a declared `id` whose folder has gone, or cannot be
    read, still answers, so an editor link to it keeps resolving while the
    folder is a drift flag."""
    for entry in manifest.projects:
        if entry.registered_id() != work_id:
            continue
        if entry.id is not None and entry.root_problem() is not None:
            return _pending_row(entry)
        for record, _ in entry_members(entry, DriftReport(), live=False):
            if isinstance(record, PendingRecord):
                return record
    return None


def _unambiguous(registrations: list[tuple[str, ProjectEntry]]) -> dict[str, ProjectEntry]:
    """Id to entry, for the ids exactly one entry carries. A chain is read
    only where the id names one folder; a shared id names none."""
    sources: dict[str, ProjectEntry] = {}
    repeated: set[str] = set()
    for work_id, entry in registrations:
        if work_id in sources:
            repeated.add(work_id)
        sources[work_id] = entry
    return {key: entry for key, entry in sources.items() if key not in repeated}


def chain_source_entries(manifest: KeisakuManifest) -> dict[str, ProjectEntry]:
    """Each project id with the one manifest entry that carries it, read cold
    with the same membership as the rows. Ids carried by several entries are
    left out."""
    drift = DriftReport()  # the callers report nothing from here
    return _unambiguous(
        [
            (record.id, entry)
            for entry in manifest.projects
            for record, _ in entry_members(entry, drift, live=False)
        ]
    )


def chain_source_root(manifest: KeisakuManifest, work_id: str) -> Path | None:
    """The folder a project's chain is read from, when one entry carries it."""
    entry = chain_source_entries(manifest).get(work_id)
    return entry.root() if entry else None


def compose_status(manifest: KeisakuManifest) -> StatusAggregate:
    """The overlay feed: every entry hot-live over cold-persisted, then the
    one view pipeline (`assemble`) over the union, then each project's
    chain."""
    drift = DriftReport()
    members: list[tuple[WorkRecord, str]] = []
    registrations: list[tuple[str, ProjectEntry]] = []
    for entry in manifest.projects:
        rows = entry_members(entry, drift)
        members.extend(rows)
        registrations.extend((record.id, entry) for record, _ in rows)
    agg = assemble(manifest, members, drift)
    status = with_members(agg, [record for record, _ in members])
    for work_id, entry in _unambiguous(registrations).items():
        status.chains[work_id] = read_chain(entry)
        status.chain_roots[work_id] = entry.root()
    return status


def family_names(agg: Aggregate) -> dict[str, str]:
    """Family id to display name, from the manifest's families block."""
    return {family.id: family.name for family in agg.families}


def status_row(
    record: WorkRecord, today: date, names: Mapping[str, str] | None = None
) -> dict[str, Any]:
    """One project's row, every key of `STATUS_FIELDS` present. The last
    layer, `age_days`, and `stale` are computed here and never stored.
    `names` maps a family id to its name (`family_names`). `visibility` is
    the feed gate resolved: `public` only when the record is public, so
    absent reads `private` and a companion always does."""
    state = record.state
    as_of = state.as_of if state else None
    last = state.last if state else None
    return {
        "id": record.id,
        "name": record.name,
        "stage": state.stage.value if state and state.stage else None,
        "family": record.family,
        "family_name": (names or {}).get(record.family) if record.family else None,
        "types": list(record.types),
        "themes": list(record.themes),
        "door": record.door,
        "featured": record.featured,
        "companion_of": record.companion_of,
        "role": record.companion_role,
        "visibility": "public" if is_public(record) else "private",
        "headline": record.headline,
        "last": last,
        "last_headline": derive_last_headline(last),
        "last_date": derive_last_date(last),
        "next": state.next if state else None,
        "holdup": state.holdup if state else None,
        "blocked": record.blocked,
        "as_of": as_of,
        "age_days": age_days(as_of, today),
        "stale": is_stale(record),
        "last_updated": record.last_updated,
        "contract_issues": list(record.provenance.contract_issues) if record.provenance else [],
    }


def needs_me_order(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Status rows in the order of attention: blocked first, then stale,
    then the newest `as_of` (a null `as_of` last); ties keep their input
    order. Every face that lists what needs a person uses this one order."""
    newest = sorted(rows, key=lambda row: row["as_of"] or "", reverse=True)  # stable, so ties hold
    return sorted(newest, key=lambda row: (row["blocked"] is not True, row["stale"] is not True))


def status_envelope(agg: StatusAggregate, today: date | None = None) -> dict[str, Any]:
    """The emitted shape: `keisaku` (the spec version), `generated_at`,
    `works` (the members' rows), `drift` (the full ledger), and `chains`
    (each project's chain inventory, relative paths only). `today` is
    injectable so `age_days` is testable; the default is the real date."""
    today = today or clock.today()
    names = family_names(agg)
    return {
        "keisaku": SPEC_VERSION,
        "generated_at": agg.generated_at,
        "works": [status_row(record, today, names) for record in agg.members],
        "drift": agg.drift.dump(),
        "chains": agg.chains,
    }
