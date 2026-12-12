"""The work record: one schema, every field classified on two axes.

Each field of `WorkRecord` carries its classification as `Annotated` metadata
on its own declaration:

- **ownership** says who may write it. `derived` is recomputed on every
  refresh, so hand edits are overwritten. `editorial` is a person's judgment:
  no ingest ever touches it, and it is absent until someone judges it.
  `override` is a derived default that a judgment beats, with the default
  recorded beside the judgment so the difference stays visible.
- **face** says who may read it. `public` may cross into the portfolio feed;
  `private` serves only the dashboard, the command line, and agents.

The ownership map (read by the merge engine) and the face map (read by the
feed) are views introspected from these declarations. There is no second
table, and a field without exactly one classification fails at import.

One classification goes below field level: `relationships` is public as a
field, but operational edges are private edge by edge. The feed enforces that
split.
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    model_validator,
)

# The record and projection spec version, stamped into the projection
# envelopes. The state file's own envelope version is
# `statefile.STATE_FILE_VERSION`.
SPEC_VERSION = 1


# ── The two classification axes ──────────────────────────────────────────────


class Ownership(StrEnum):
    """Who may write a field.

    `derived` recomputes on every refresh and overwrites hand edits by design.
    `editorial` is never touched by an ingest. `override` is a computed default
    that an editorial value beats; the default is recorded in
    `_keisaku.derived_defaults` so the drift between judgment and evidence
    stays visible.
    """

    DERIVED = "derived"
    EDITORIAL = "editorial"
    OVERRIDE = "override"


class Face(StrEnum):
    """Who may read a field. Public crosses into the portfolio feed; private
    serves only the dashboard, the command line, and agents.
    """

    PUBLIC = "public"
    PRIVATE = "private"


@dataclass(frozen=True)
class Classified:
    """A field's classification, carried in its `Annotated` metadata."""

    ownership: Ownership
    face: Face


# ── Closed vocabularies the schema commits to ────────────────────────────────
# Open vocabularies (types, themes, tags, door) stay plain strings: their legal
# values are the user's, declared in the manifest, not fixed in this schema.


Visibility = Literal["private", "public"]


class Stage(StrEnum):
    """The lifecycle vocabulary of the state-summary block."""

    KAMAE = "kamae"
    DEV = "dev"
    BETA = "beta"
    PRODUCTION = "production"


class Availability(StrEnum):
    """Distribution: can others get the work, and how."""

    INTERNAL = "internal"  # only its maker can run it
    SHIPPED = "shipped"  # released as software others install
    PUBLISHED = "published"  # live on the open web
    DEMO = "demo"  # a hosted, usable instance


class Usage(StrEnum):
    """Adoption: who actually uses the work. `me` means its maker runs it;
    `others` means people beyond its maker use it.
    """

    NONE = "none"
    ME = "me"
    OTHERS = "others"


class NarrativeEdgeType(StrEnum):
    """The fourteen narrative relationship types: how one work stands to
    another in the story of a body of work."""

    DESCENDS_FROM = "descends_from"
    PAIRED_WITH = "paired_with"
    COMPANION_TO = "companion_to"
    OPERATIONALIZES = "operationalizes"
    PERSONALIZES = "personalizes"
    INTEGRATES = "integrates"
    SUCCEEDED_BY = "succeeded_by"
    SUCCEEDS = "succeeds"
    VALIDATES = "validates"
    USES_PEDAGOGY_OF = "uses_pedagogy_of"
    DOCUMENTS = "documents"
    ARGUES_FOR = "argues_for"
    RESPONDS_TO = "responds_to"
    ILLUSTRATES = "illustrates"


class OperationalEdgeType(StrEnum):
    """The change-propagation types: when one work changes, which others must.

    `consumes_spec_of` names a format contract one work reads from another;
    `part_of` is an embed, where a change to the part changes the whole that
    embeds it; `feeds` is the producer's side of a feed, where a change to what
    one work emits reaches what renders it.

    `companion_of` and its mirror `has_companion` are operational edges too,
    but view-only: computed at compose from the manifest, the one home of a
    companion relation, and never declarable on a record.
    """

    CONSUMES_SPEC_OF = "consumes_spec_of"
    PART_OF = "part_of"
    FEEDS = "feeds"


# ── The edge model: a discriminated union on `edge_class` ────────────────────
# Each class owns its type vocabulary structurally: an operational type on a
# narrative edge cannot be constructed, so it can never reach the public feed.


class NarrativeEdge(BaseModel):
    """A narrative relationship. Public-face: it crosses into the feed
    (without the `edge_class` discriminator, which a reader has no use for).
    """

    edge_class: Literal["narrative"] = "narrative"
    target: str
    type: NarrativeEdgeType
    strength: Literal[1, 2, 3] | None = None
    articulated_in: str | None = None
    note: str | None = None

    @model_validator(mode="after")
    def _strength_is_documents_only(self) -> "NarrativeEdge":
        # Strength qualifies `documents` edges only, defaulting to 1 (topical)
        # when unspecified; any other type must leave it null.
        if self.type is NarrativeEdgeType.DOCUMENTS:
            if self.strength is None:
                self.strength = 1
        elif self.strength is not None:
            raise ValueError("strength is only for documents-type edges")
        return self


class OperationalEdge(BaseModel):
    """A change-propagation edge. Private-face edge by edge: the feed carries
    narrative edges only.
    """

    edge_class: Literal["operational"]
    target: str
    type: OperationalEdgeType
    note: str | None = None


def _default_edge_class(value: Any) -> Any:
    # An edge written without `edge_class` is narrative: the common case needs
    # no discriminator, and an operational edge must say so.
    if isinstance(value, dict) and "edge_class" not in value:
        return {**value, "edge_class": "narrative"}
    return value


Relationship = Annotated[
    Annotated[NarrativeEdge | OperationalEdge, Field(discriminator="edge_class")],
    BeforeValidator(_default_edge_class),
]


# ── Structured sub-shapes ────────────────────────────────────────────────────

# A role types a link, not a work. `live` is the thing itself, `demo` a demo
# instance, `sales` a page that sells it, `informational` a page that explains it.
Role = Literal["live", "demo", "sales", "informational"]
ROLES: tuple[str, ...] = ("live", "demo", "sales", "informational")


class Link(BaseModel):
    """One place the work can be reached. The first entry in the list is
    canonical. `role` is optional: a derived link carries none until judged.
    """

    label: str
    url: str | None = None
    role: Role | None = None


class ImageRef(BaseModel):
    """One image. `caption` applies to gallery entries only."""

    url: str
    alt: str
    caption: str | None = None


class Images(BaseModel):
    """A preview for the work's card, plus an optional gallery."""

    preview: ImageRef | None = None
    gallery: list[ImageRef] = Field(default_factory=list)


class StateBlock(BaseModel):
    """The hot layer, read from a state-summary block.

    Private-face in its entirety: it feeds the dashboard and agents, never the
    feed. `stage` reaches the feed only as the coarse `status_bucket`.
    """

    stage: Stage | None = None
    last: str | None = None
    next: str | None = None
    holdup: str | None = None
    as_of: str | None = None


class KeisakuProvenance(BaseModel):
    """Where the record came from and when.

    `generated_at` is a wall-clock stamp and sits outside the content: two
    refreshes of unchanged sources differ only there. `derived_defaults`
    records what the ingest computed for every override-class field on this
    refresh; a record value that differs from its recorded default is the
    override, and the drift between judgment and evidence stays visible.
    `contract_issues` holds the ingests' degradation flags.
    """

    generated_at: str
    generator_version: str
    sources: dict[str, str] = Field(default_factory=dict)
    derived_defaults: dict[str, Any] = Field(default_factory=dict)
    contract_issues: list[str] = Field(default_factory=list)


# ── The work record ──────────────────────────────────────────────────────────

_EDITORIAL_PUBLIC = Classified(Ownership.EDITORIAL, Face.PUBLIC)
_DERIVED_PUBLIC = Classified(Ownership.DERIVED, Face.PUBLIC)
_OVERRIDE_PUBLIC = Classified(Ownership.OVERRIDE, Face.PUBLIC)
_EDITORIAL_PRIVATE = Classified(Ownership.EDITORIAL, Face.PRIVATE)
_DERIVED_PRIVATE = Classified(Ownership.DERIVED, Face.PRIVATE)
_OVERRIDE_PRIVATE = Classified(Ownership.OVERRIDE, Face.PRIVATE)


class WorkRecord(BaseModel):
    """One work, every field classified on both axes. Editorial fields are
    absent until judged: None or empty until a person writes them, and left
    out of the state file while absent.
    """

    model_config = ConfigDict(populate_by_name=True)

    # Identity
    id: Annotated[str, _OVERRIDE_PUBLIC]
    name: Annotated[str, _OVERRIDE_PUBLIC]

    # Cold facts
    repo: Annotated[str | None, _DERIVED_PUBLIC] = None
    license: Annotated[str | None, _DERIVED_PUBLIC] = None
    tech_stack: Annotated[str | None, _DERIVED_PUBLIC] = None
    created: Annotated[str | None, _OVERRIDE_PUBLIC] = None
    last_updated: Annotated[str | None, _DERIVED_PUBLIC] = None
    # Seeded from the declared runtime dependencies; a judgment replaces them.
    tags: Annotated[list[str], _OVERRIDE_PUBLIC] = Field(default_factory=list)
    links: Annotated[list[Link], _OVERRIDE_PUBLIC] = Field(default_factory=list)

    # Descriptions: `metadata/description.md` provides the derived default;
    # a judgment in the state file beats it.
    short_description: Annotated[str | None, _OVERRIDE_PUBLIC] = None
    substantive_description: Annotated[list[str], _OVERRIDE_PUBLIC] = Field(default_factory=list)

    # Presentation judgments
    hero: Annotated[str | None, _EDITORIAL_PUBLIC] = None
    images: Annotated[Images | None, _EDITORIAL_PUBLIC] = None
    importance: Annotated[int | None, Field(ge=1, le=10), _EDITORIAL_PUBLIC] = None

    # The feed gate. Absent means private: a work enters the feed only when
    # someone says so. Private-face because it shapes the feed and is not
    # itself feed content.
    visibility: Annotated[Visibility | None, _EDITORIAL_PRIVATE] = None
    # `false` means "in the feed, not prominent"; absent leaves it to the reader.
    prominent: Annotated[bool | None, _EDITORIAL_PUBLIC] = None

    # Distribution and adoption. `in_production` is a default computed from
    # `usage` and the stage, which a judgment beats: the default cannot tell an
    # engine its maker runs every day from a demo nobody uses. `usage` stays
    # private; `in_production` is its public summary.
    availability: Annotated[Availability | None, _EDITORIAL_PUBLIC] = None
    usage: Annotated[Usage | None, _EDITORIAL_PRIVATE] = None
    in_production: Annotated[bool | None, _OVERRIDE_PUBLIC] = None

    # Tag levels. Ids come from the manifest's vocabularies.
    types: Annotated[list[str], _EDITORIAL_PUBLIC] = Field(default_factory=list)
    themes: Annotated[list[str], _EDITORIAL_PUBLIC] = Field(default_factory=list)
    door: Annotated[str | None, _EDITORIAL_PUBLIC] = None
    # Eligible to introduce its door; the reader chooses which one does.
    featured: Annotated[bool | None, _EDITORIAL_PUBLIC] = None
    sort_order_within_door: Annotated[int | None, _EDITORIAL_PUBLIC] = None

    # Family. Stamped at compose from the manifest's families block, its one
    # home, and never persisted: a family is a relation, and copying it into
    # every member's state file would give one fact many homes.
    family: Annotated[str | None, _DERIVED_PUBLIC] = None
    family_role: Annotated[Literal["lead", "member", "attached"] | None, _DERIVED_PUBLIC] = None

    # Companion. Stamped from the work's manifest entry, the one home of the
    # relation, and never persisted. `companion_of` is the target as declared
    # (a work id or `family:<id>`); `companion_role` is the role of the link
    # the companion puts on its parent. Private: the feed never shows a
    # companion, only its link.
    companion_of: Annotated[str | None, _DERIVED_PRIVATE] = None
    companion_role: Annotated[Role | None, _DERIVED_PRIVATE] = None

    # The graph: public as a field; operational edges are private per edge,
    # and the feed enforces the split.
    relationships: Annotated[list[Relationship], _EDITORIAL_PUBLIC] = Field(default_factory=list)

    # A free mapping the tool carries to the feed as written, for whatever an
    # instance wants to say that this schema does not.
    extra: Annotated[dict[str, Any], _EDITORIAL_PUBLIC] = Field(default_factory=dict)

    # The hot layer and its views, all private.
    # `headline`: one line derived from `state.next` (`headline.py` owns the
    # rule); an authored headline beats it. The derived one is computed at
    # read from the live state-summary block (`overlay.py`); only an authored
    # one is persisted. Private because it summarizes private hot text.
    headline: Annotated[str | None, _OVERRIDE_PRIVATE] = None
    # `blocked`: a tri-state view of `state.holdup`'s `BLOCKED:` prefix,
    # stamped at compose and never persisted. Unknown is not "not blocked",
    # so a record with no block reads None.
    blocked: Annotated[bool | None, _DERIVED_PRIVATE] = None
    # `state`: the hot layer itself, derived at every read and never persisted.
    state: Annotated[StateBlock | None, _DERIVED_PRIVATE] = None
    # A coarse, public reading of the stage, stamped at compose.
    status_bucket: Annotated[
        Literal["production", "in-development", "seed"] | None, _DERIVED_PUBLIC
    ] = None
    provenance: Annotated[
        KeisakuProvenance | None,
        Field(alias="_keisaku"),
        _DERIVED_PRIVATE,
    ] = None


# Fields the state file never carries. `state` is the hot layer: it lives in
# the state-summary block and is derived at every read, so a persisted copy
# could only ever be a stale one. `blocked` and `status_bucket` are compose
# views of `state`; `family`, `family_role`, `companion_of` and
# `companion_role` are stamps from the manifest. Their classes are unchanged:
# this says where they live, not who may write them. `headline` is persisted
# only when authored (see `statefile.persisted_dump`).
NOT_PERSISTED = frozenset(
    {
        "status_bucket",
        "state",
        "blocked",
        "family",
        "family_role",
        "companion_of",
        "companion_role",
    }
)


# ── Introspected views of the declarations ───────────────────────────────────


def classification(model: type[BaseModel] = WorkRecord) -> dict[str, Classified]:
    """The two-axis map, read off the field declarations. Raises on a field
    without exactly one `Classified` marker: a field cannot exist unclassified.
    """
    result: dict[str, Classified] = {}
    for field_name, info in model.model_fields.items():
        marks = [m for m in info.metadata if isinstance(m, Classified)]
        if len(marks) != 1:
            raise TypeError(
                f"{model.__name__}.{field_name} carries {len(marks)} Classified "
                "markers; every field must carry exactly one"
            )
        result[field_name] = marks[0]
    return result


# Fail at import, not at first use, if a declaration is unclassified.
classification()


def is_public(record: WorkRecord) -> bool:
    """Whether the record may enter the feed: its visibility says `public`
    and it is not a companion. Absent visibility is private, and a companion
    never appears in the feed as a row of its own; only its link does.
    """
    return record.visibility == "public" and record.companion_of is None


def ownership_map() -> dict[str, Ownership]:
    """Field to ownership class, for the merge engine."""
    return {name: spec.ownership for name, spec in classification().items()}


def face_map() -> dict[str, Face]:
    """Field to face class, for the feed."""
    return {name: spec.face for name, spec in classification().items()}


def field_key(field_name: str) -> str:
    """The serialized key for a field (its alias when one exists): the name a
    raw on-disk record uses. `provenance` serializes as `_keisaku`.
    """
    alias = WorkRecord.model_fields[field_name].alias
    return alias if alias is not None else field_name


def is_empty_declaration(value: Any) -> bool:
    """Whether a serialized value is an empty container. An empty list or
    mapping declares nothing, so it is not a fact: the state file omits it and
    the merge treats it as never judged.
    """
    return isinstance(value, list | dict) and not value


def dump_record(record: WorkRecord) -> dict[str, Any]:
    """Serialize a record for the state file: aliased keys, absent fields
    omitted, and top-level empty containers omitted.
    """
    data = record.model_dump(mode="json", by_alias=True, exclude_none=True)
    return {key: value for key, value in data.items() if not is_empty_declaration(value)}
