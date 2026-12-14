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

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from keisaku.aggregate import (
    Aggregate,
    DriftReport,
    RepoOrigin,
    assemble,
    load_overlaid_records,
    stamp_entry,
    usable_root,
    valid_works,
)
from keisaku.ingest.closeout import load_state_block
from keisaku.manifest import KeisakuManifest, ProjectEntry
from keisaku.merge import merge
from keisaku.models import WorkRecord
from keisaku.overlay import overlay_live
from keisaku.refresh import derive_entry_record
from keisaku.statefile import StateFileError, read_state_file, state_file_path
from keisaku.status_projection import StatusAggregate, with_members


def live_entry_records(entry: ProjectEntry, drift: DriftReport) -> list[tuple[WorkRecord, str]]:
    """One entry's records, freshly derived and merged in memory with the
    judgments in its state file, the live hot layer overlaid. A read-only
    entry has no judgments to merge. Gaps on disk still flag: the persisted
    record is what is missing, not the truth.

    These records carry a derived headline and are for reading only.
    """
    if not usable_root(entry, drift):
        return []
    root = entry.root()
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


@dataclass(frozen=True)
class Identity:
    """The ids one manifest entry answers to. `persisted` are the ids of
    the valid records in its state file, the ones a write can land on.
    `answers` adds every other route a face reaches the entry by: the ids
    the live read gives it (a fresh derivation merged over the file, which
    can differ from the file's while it awaits a refresh), and, when it has
    no readable record or its folder cannot be read, its registered id
    (the pending row's, and the one stop-tracking finds it by)."""

    persisted: frozenset[str]
    answers: frozenset[str]
    live: frozenset[str] = frozenset()


def identity_of(entry: ProjectEntry, works: list[dict[str, Any]]) -> Identity:
    """The ids `entry` answers to when its state file holds `works` (valid
    raw records): the file's own, and the ones the live read gives, which
    depend only on the derived id, the registered one, and on the file, so
    the merge is run against a stand-in record carrying that id. A writer
    asks this of the records it is about to write, to judge the identity
    the project will have once they are saved."""
    registered = entry.registered_id()
    persisted = frozenset(str(raw["id"]) for raw in works)
    stand_in = WorkRecord(id=registered, name=registered)
    live = frozenset(record.id for record in merge({"works": works}, [stand_in]))
    return Identity(persisted, persisted | live, live)


def identity(entry: ProjectEntry) -> Identity:
    """`entry`'s ids by every route (`Identity`), worked out without
    deriving anything (`identity_of` over the valid records in its state
    file). A read-only entry, or one whose folder cannot be read, answers
    to its registered id alone."""
    registered = entry.registered_id()
    if entry.read_only or entry.root_problem() is not None:
        return Identity(frozenset(), frozenset({registered}), frozenset({registered}))
    try:
        envelope = read_state_file(state_file_path(entry.root()))
    except StateFileError:
        envelope = None
    return identity_of(entry, [raw for raw, _ in valid_works(envelope, "", DriftReport())])


def answering_entries(manifest: KeisakuManifest, work_id: str) -> list[ProjectEntry]:
    """Every manifest entry that answers to `work_id` by any route
    (`identity`), in manifest order. The one place a face resolves an id to
    projects: the focused read derives these, the dashboard marks an id
    more than one answers to, and every write by id (`home_entry`, stop-
    tracking) refuses unless exactly one answers."""
    return [entry for entry in manifest.projects if work_id in identity(entry).answers]


def shared_ids(manifest: KeisakuManifest) -> frozenset[str]:
    """The ids more than one manifest entry answers to: the ids no write
    can address."""
    seen: set[str] = set()
    shared: set[str] = set()
    for entry in manifest.projects:
        for work_id in identity(entry).answers:
            (shared if work_id in seen else seen).add(work_id)
    return frozenset(shared)


def ambiguity(work_id: str, homes: list[ProjectEntry]) -> str:
    """The refusal for an id more than one registered project answers to,
    naming each project's folder and how to give one of them another id."""
    return (
        f"{work_id!r} is the id of more than one project "
        f"({', '.join(str(entry.path) for entry in homes)}). Give one of them another id "
        "first: declare an `id` on its manifest entry and run `keisaku refresh`. Where a "
        "project's state file keeps the shared id anyway (an id judgment, or an id declared "
        "before keisaku recorded declarations as such), run "
        f"`keisaku set {work_id} id null --path FOLDER` for that project, which gives it its "
        "declared id, or its folder's"
    )


def one_project(manifest: KeisakuManifest, work_id: str) -> ProjectEntry | None:
    """The one registered project that answers to `work_id`
    (`answering_entries`), or None when none does. Raises ValueError when
    more than one does: the id cannot tell which project is meant."""
    homes = answering_entries(manifest, work_id)
    if len(homes) > 1:
        raise ValueError(ambiguity(work_id, homes))
    return homes[0] if homes else None


def home_entry(
    manifest: KeisakuManifest, work_id: str, root: Path | None = None
) -> ProjectEntry | None:
    """The one manifest entry a write by `work_id` lands on. Raises
    ValueError when more than one entry answers to the id by any route
    (`answering_entries`): a write names only the id, so it cannot tell
    which project was meant, and the reads show them all. `root`, a
    project folder, narrows the entries that answer to the registration at
    that folder, so a write that names the folder as well as the id is
    unambiguous. None when none answers, or when the one that does is
    writable but no record in its state file carries the id yet (it needs
    a refresh first). A read-only entry is returned, for the writer to
    refuse by name.

    Raises ValueError, too, when the state file carries the id but the
    live read no longer gives it (its manifest entry now declares another,
    or declares none, and no refresh has run): a write would land under an
    id the project is about to lose, so it waits for the refresh.
    """
    homes = answering_entries(manifest, work_id)
    if root is not None:
        folder = root.expanduser().resolve()
        homes = [entry for entry in homes if entry.root().resolve() == folder]
    if len(homes) > 1:
        raise ValueError(ambiguity(work_id, homes))
    if not homes:
        return None
    home = homes[0]
    if home.read_only:
        return home
    known = identity(home)
    if work_id not in known.persisted:
        return None
    if work_id not in known.live:
        raise ValueError(
            f"{home.path}'s state file carries {work_id!r}, but its manifest entry now gives it "
            f"{', '.join(map(repr, sorted(known.live)))}. Run `keisaku refresh` first; then "
            "write by the new id"
        )
    return home


def compose_live(manifest: KeisakuManifest) -> StatusAggregate:
    """The full live read: every project derived fresh, then the view
    pipeline over the union. `members` are the records in manifest order,
    the status projection's membership."""
    drift = DriftReport()
    members = live_records(manifest, drift)
    agg = assemble(manifest, members, drift)
    return with_members(agg, [record for record, _ in members])


def compose_focused(manifest: KeisakuManifest, work_id: str) -> Aggregate:
    """The single-project fast path: derive live every entry that answers
    to the id (`answering_entries`: more than one when the id collides,
    which the drift report flags; a project not yet refreshed is found by
    the id its derivation will give it), read every other project from
    disk, then the view pipeline over the union. Sound because
    `relationships` is editorial: a sibling's state file carries its
    declared edges exactly as a live derivation would, and the
    siblings' derived fields are not what this call is for. An unknown id
    degrades to the plain persisted compose; the caller reports the miss.
    """
    homes = answering_entries(manifest, work_id)
    drift = DriftReport()
    origins: list[tuple[WorkRecord, str]] = []
    for entry in manifest.projects:
        if any(entry is home for home in homes):
            origins.extend(live_entry_records(entry, drift))
        else:
            origins.extend(load_overlaid_records(entry, drift))
    return assemble(manifest, origins, drift)
