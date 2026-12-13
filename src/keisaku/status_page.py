"""The Projects page: every project in one list, with its stage, its next
step, its holdup, and its Kamae chain a click away.

The page renders the status envelope (`status_projection.status_envelope`)
and nothing else about the projects, so what it shows is exactly what
`status.json` says. Each project is one line that opens to its full
state-summary text (last, holdup, next), escaped and kept as written. The
list starts in the order of attention: blocked, then stale, then the newest
state memory, with the projects whose state memory cannot be read at the end
by name. A companion follows the project it serves and never moves ahead of
it on its own account.

The manifest's tag levels shape the page only where they are declared. A
level with nothing declared adds no column, no grouping and no control, so a
manifest with only `projects:` gives a page of projects and their state. Every
heading and control for a level takes its word from the manifest's `labels`.

In edit mode each open line also carries a form for the judgments a person
makes (visibility, importance, door, availability, production), and the
links' roles. The page imports without the dashboard's server packages: it
is plain rendering, and the web app (`keisaku.web`) serves it.
"""

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from functools import partial
from pathlib import Path
from typing import Any, Literal

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from keisaku.aggregate import age_days, url_key
from keisaku.manifest import FAMILY_TARGET, KeisakuManifest, label_words
from keisaku.models import ROLES, Availability, WorkRecord
from keisaku.status_projection import STATUS_FIELDS, needs_me_order

# The stage order, production first. A null stage reads `unset`.
STAGE_ORDER = ("production", "beta", "dev", "kamae", "unset")

ENVIRONMENT = Environment(
    loader=FileSystemLoader(Path(__file__).parent / "templates"),
    autoescape=True,
    undefined=StrictUndefined,
    trim_blocks=True,
    lstrip_blocks=True,
)


def plural(word: str) -> str:
    """An English plural for a label word, for headings that count: `Door`
    becomes `Doors`, `Family` becomes `Families`, `Class` becomes
    `Classes`."""
    lower = word.lower()
    if lower.endswith("y") and lower[-2:-1] not in ("", *"aeiou"):
        return word[:-1] + "ies"
    if lower.endswith(("s", "x", "z", "ch", "sh")):
        return word + "es"
    return word + "s"


@dataclass(frozen=True)
class PageLevels:
    """What the page knows of the manifest's tag levels: the words to show,
    and each level's declared vocabulary. An empty level shows nothing."""

    labels: dict[str, str] = field(default_factory=lambda: label_words({}))
    types: dict[str, str] = field(default_factory=dict)
    themes: dict[str, str] = field(default_factory=dict)
    doors: list[tuple[str, str]] = field(default_factory=list)
    families: bool = False

    @classmethod
    def from_manifest(cls, manifest: KeisakuManifest) -> "PageLevels":
        return cls(
            labels=label_words(manifest.labels),
            types=dict(manifest.types),
            themes={key: theme.label for key, theme in manifest.themes.items()},
            doors=[(d.id, d.name) for d in sorted(manifest.doors, key=lambda d: d.number)],
            families=bool(manifest.families),
        )

    def word(self, key: str) -> str:
        """The word for a level, as written."""
        return self.labels[key]

    def words(self, key: str) -> str:
        """The plural of a level's word."""
        return plural(self.labels[key])

    def lower(self, key: str) -> str:
        """The word for a level inside a sentence."""
        return self.labels[key].lower()

    def door_name(self, door_id: str | None) -> str | None:
        return dict(self.doors).get(door_id or "", door_id)


def type_of(row: Mapping[str, Any]) -> str | None:
    """The row's first type: the one the Type column and grouping use."""
    types: list[str] = row["types"]
    return types[0] if types else None


def repo_age_days(row: Mapping[str, Any], today: date) -> int | None:
    """Whole days since the repository last moved (`last_updated`, its last
    commit), counted to `today` the way `age_days` counts the state memory's
    `as_of`. The page passes the envelope's own date, so the page stays a
    function of the envelope alone."""
    updated: str | None = row["last_updated"]
    return age_days(updated, today)


def row_note(row: Mapping[str, Any]) -> str | None:
    """The muted line that stands in for a missing headline: `no state
    memory` when there is no Kamae 6 at all, else the flags its parse raised.
    None when the row has a headline, or nothing explains its absence."""
    if row["headline"]:
        return None
    issues: list[str] = row["contract_issues"]
    if "no-contract-source" in issues:
        return "no state memory"
    return f"state memory: {', '.join(issues)}" if issues else None


# A state memory the page cannot read: no file at all, or a block the parser
# refused.
FOLD_ISSUES = ("no-contract-source", "token-missing")

# The identity keys the search reads from `data-q`. The script adds every
# piece of hot text from the page itself (each element of class `s`).
SEARCH_FIELDS = ("name", "id", "family", "stage")


@dataclass
class ShadeGroup:
    """One header of a grouping: a family, a type, or a door, with its rows
    in the page's default order (each parent's companions after it)."""

    key: str
    tag: str
    rows: list[dict[str, Any]] = field(default_factory=list)
    label: str = ""

    def __post_init__(self) -> None:
        self.label = self.label or self.key

    @property
    def count(self) -> int:
        return len(self.rows)

    @property
    def blocked(self) -> int:
        return sum(1 for row in self.rows if row["blocked"] is True)

    @property
    def stale(self) -> int:
        return sum(1 for row in self.rows if row["stale"] is True)


def stage_of(row: Mapping[str, Any]) -> str:
    """The row's stage word; null, or anything outside the four, is `unset`."""
    stage = row["stage"]
    return stage if stage in STAGE_ORDER else "unset"


def stage_rank(row: Mapping[str, Any]) -> int:
    """Production 0 to unset 4: the stage order as a sort key."""
    return STAGE_ORDER.index(stage_of(row))


def age_label(days: int | None) -> str:
    """A short span for the age columns: days under two weeks, whole weeks
    under eight, whole 30-day months under a year, then years. Whole units
    round down; null is a dash."""
    if days is None:
        return "—"
    if days < 14:
        return f"{days}d"
    if days < 56:
        return f"{days // 7}w"
    if days < 365:
        return f"{days // 30}mo"
    return f"{days // 365}y"


def is_folded(row: Mapping[str, Any]) -> bool:
    """True when the page has no readable state memory to show for the row:
    no Kamae 6, a refused block, or neither a headline nor a last line. Such
    rows close the default order."""
    issues: list[str] = row["contract_issues"]
    if any(issue in issues for issue in FOLD_ISSUES):
        return True
    return row["headline"] is None and row["last"] is None


def _name_key(row: Mapping[str, Any]) -> str:
    return str(row["name"] or row["id"]).casefold()


def needs_me_rows(works: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Every readable row in the order of attention: the head of the page's
    default order."""
    return needs_me_order([row for row in works if not is_folded(row)])


def folded_rows(works: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The rows with no readable state memory, by name: the tail of the
    page's default order."""
    return sorted((row for row in works if is_folded(row)), key=_name_key)


# ── companions on the page ──────────────────────────────────────────────────


def family_target(row: Mapping[str, Any]) -> str | None:
    """The family a companion row explains (`family:<id>`), else None."""
    target: str | None = row["companion_of"]
    if target is None or not target.startswith(FAMILY_TARGET):
        return None
    return target.removeprefix(FAMILY_TARGET)


def nested(works: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Parent id to its companions, in manifest order: every companion whose
    `companion_of` names a row on the page that is not itself a companion.
    These lines follow their parent and are never ranked on their own."""
    by_id = {row["id"]: row for row in works}
    kids: dict[str, list[dict[str, Any]]] = {}
    for row in works:
        parent = by_id.get(row["companion_of"] or "")
        if parent is not None and parent is not row and parent["companion_of"] is None:
            kids.setdefault(parent["id"], []).append(row)
    return kids


def unplaced_note(row: Mapping[str, Any], works: list[dict[str, Any]], word: str) -> str | None:
    """The note on a companion line the page cannot nest: its target names
    no row, or names another companion. None for every other row. `word` is
    the companion label, as it reads inside a sentence."""
    target = row["companion_of"]
    if target is None or family_target(row) is not None:
        return None
    if any(row in rows for rows in nested(works).values()):
        return None
    if any(other["id"] == target for other in works):
        return f"{word} of {target}, which is itself a {word}"
    return f"{word} of {target}, which is not on this page"


def _attached(works: list[dict[str, Any]]) -> set[str]:
    return {row["id"] for rows in nested(works).values() for row in rows}


def _with_companions(
    rows: list[dict[str, Any]], kids: dict[str, list[dict[str, Any]]]
) -> list[dict[str, Any]]:
    return [line for row in rows for line in (row, *kids.get(row["id"], []))]


def shade_rows(works: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The page's one list in its default order: the order of attention over
    every readable row, then the unreadable ones by name, every project once.
    Only parents are ranked; each parent's companions follow it in manifest
    order, so a companion's own blocked or stale state never lifts its
    parent. A family's companion, or one whose parent is not on the page, is
    a line of its own."""
    attached = _attached(works)
    tops = [row for row in works if row["id"] not in attached]
    return _with_companions(needs_me_rows(tops) + folded_rows(tops), nested(works))


def _top_rows(works: list[dict[str, Any]]) -> list[dict[str, Any]]:
    attached = _attached(works)
    return [row for row in shade_rows(works) if row["id"] not in attached]


def _type_buckets(levels: PageLevels, tag: str) -> dict[str, ShadeGroup]:
    """One group per declared type, in vocabulary order, then one for the
    rows with none."""
    buckets = {
        key: ShadeGroup(key=key, label=label, tag=tag) for key, label in levels.types.items()
    }
    buckets[""] = ShadeGroup(key="", label=f"no {levels.lower('type')}", tag=tag)
    return buckets


def family_groups(works: list[dict[str, Any]], levels: PageLevels) -> list[ShadeGroup]:
    """Group by family: families in the order they first appear (manifest
    order), then the projects with no family, by type when types are
    declared. Rows in the default order; empty groups absent. A companion
    follows its parent in the parent's group; a family's companion heads its
    family's group. Headers read the family's name."""
    family_tag = levels.lower("family")
    families: dict[str, ShadeGroup] = {}
    for row in works:
        for key in (row["family"], family_target(row)):
            if key:
                group = families.setdefault(key, ShadeGroup(key=key, tag=family_tag))
                if row["family"] == key and row["family_name"]:
                    group.label = row["family_name"]
    kids = nested(works)
    without = f"no {family_tag}"
    if levels.types:
        tail = _type_buckets(levels, without)
    else:
        tail = {"": ShadeGroup(key="", label=without, tag="")}
    for row in _top_rows(works):
        target = family_target(row)
        if target:
            families[target].rows.insert(
                sum(1 for r in families[target].rows if family_target(r)), row
            )
            continue
        if row["family"]:
            group = families[row["family"]]
        else:
            group = tail[type_of(row) or ""] if levels.types else tail[""]
        group.rows.extend((row, *kids.get(row["id"], [])))
    return [group for group in (*families.values(), *tail.values()) if group.rows]


def type_groups(works: list[dict[str, Any]], levels: PageLevels) -> list[ShadeGroup]:
    """Group by first type, in vocabulary order, then the untyped; rows in
    the default order; empty groups absent. A companion follows its parent
    in the parent's group."""
    groups = _type_buckets(levels, levels.lower("type"))
    kids = nested(works)
    for row in _top_rows(works):
        groups[type_of(row) or ""].rows.extend((row, *kids.get(row["id"], [])))
    return [group for group in groups.values() if group.rows]


def door_groups(works: list[dict[str, Any]], levels: PageLevels) -> list[ShadeGroup]:
    """Group by door: the declared doors in their order, then the rows with
    no door."""
    tag = levels.lower("door")
    buckets = {key: ShadeGroup(key=key, label=label, tag=tag) for key, label in levels.doors}
    kids = nested(works)
    for row in _top_rows(works):
        key = row["door"] or ""
        if key not in buckets:
            buckets[key] = ShadeGroup(key=key, label=key or f"no {tag}", tag=tag)
        buckets[key].rows.extend((row, *kids.get(row["id"], [])))
    return [bucket for bucket in buckets.values() if bucket.rows]


def stripes(rows: list[dict[str, Any]], works: list[dict[str, Any]]) -> dict[str, bool]:
    """Each line's zebra stripe in the default order: parents alternate, and
    a nested companion carries its parent's stripe. The script stripes the
    same way after every sort, grouping or search."""
    attached = _attached(works)
    result: dict[str, bool] = {}
    odd = False
    shade = False
    for row in rows:
        if row["id"] not in attached:
            shade, odd = odd, not odd
        result[row["id"]] = shade
    return result


def group_index(groups: list[ShadeGroup]) -> dict[str, int]:
    """Each project's group, as the group's position: the attribute the
    script buckets by."""
    return {row["id"]: i for i, group in enumerate(groups) for row in group.rows}


def search_text(row: Mapping[str, Any], levels: PageLevels) -> str:
    """The row's identity keys for `data-q`: name, id, family, stage, then
    its type labels, lower-cased, one per line so a query never matches
    across two of them. A null stage reads `unset`; other nulls are skipped.
    The script adds the hot text and the door from the page itself."""
    values = {**row, "stage": stage_of(row)}
    keys = [str(values[name]) for name in SEARCH_FIELDS if values.get(name)]
    keys.extend(levels.types.get(type_id, type_id) for type_id in row["types"])
    return "\n".join(key.lower() for key in keys)


def drift_count(drift: Mapping[str, list[str]]) -> int:
    """Every item across the drift report's lists."""
    return sum(len(items) for items in drift.values())


@dataclass(frozen=True)
class Column:
    """One column of the list: its cell class, heading, sort type, width,
    an optional tooltip for the heading, and its share of the second row
    when the list is narrow and every cell but the name and Next moves
    there (`narrow`, a grid track)."""

    key: str
    heading: str
    sort: Literal["text", "number", "flag"]
    width: str
    title: str = ""
    narrow: str = "minmax(0,1fr)"


def columns(levels: PageLevels) -> list[Column]:
    """The list's columns. Type and door appear only when declared. A fixed
    width is wide enough for its heading and the heading's sort arrow."""
    cols = [Column("name", "Project", "text", "minmax(0,1.6fr)")]
    if levels.types:
        cols.append(Column("type", levels.word("type"), "text", "5.5rem", narrow="minmax(0,1.2fr)"))
    cols += [
        # The stage's chip is the widest short value: it gets the most room.
        Column("stage", "Stage", "number", "6.3rem", narrow="minmax(0,2fr)"),
        Column(
            "state",
            "State",
            "number",
            "4rem",
            "days since the state memory last changed",
            narrow="minmax(0,.9fr)",
        ),
        Column(
            "repo",
            "Repo",
            "number",
            "3.8rem",
            "days since the repository last moved",
            narrow="minmax(0,.9fr)",
        ),
        Column("blocked", "Blocked", "flag", "5.4rem", narrow="minmax(0,1.3fr)"),
        Column("stale", "Stale", "flag", "4rem", narrow="minmax(0,1.1fr)"),
        Column("next", "Next", "text", "minmax(0,1.6fr)"),
    ]
    if levels.doors:
        cols.append(
            Column(
                "door",
                levels.word("door"),
                "number",
                "minmax(4.5rem,.7fr)",
                narrow="minmax(0,1.3fr)",
            )
        )
    return cols


# ── edit mode ────────────────────────────────────────────────────────────────

# Where a project's judgments are written: its own state file, or nowhere,
# for a read-only project.
EditHome = Literal["source", "read-only"]


@dataclass(frozen=True)
class ClassificationView:
    """A project's tag levels as the classification panel shows them."""

    work_id: str
    types: list[str]
    themes: list[str]
    companion_of: str | None
    door: str | None
    featured: bool

    @property
    def parent(self) -> str | None:
        """The project a companion takes its types, themes and door from."""
        if self.companion_of and not self.companion_of.startswith(FAMILY_TARGET):
            return self.companion_of
        return None

    @classmethod
    def from_record(cls, record: WorkRecord) -> "ClassificationView":
        return cls(
            record.id,
            list(record.types),
            list(record.themes),
            record.companion_of,
            record.door,
            bool(record.featured),
        )

    @classmethod
    def from_row(cls, row: Mapping[str, Any]) -> "ClassificationView":
        return cls(
            row["id"],
            list(row["types"]),
            list(row["themes"]),
            row["companion_of"],
            row["door"],
            bool(row["featured"]),
        )


@dataclass
class LinkJudgment:
    """One of a project's links as the edit form shows it. An own link
    (`index` into the persisted `links`) writes the project's state file; a
    link a companion put there (`via`, the companion's id) writes that
    companion's `role:` in the manifest. `slot` names its select in the
    form."""

    slot: str
    label: str
    url: str | None
    role: str | None
    index: int | None = None
    via: str | None = None
    via_name: str | None = None

    @property
    def vals(self) -> str:
        """The values its select posts beside the form (hx-vals)."""
        target: dict[str, Any] = {"via": self.via} if self.via else {"index": self.index}
        return json.dumps({"slot": self.slot, **target})


@dataclass
class Judgments:
    """What the edit form needs beyond the status row: the visibility as
    judged, `prominent`, the authored `importance`, `door`, `featured`,
    `availability` and `in_production` (None when unjudged, beside the
    `in_production_shown` its default gives), and its links, each marked own
    or a companion's."""

    id: str
    name: str
    companion_of: str | None
    visibility: str
    prominent: bool | None
    importance: int | None
    door: str | None
    availability: str | None
    in_production: bool | None
    in_production_shown: bool | None
    links: list[LinkJudgment] = field(default_factory=list)
    edit_home: EditHome = "source"
    featured: bool = False


def judgments_for(
    persisted: WorkRecord,
    composed: WorkRecord,
    injected: Mapping[str, str],
    names: Mapping[str, str],
    *,
    edit_home: EditHome = "source",
) -> Judgments:
    """One project's Judgments: the authored values from its persisted
    record (no compose stamp on it), the effective door, `in_production` and
    links from its composed record. A link is a companion's when `injected`
    (link key to companion id, the aggregate's `injected[parent]`) names its
    address; an own link's `index` is its place in the persisted list."""
    links: list[LinkJudgment] = []
    used: set[int] = set()
    for position, entry in enumerate(composed.links):
        via = injected.get(url_key(entry.url)) if entry.url else None
        index = None
        if via is None:
            index = next(
                i for i, own in enumerate(persisted.links) if i not in used and own == entry
            )
            used.add(index)
        links.append(
            LinkJudgment(
                slot=f"role-{position}",
                label=entry.label,
                url=entry.url,
                role=entry.role,
                index=index,
                via=via,
                via_name=names.get(via) if via else None,
            )
        )
    return Judgments(
        id=persisted.id,
        name=persisted.name,
        companion_of=composed.companion_of,
        visibility=persisted.visibility or "private",
        prominent=persisted.prominent,
        importance=persisted.importance,
        door=composed.door,
        featured=bool(composed.featured),
        availability=persisted.availability.value if persisted.availability else None,
        in_production=persisted.in_production,
        in_production_shown=composed.in_production,
        links=links,
        edit_home=edit_home,
    )


def judge_context(levels: PageLevels) -> dict[str, Any]:
    """What every judge form shares: the option lists and the words."""
    return {
        "roles": ROLES,
        "availability_options": [a.value for a in Availability],
        "door_options": list(levels.doors),
        "levels": levels,
    }


def render_judge_fragment(
    judgments: Judgments,
    levels: PageLevels | None = None,
    *,
    saved: bool = False,
    error: str | None = None,
) -> str:
    """One project's judge form, alone, as a judgment POST returns it: read
    again, with the saved note or the refusal."""
    return ENVIRONMENT.get_template("_judge.html").render(
        j=judgments, saved=saved, error=error, **judge_context(levels or PageLevels())
    )


def render_classification(
    view: ClassificationView,
    levels: PageLevels,
    *,
    edit_home: EditHome = "source",
    available: bool = True,
    edit_mode: bool = True,
    saved: bool = False,
    error: str | None = None,
    oob: bool = False,
) -> str:
    """One project's classification panel: its types, themes and door, and,
    when it may be edited, the form that judges its types and themes."""
    return ENVIRONMENT.get_template("_classification.html").render(
        c=view,
        levels=levels,
        edit_home=edit_home,
        available=available,
        edit_mode=edit_mode,
        saved=saved,
        error=error,
        oob=oob,
    )


def render_status_page(
    envelope: Mapping[str, Any],
    *,
    levels: PageLevels | None = None,
    edit_mode: bool = False,
    reread_at: str | None = None,
    chain_links: Mapping[str, Any] | None = None,
    judgments: Mapping[str, Judgments] | None = None,
    ambiguous: frozenset[str] = frozenset(),
) -> str:
    """Render one Projects page. Editing shows only when asked for. Raises
    ValueError when a row lacks one of the status fields, so a missing key is
    never rendered as if it were false. `ambiguous` holds the ids more than
    one project carries: their lines explain why they offer no edits."""
    levels = levels or PageLevels()
    works: list[dict[str, Any]] = envelope["works"]
    for row in works:
        missing = set(STATUS_FIELDS) - row.keys()
        if missing:
            raise ValueError(
                f"status row {row.get('id', '?')!r} lacks fields: {', '.join(sorted(missing))}"
            )
    generated_at: str = envelope["generated_at"]
    today = date.fromisoformat(generated_at[:10])
    families = family_groups(works, levels) if levels.families else []
    types = type_groups(works, levels) if levels.types else []
    doors = door_groups(works, levels) if levels.doors else []
    shades = shade_rows(works)
    cols = columns(levels)
    return ENVIRONMENT.get_template("status.html").render(
        edit_mode=edit_mode,
        judgments=judgments or {},
        ambiguous=ambiguous,
        drift=[item for items in envelope["drift"].values() for item in items],
        chains=envelope.get("chains", {}),
        chain_links=chain_links or {},
        classifying=bool(levels.types or levels.themes or levels.doors),
        classifications={row["id"]: ClassificationView.from_row(row) for row in works},
        reread=reread_at is not None,
        reread_at=reread_at,
        generated_at=generated_at,
        title_date=generated_at[:10],
        work_count=len(works),
        blocked_count=sum(1 for row in works if row["blocked"] is True),
        stale_count=sum(1 for row in works if row["stale"] is True),
        drift_items=drift_count(envelope["drift"]),
        shades=shades,
        attached=_attached(works),
        stripe=stripes(shades, works),
        family_target=family_target,
        unplaced_note=partial(unplaced_note, works=works, word=levels.lower("companion")),
        families=families,
        types=types,
        doors=doors,
        family_at=group_index(families),
        type_at=group_index(types),
        door_at=group_index(doors),
        columns=cols,
        grid=" ".join(col.width for col in cols),
        narrow_grid=" ".join(col.narrow for col in cols if col.key not in ("name", "next")),
        age_label=age_label,
        type_of=type_of,
        repo_age_days=partial(repo_age_days, today=today),
        row_note=row_note,
        search_text=partial(search_text, levels=levels),
        stage_of=stage_of,
        stage_rank=stage_rank,
        **judge_context(levels),
    )
