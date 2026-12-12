"""The public projection: `public.json`, the portfolio feed.

This is the one file keisaku writes that is meant to leave the machine, so
its boundary is structural rather than a list of things to remember to
remove:

- **Membership.** A project is in the feed only when `feed_ids` says so: its
  `visibility` is `public` (absent means private), it is not a companion, and
  no other record carries its id.
- **Fields.** Only fields the face map calls public are serialised at all. A
  private field (the hot layer `state`, `headline`, `blocked`, `usage`,
  `visibility`, the companion pair, the `_keisaku` provenance) is never
  dumped, so no value in it can reach the output, whatever it holds.
- **Edges.** `relationships` is public as a field and private edge by edge:
  only narrative edges cross, only when their target is in the feed, and an
  `articulated_in` crosses only when it names a project in the feed. The
  `edge_class` discriminator is dropped; every edge in the feed is narrative.
- **The remote.** `repo` crosses only as an http(s) address with a host,
  no credentials, and no query. A remote kept as written (an SSH or
  scp-style address, a local path) can name a private host or a home
  folder, so it stays in the private projections. The harvesters already
  strip credentials from every address they derive (`ingest/repo.py`);
  this check is the feed's own.
- **The envelope.** The labels and the type and theme vocabularies cross
  whole. A door or a family crosses only when a project in the feed uses it,
  and a family's lead only when the lead is in the feed.

No edge list, no drift report, and no state-summary text appear anywhere in
the feed. A companion never appears as a work; its link does, on its parent
or its family. The contract a reader codes against is `docs/portfolio-feed.md`.
"""

from typing import Any
from urllib.parse import urlsplit

from keisaku.aggregate import Aggregate, feed_ids
from keisaku.manifest import FamilyEntry
from keisaku.models import SPEC_VERSION, Face, Link, WorkRecord, face_map, is_empty_declaration


def public_fields() -> set[str]:
    """The field names the face map calls public, read at call time from
    the declarations: a field added later is covered without a second list."""
    return {name for name, face in face_map().items() if face is Face.PUBLIC}


def is_public_address(url: str) -> bool:
    """Whether a URL is an address anyone can follow: http(s), a host, no
    credentials, and no query (where a key can travel)."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    return (
        parts.scheme in {"http", "https"}
        and bool(parts.hostname)
        and parts.username is None
        and parts.password is None
        and not parts.query
    )


def _public_edges(edges: list[dict[str, Any]], published: frozenset[str]) -> list[dict[str, Any]]:
    crossed: list[dict[str, Any]] = []
    for edge in edges:
        if edge.get("edge_class") != "narrative" or edge.get("target") not in published:
            continue
        clean = {key: value for key, value in edge.items() if key != "edge_class"}
        if clean.get("articulated_in") not in published:
            clean.pop("articulated_in", None)
        crossed.append(clean)
    return crossed


def public_projection(record: WorkRecord, published: frozenset[str]) -> dict[str, Any]:
    """The public-face subset of one record. `published` is the feed's
    membership (`feed_ids`): an edge or an `articulated_in` pointing outside
    it is stripped, and the aggregate flags the strike in the drift report.
    """
    data = record.model_dump(mode="json", by_alias=True, exclude_none=True, include=public_fields())
    projected = {key: value for key, value in data.items() if not is_empty_declaration(value)}
    if "relationships" in projected:
        edges = _public_edges(projected.pop("relationships"), published)
        if edges:
            projected["relationships"] = edges
    repo = projected.get("repo")
    if repo is not None and not is_public_address(repo):
        del projected["repo"]
    return projected


def public_family(
    family: FamilyEntry, links: list[Link] | None, published: frozenset[str]
) -> dict[str, Any]:
    """A family as the feed carries it: its id and name, its `closeness`
    when set, its `lead` when the lead is in the feed, and the links its
    companions put on it. Membership is on the works (`family`,
    `family_role`), never listed here."""
    dumped: dict[str, Any] = {"id": family.id, "name": family.name}
    if family.closeness is not None:
        dumped["closeness"] = family.closeness
    if family.lead is not None and family.lead in published:
        dumped["lead"] = family.lead
    if links:
        dumped["links"] = [link.model_dump(mode="json", exclude_none=True) for link in links]
    return dumped


def public_envelope(agg: Aggregate) -> dict[str, Any]:
    """The portfolio feed: the spec version, when it was composed, the
    manifest's labels and vocabularies, the doors and families the feed's
    works use, and the works themselves, in manifest order."""
    published = feed_ids(agg.records)
    works = [
        public_projection(record, published) for record in agg.records if record.id in published
    ]
    doors_used = {work["door"] for work in works if "door" in work}
    families_used = {work["family"] for work in works if "family" in work}
    return {
        "keisaku": SPEC_VERSION,
        "generated_at": agg.generated_at,
        "labels": dict(agg.labels),
        "types": dict(agg.types),
        "themes": {key: theme.model_dump(exclude_none=True) for key, theme in agg.themes.items()},
        "doors": [
            door.model_dump(exclude_none=True) for door in agg.doors if door.id in doors_used
        ],
        "families": [
            public_family(family, agg.family_links.get(family.id), published)
            for family in agg.families
            if family.id in families_used
        ],
        "works": works,
    }
