"""The aggregate: every project's records composed into one picture.

**Reading.** Every feed reads a project the same way. The persisted feed reads
its `.keisaku.json`, possibly stale, and staleness is reported, never silently
repaired; the live feed derives it fresh. Both stamp the record with what its
manifest entry says about it, and both record the gaps they meet in a
`DriftReport` rather than throwing. A `read_only` project has no state file of
keisaku's: its record is derived fresh at every read and carries no
judgments, so any `.keisaku.json` found in its folder is ignored.

**Composing.** `assemble` takes the union of records a feed loaded and derives
the compose-time views: the family stamps, the tag-level checks (`levels.py`),
the companion links, `blocked`, the `in_production` default, `status_bucket`, the
normalised edge list, and the drift report. Everything composition adds is a
view, never a source. Nothing composed is persisted back into a record: an
inferred edge written into another record would give one declared fact two
homes, and a family stamped into every member's state file would do the same.

**The inverse-edge rule.** A relationship is declared once, on one record.
`paired_with` and `companion_to` are symmetric: the edge list carries the
declared edge and its mirror, the mirror marked `inferred`. `succeeds` is the
reverse reading of `succeeded_by`: "A succeeds B" is stored as the one edge
"B succeeded_by A", direction flipped. That is the declared fact with its
direction normalised, so it is not marked inferred. Every other type stays
directed as declared. The portfolio feed carries relationships as declared and
states this rule for its readers (`docs/portfolio-feed.md`).

**Drift.** The drift report flags; it never throws. A dangling edge, a family
member with no record, a companion whose parent cannot be found, two records
with one id: each is a line in the ledger, and composition carries on.
"""

import re
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any, Literal
from urllib.parse import urlparse

from pydantic import ValidationError

from keisaku import clock
from keisaku.ingest.closeout import is_blocked, load_state_block
from keisaku.levels import classify, companion_parent, records_by_id
from keisaku.manifest import (
    FAMILY_TARGET,
    MISSING,
    DoorEntry,
    FamilyEntry,
    KeisakuManifest,
    ProjectEntry,
    ThemeEntry,
)
from keisaku.models import (
    SPEC_VERSION,
    Link,
    NarrativeEdgeType,
    Stage,
    StateBlock,
    Usage,
    WorkRecord,
    dump_record,
    is_public,
)
from keisaku.overlay import overlay_live
from keisaku.refresh import derive_entry_record
from keisaku.statefile import (
    StateFileError,
    read_state_file,
    read_works,
    rewrite_problem,
    state_file_path,
    unwritable,
)

# The narrative types whose one declaration holds in both directions.
SYMMETRIC_TYPES = frozenset(
    {NarrativeEdgeType.PAIRED_WITH.value, NarrativeEdgeType.COMPANION_TO.value}
)

# The public reading of the lifecycle stage.
StatusBucket = Literal["production", "in-development", "seed"]
STATUS_BUCKETS: dict[Stage, StatusBucket] = {
    Stage.PRODUCTION: "production",
    Stage.BETA: "in-development",
    Stage.DEV: "in-development",
    Stage.KAMAE: "seed",
}


# ── The drift ledger and the edge view ──────────────────────────────────────


@dataclass
class DriftReport:
    """The ledger of every stale or missing source, with a greppable
    vocabulary. Private: staleness and holdups never reach the feed.

    `missing` is a source keisaku could not read, `stale` a state-summary
    block older than the code, `contract_flags` an ingest's degradation
    flags, `levels` a tag-level id the manifest does not declare, and `graph`
    anything wrong with how records relate: edges, families, companions,
    duplicate ids, and what the feed had to withhold.
    """

    missing: list[str] = field(default_factory=list)
    stale: list[str] = field(default_factory=list)
    contract_flags: list[str] = field(default_factory=list)
    levels: list[str] = field(default_factory=list)
    graph: list[str] = field(default_factory=list)

    def items(self) -> list[str]:
        """Every drift item, one flat list, report order."""
        return [
            *self.missing,
            *self.stale,
            *self.contract_flags,
            *self.levels,
            *self.graph,
        ]

    def dump(self) -> dict[str, list[str]]:
        return asdict(self)


@dataclass
class Edge:
    """One normalised edge: the compose-time view of a declared relationship.
    `declared_on` names the record whose `relationships` carries the fact;
    `inferred` marks a symmetric mirror and a companion edge's mirror.
    """

    source: str
    target: str
    type: str
    edge_class: str
    declared_on: str
    inferred: bool = False
    strength: int | None = None
    articulated_in: str | None = None
    note: str | None = None

    def dump(self) -> dict[str, Any]:
        """JSON shape: the null qualifiers dropped, the structural keys kept."""
        return {key: value for key, value in asdict(self).items() if value is not None}


@dataclass
class Aggregate:
    """The composed union: the records, the derived edge view, the drift
    ledger, and the manifest's tag levels and labels.

    `family_links` holds the links that belong to a family rather than to one
    project: a companion of `family:<id>` lands there, keyed by family id.
    `injected` records which of a parent's links came from a companion
    (parent id, then the link's `url_key`, then the companion id), so an
    editor can tell an injected link from one the parent declares.
    """

    records: list[WorkRecord] = field(default_factory=list)
    edges: list[Edge] = field(default_factory=list)
    drift: DriftReport = field(default_factory=DriftReport)
    labels: dict[str, str] = field(default_factory=dict)
    types: dict[str, str] = field(default_factory=dict)
    themes: dict[str, ThemeEntry] = field(default_factory=dict)
    doors: list[DoorEntry] = field(default_factory=list)
    families: list[FamilyEntry] = field(default_factory=list)
    generated_at: str = ""
    family_links: dict[str, list[Link]] = field(default_factory=dict)
    injected: dict[str, dict[str, str]] = field(default_factory=dict)


# ── The per-entry readers ───────────────────────────────────────────────────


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


def usable_root(entry: ProjectEntry, drift: DriftReport) -> bool:
    """Whether an entry's folder can be read. When it cannot, the drift
    report says so and the entry has no records: `missing-root` for a
    folder that is gone, `unusable-root` with the reason for one that is
    not a folder or cannot be read. Every reader asks this before it reads
    or derives anything from the folder, so one broken folder never stops
    the others."""
    problem = entry.root_problem()
    if problem == MISSING:
        drift.missing.append(f"missing-root: {entry.path}")
    elif problem is not None:
        drift.missing.append(f"unusable-root: {entry.path} ({problem})")
    return problem is None


def load_entry_records(entry: ProjectEntry, drift: DriftReport) -> list[tuple[WorkRecord, str]]:
    """One entry's persisted records, each paired with its origin. A
    read-only entry's one record is derived fresh instead.

    Per entry, not per manifest, so a live feed can swap a single entry's
    disk read for a fresh derivation without duplicating the drift flags.
    """
    records: list[tuple[WorkRecord, str]] = []
    if not usable_root(entry, drift):
        return records
    root = entry.root()
    if entry.read_only:
        return [(stamp_entry(entry, derive_entry_record(entry)), RepoOrigin(entry))]
    path = state_file_path(root)
    if not path.exists():
        drift.missing.append(f"missing-state-file: {root.name}")
        return records
    try:
        envelope = read_state_file(path)
    except StateFileError as exc:
        drift.missing.append(f"unreadable-state-file: {root.name} ({exc.reason})")
        return records
    for _, record in valid_works(envelope, root.name, drift):
        records.append((stamp_entry(entry, record), RepoOrigin(entry)))
    return records


def valid_works(
    envelope: dict[str, Any] | None, label: str, drift: DriftReport
) -> list[tuple[dict[str, Any], WorkRecord]]:
    """The envelope's records that validate, each beside its raw dict; every
    one that does not is flagged under `label` and left out, so one bad
    record never hides its valid siblings."""
    valid: list[tuple[dict[str, Any], WorkRecord]] = []
    written: list[Any] = (envelope or {}).get("works") or []
    for raw, as_written in zip(read_works(envelope), written, strict=True):
        name = raw.get("id", "?") if isinstance(raw, dict) else "?"
        try:
            record = WorkRecord.model_validate(raw)
        except (ValidationError, ValueError, RecursionError):
            drift.missing.append(f"unreadable-state-file: {label} (invalid record {name})")
            continue
        # A record the model cannot write out would stop every projection
        # that carries it, so it is left out like an invalid one.
        if (reason := unwritable(record)) is not None:
            drift.missing.append(f"unreadable-state-file: {label} (record {name}: {reason})")
            continue
        valid.append((raw, record))
        # A record that validates can still carry keys keisaku does not
        # know, at any depth, or values it would write in another form, so
        # a refresh leaves the whole file as it is. It is read, and the
        # drift report says it is stuck. The check reads the record as
        # written, a hand-planted `state` included.
        if (problem := rewrite_problem(as_written)) is not None:
            drift.missing.append(f"unrefreshable-state-file: {label} ({problem})")
    return valid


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


# ── The edge view ───────────────────────────────────────────────────────────


def infer_edges(records: list[WorkRecord]) -> list[Edge]:
    """Normalise every declared relationship into the edge view: mirror the
    symmetric types, canonicalise `succeeds`, leave the rest directed.
    """
    edges: list[Edge] = []
    for record in records:
        for rel in record.relationships:
            base: dict[str, Any] = {
                "type": rel.type.value,
                "edge_class": rel.edge_class,
                "declared_on": record.id,
                "strength": getattr(rel, "strength", None),
                "articulated_in": getattr(rel, "articulated_in", None),
                "note": rel.note,
            }
            if rel.type is NarrativeEdgeType.SUCCEEDS:
                # "A succeeds B" is "B succeeded_by A": one edge, canonical
                # direction, and the declared fact, so not inferred.
                edges.append(
                    Edge(
                        source=rel.target,
                        target=record.id,
                        **{**base, "type": NarrativeEdgeType.SUCCEEDED_BY.value},
                    )
                )
                continue
            edges.append(Edge(source=record.id, target=rel.target, **base))
            if base["type"] in SYMMETRIC_TYPES:
                edges.append(Edge(source=rel.target, target=record.id, inferred=True, **base))
    return edges


# ── Staleness, age, blocked, and the compose-time defaults ──────────────────

_ISO_DATE_LEN = 10  # both `as_of` and `last_updated` derive as ISO dates


def _date_pair(record: WorkRecord) -> tuple[str, str] | None:
    as_of = record.state.as_of if record.state else None
    updated = record.last_updated
    if not as_of or not updated:
        return None
    return as_of[:_ISO_DATE_LEN], updated[:_ISO_DATE_LEN]


def is_stale(record: WorkRecord) -> bool | None:
    """The staleness verdict, computed and never stored: True when the
    state-summary block's `as_of` predates `last_updated`, False when it does
    not, None without both dates. A record with no state block is not stale;
    its contract issues flag it. The drift ledger's `stale` lines and the
    status projection's `stale` read this one rule.
    """
    pair = _date_pair(record)
    if pair is None:
        return None
    as_of, updated = pair
    return as_of < updated


def age_days(as_of: str | None, today: date) -> int | None:
    """Whole days between `as_of` and `today`, computed when a projection is
    emitted and never stored. None without an `as_of`; a date-shaped prefix
    is what counts.
    """
    if not as_of:
        return None
    return (today - date.fromisoformat(as_of[:_ISO_DATE_LEN])).days


def derive_blocked(state: StateBlock | None) -> bool | None:
    """`blocked` as a tri-state view of the hot layer: True when a parsed
    block's holdup opens with the word `BLOCKED` (the state-summary
    contract's rule, `is_blocked`), False when a block was parsed and it does
    not, None when there is no block. Unknown is not "not blocked".
    """
    if state is None:
        return None
    return is_blocked(state.holdup)


def derive_in_production(stage: Stage | None, usage: Usage | None) -> bool | None:
    """The `in_production` default. A project anyone actually uses is in
    production, whatever its maturity, except a seed (`kamae`), which never
    counts even when used. With `usage` unjudged the answer is unknown
    (None), never a silent False.
    """
    if usage is None:
        return None
    if usage is Usage.NONE:
        return False
    return stage is not Stage.KAMAE


def _stage(record: WorkRecord) -> Stage | None:
    return record.state.stage if record.state else None


def _stamp_views(records: list[WorkRecord]) -> None:
    # `blocked` and `status_bucket` are views of `state`, recomputed on every
    # compose, so a value planted in a state file never survives into a view.
    # `in_production` is an override: an authored value wins, and only an
    # absent one takes the default.
    for record in records:
        stage = _stage(record)
        record.blocked = derive_blocked(record.state)
        record.status_bucket = STATUS_BUCKETS.get(stage) if stage is not None else None
        if record.in_production is None:
            record.in_production = derive_in_production(stage, record.usage)


def _flag_stale(record: WorkRecord, drift: DriftReport) -> None:
    pair = _date_pair(record)
    if pair is not None and is_stale(record):
        as_of, updated = pair
        drift.stale.append(f"stale: {record.id} (as_of {as_of} < last_updated {updated})")


# ── Families ────────────────────────────────────────────────────────────────


def _stamp_families(agg: Aggregate) -> None:
    # `family` and `family_role` are compose-time views of the manifest's
    # families block, their one home, and never persisted. A declared member
    # with no record is drift.
    by_id = {record.id: record for record in agg.records}
    for family in agg.families:
        for member in family.all_members():
            record = by_id.get(member)
            if record is None:
                agg.drift.graph.append(f"family-member-unknown: {family.id} -> {member}")
                continue
            record.family = family.id
            record.family_role = family.role_of(member)


# ── Companions ──────────────────────────────────────────────────────────────

# Hosts whose links are a repository, never the thing itself. A companion's
# primary URL skips them.
CODE_HOSTS = frozenset({"github.com", "gitlab.com", "codeberg.org"})


def url_key(url: str) -> str:
    """A URL compared without its scheme, case, or trailing slash."""
    return re.sub(r"^[a-z][a-z0-9+.-]*://", "", url.strip().lower()).rstrip("/")


def _host(url: str) -> str | None:
    """The URL's host without a leading `www.`; None when the URL cannot be
    parsed (an authored link is free text, and one bad link must not stop
    composition)."""
    try:
        return (urlparse(url).hostname or "").removeprefix("www.")
    except ValueError:
        return None


def primary_url(record: WorkRecord) -> str | None:
    """A companion's primary URL: the first of its own links with role
    `live`, else its first link whose URL is not on a code host; None when it
    has neither. A link whose URL cannot be parsed is never chosen."""
    usable = [
        (link, host) for link in record.links if link.url and (host := _host(link.url)) is not None
    ]
    live = next((link.url for link, _ in usable if link.role == "live"), None)
    if live is not None:
        return live
    return next((link.url for link, host in usable if host not in CODE_HOSTS), None)


def inject_link(links: list[Link], link: Link) -> list[Link]:
    """`links` with `link` in it: in the place of an entry with the same URL
    (one entry per URL, the companion's being the more specific judgment),
    else appended, so the first entry stays canonical. A new list; the input
    is untouched."""
    key = url_key(link.url or "")
    for index, entry in enumerate(links):
        if entry.url and url_key(entry.url) == key:
            return [*links[:index], link, *links[index + 1 :]]
    return [*links, link]


def _companion_edge(source: str, target: str, kind: str, declared_on: str = "") -> Edge:
    # The view-only companion edges: declared on the companion, where the
    # manifest put the relation; the parent's mirror is marked inferred.
    return Edge(
        source=source,
        target=target,
        type=kind,
        edge_class="operational",
        declared_on=declared_on or source,
        inferred=bool(declared_on),
        note="manifest",
    )


def _stamp_companions(agg: Aggregate, origins: list[tuple[WorkRecord, str]]) -> list[Edge]:
    """The companion views, a pure function of the records the feed stamped
    (`stamp_entry`): each companion's link injected into its parent's
    `links` (a family target's into `family_links`), and its edges returned,
    `companion_of` and the inferred mirror `has_companion`, operational, for
    a project target only. Nothing here is persisted. A broken pointer is
    drift, never an exception. A companion is never public (`is_public`), so
    an authored `visibility: public` on one is ignored and flagged.
    """
    parents = records_by_id(agg.records)
    edges: list[Edge] = []
    for record, origin in origins:
        target = record.companion_of
        if target is None:
            continue
        if record.visibility == "public":
            agg.drift.graph.append(
                f"companion-visibility: {record.id} (authored visibility: public ignored)"
            )
        family = target.removeprefix(FAMILY_TARGET) if target.startswith(FAMILY_TARGET) else None
        parent = companion_parent(record, parents)
        if family is None:
            if parent is None:
                candidates = parents.get(target, [])
                if len(candidates) == 1:
                    agg.drift.graph.append(f"companion-chain: {record.id} -> {target}")
                else:
                    agg.drift.graph.append(f"companion-parent-unknown: {record.id} -> {target}")
                continue
            edges.append(_companion_edge(record.id, target, "companion_of"))
            edges.append(_companion_edge(target, record.id, "has_companion", declared_on=record.id))
        url = primary_url(record)
        if url is None and isinstance(origin, RepoOrigin):
            # The manifest supplies this link's address. It never belongs to
            # the companion's own links or to any persisted field.
            url = origin.entry.companion_url
        if url is None:
            agg.drift.graph.append(f"companion-no-url: {record.id}")
            continue
        link = Link(label=record.name, url=url, role=record.companion_role)
        if parent is not None:
            parent.links = inject_link(parent.links, link)
            agg.injected.setdefault(parent.id, {})[url_key(url)] = record.id
        else:
            assert family is not None  # a project target without a parent continued above
            agg.family_links[family] = inject_link(agg.family_links.get(family, []), link)
    return edges


# ── The feed's membership and what it withholds ────────────────────────────


def feed_ids(records: list[WorkRecord]) -> frozenset[str]:
    """The ids the portfolio feed carries: every record that `is_public`
    (its visibility says `public` and it is not a companion), unless its id
    is carried by more than one record. Two records with one id are drift,
    and the feed fails closed: neither is published until one is renamed.
    """
    counts = Counter(record.id for record in records)
    return frozenset(
        record.id for record in records if counts[record.id] == 1 and is_public(record)
    )


def _flag_withheld(agg: Aggregate) -> None:
    # What the feed strips is flagged here, so nothing is withheld silently:
    # a public project's narrative edge to a project outside the feed, an
    # `articulated_in` naming one, a family lead outside it, and a duplicated
    # id that would otherwise have been public.
    published = feed_ids(agg.records)
    known = {record.id for record in agg.records}
    for edge in agg.edges:
        if edge.inferred or edge.edge_class != "narrative" or edge.declared_on not in published:
            continue
        other = edge.target if edge.source == edge.declared_on else edge.source
        if other in known and other not in published:
            agg.drift.graph.append(f"edge-to-private: {edge.declared_on} -> {other} ({edge.type})")
        elif edge.articulated_in is not None and edge.articulated_in not in published:
            agg.drift.graph.append(
                f"articulated-in-private: {edge.declared_on} -> {edge.articulated_in}"
            )
    used = {record.family for record in agg.records if record.id in published and record.family}
    for family in agg.families:
        if family.id in used and family.lead is not None and family.lead not in published:
            agg.drift.graph.append(f"family-lead-private: {family.id} -> {family.lead}")
    counts = Counter(record.id for record in agg.records)
    withheld = sorted(
        {record.id for record in agg.records if counts[record.id] > 1 and is_public(record)}
    )
    for work_id in withheld:
        agg.drift.graph.append(f"duplicate-id-withheld: {work_id}")


# ── Drift flags over the union ──────────────────────────────────────────────


def _flag_graph(agg: Aggregate) -> None:
    ids = {record.id for record in agg.records}
    for edge in agg.edges:
        for endpoint in (edge.source, edge.target):
            if endpoint not in ids:
                agg.drift.graph.append(
                    f"dangling-edge: {edge.declared_on} -> {endpoint} ({edge.type})"
                )


def _flag_undeclared(records: list[tuple[WorkRecord, str]], drift: DriftReport) -> None:
    """Flag a record whose id is not the one its manifest entry declares:
    an id judgment beats a declaration, and a state file written before
    declarations were recorded as defaults keeps an earlier declared id.
    Either way the manifest says one thing and the reads another, and the
    line says how to give the project its declared id."""
    for record, origin in records:
        entry = getattr(origin, "entry", None)
        if not isinstance(entry, ProjectEntry) or entry.id is None or record.id == entry.id:
            continue
        drift.graph.append(
            f"declared-id-not-carried: {entry.path} declares {entry.id!r} and its state file "
            f"carries {record.id!r}; to give it its declared id: "
            f"keisaku set {record.id} id null --path {entry.root()}"
        )


def _flag_duplicates(records: list[tuple[WorkRecord, str]], drift: DriftReport) -> None:
    seen: dict[str, list[str]] = {}
    for record, origin in records:
        seen.setdefault(record.id, []).append(origin)
    for work_id, homes in seen.items():
        if len(homes) > 1:
            drift.graph.append(f"duplicate-id: {work_id} ({', '.join(homes)})")


# ── The pipeline ────────────────────────────────────────────────────────────


def assemble(
    manifest: KeisakuManifest, origins: list[tuple[WorkRecord, str]], drift: DriftReport
) -> Aggregate:
    """The view pipeline over an already-loaded union: family stamps, the
    tag-level checks, companion links, the compose-time views, edge inference, and every
    compose-time drift flag. One pipeline, several feeds: `compose` feeds it
    from state files, the live feeds from fresh derivations. `drift` arrives
    seeded with whatever the feed flagged while loading.
    """
    agg = Aggregate(
        records=[record for record, _ in origins],
        drift=drift,
        labels=dict(manifest.labels),
        types=dict(manifest.types),
        themes=dict(manifest.themes),
        doors=list(manifest.doors),
        families=list(manifest.families),
        generated_at=clock.stamp(),
    )
    _stamp_families(agg)
    classify(manifest, agg.records, agg.drift.levels)
    companion_edges = _stamp_companions(agg, origins)
    _stamp_views(agg.records)
    agg.edges = infer_edges(agg.records) + companion_edges

    for record in agg.records:
        _flag_stale(record, agg.drift)
        if record.provenance and record.provenance.contract_issues:
            issues = ", ".join(record.provenance.contract_issues)
            agg.drift.contract_flags.append(f"contract-flags: {record.id}: {issues}")
    _flag_graph(agg)
    _flag_duplicates(origins, agg.drift)
    _flag_undeclared(origins, agg.drift)
    _flag_withheld(agg)
    return agg


def compose(manifest: KeisakuManifest) -> Aggregate:
    """The persisted feed composed: every entry's state file with its live
    hot layer overlaid, then the view pipeline. Reads what exists, derives
    the views, flags the drift. Cold freshness is the refresh's job: a
    compose that quietly re-derived a stale project would erase the drift
    the ledger exists to point at.
    """
    drift = DriftReport()
    origins: list[tuple[WorkRecord, str]] = []
    for entry in manifest.projects:
        origins.extend(load_overlaid_records(entry, drift))
    return assemble(manifest, origins, drift)


# ── The full projection ─────────────────────────────────────────────────────


def family_dump(family: FamilyEntry, links: list[Link] | None = None) -> dict[str, Any]:
    """A family as the full projection carries it: the manifest's entry,
    unset keys left out, with the links its companions put on it."""
    dumped: dict[str, Any] = family.model_dump(exclude_none=True)
    if links:
        dumped["links"] = [link.model_dump(mode="json", exclude_none=True) for link in links]
    return dumped


def families_dump(agg: Aggregate) -> list[dict[str, Any]]:
    """Every family as the full projection carries it, each with the links
    its companions put on it."""
    return [family_dump(family, agg.family_links.get(family.id)) for family in agg.families]


def full_envelope(agg: Aggregate) -> dict[str, Any]:
    """The full projection's JSON shape: every record verbatim (`state` and
    `_keisaku` intact, since the private faces are this projection's point),
    the edge view, the manifest's tag levels and labels, and the drift
    ledger. Private. The public shape is `projection.public_envelope`.
    """
    return {
        "keisaku": SPEC_VERSION,
        "generated_at": agg.generated_at,
        "labels": agg.labels,
        "types": agg.types,
        "themes": {key: theme.model_dump(exclude_none=True) for key, theme in agg.themes.items()},
        "doors": [door.model_dump(exclude_none=True) for door in agg.doors],
        "families": families_dump(agg),
        "works": [dump_record(record) for record in agg.records],
        "edges": [edge.dump() for edge in agg.edges],
        "drift": agg.drift.dump(),
    }
