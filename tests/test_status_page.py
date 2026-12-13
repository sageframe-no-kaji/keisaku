"""The Projects page, rendered from a status envelope built in the test: one
list of lines that open to the full state-summary text, with a search box,
expand and collapse, a group-by select, sortable column headings, and one
constant inline script. Every tag level shows only when declared."""

import json
import re
import subprocess
import sys
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import pytest
from jinja2 import UndefinedError

from keisaku.status_page import (
    ENVIRONMENT,
    PageLevels,
    age_label,
    columns,
    door_groups,
    drift_count,
    family_groups,
    folded_rows,
    group_index,
    is_folded,
    needs_me_rows,
    plural,
    render_status_page,
    repo_age_days,
    row_note,
    search_text,
    shade_rows,
    stage_of,
    stage_rank,
    type_groups,
    type_of,
)
from keisaku.status_projection import STATUS_FIELDS, needs_me_order

HOSTILE = "BLOCKED: <script>alert(1)</script> & <b>"
# A full NEXT as a state memory carries it: markup to escape, line breaks to keep.
HOSTILE_NEXT = "Ship the <script>alert(2)</script> fix.\n  - then <i>verify</i> it"
TEMPLATES = Path(__file__).parent.parent / "src" / "keisaku" / "templates"

TYPES = {"tool": "Tool", "site": "Site", "method": "Method"}
LEVELS = PageLevels(types=TYPES, families=True)


def _row(work_id: str, **values: Any) -> dict[str, Any]:
    """One status row with every key present (nulls by default)."""
    row: dict[str, Any] = dict.fromkeys(STATUS_FIELDS)
    row.update(
        id=work_id,
        name=work_id.replace("-", " ").title(),
        types=["tool"],
        themes=[],
        visibility="private",
        headline=f"{work_id} headline",
        contract_issues=[],
    )
    row.update(values)
    return row


def _envelope() -> dict[str, Any]:
    """Every stage and type, in scrambled manifest order: a row with no state
    memory, a refused block, a blocked row with a hostile holdup, an amber
    holdup, a stale row, dates with and without an age, a two-member family,
    a row with a last line but no headline, repository dates, and full NEXT
    texts with markup, line breaks and a word no other field carries."""
    works = [
        _row(
            "kam-web",
            stage="kamae",
            types=["site"],
            as_of="2026-11-10",
            age_days=6,
            last_updated="2026-10-01",
            last="2026-11-12",
            last_date="2026-11-12",
        ),
        _row(
            "dev-two",
            stage="dev",
            family="suite",
            as_of="2026-11-14",
            age_days=2,
            last_updated="2026-11-15",
            last="**2026-11-13: shipped <b>it</b>.**",
            last_headline="shipped <b>it</b>.",
            last_date="2026-11-13",
            next=HOSTILE_NEXT,
        ),
        _row("no-k6", stage=None, headline=None, contract_issues=["no-contract-source"]),
        _row("prod-web", stage="production", types=["site", "method"]),
        _row(
            "blocked-one",
            stage="dev",
            holdup=HOSTILE,
            blocked=True,
            as_of="2026-11-01",
            age_days=15,
        ),
        _row("beta-meth", stage="beta", types=["method"], holdup="waiting", blocked=False),
        _row(
            "prod-sw",
            stage="production",
            name="警策 keisaku",
            as_of="2026-11",
            age_days=None,
            last_updated="2026-11-16",
        ),
        _row("dev-empty", stage="dev", types=[]),
        _row("beta-stale", stage="beta", stale=True, blocked=False, family="suite"),
        _row(
            "tok-missing",
            stage=None,
            types=["site"],
            headline=None,
            contract_issues=["token-missing"],
        ),
        _row(
            "dev-one",
            stage="dev",
            stale=False,
            last="x",
            last_headline="the last thing.",
            next="Do the thing.\nThen zanzibar.",  # a word only the full NEXT carries
        ),
        _row(  # no headline, a last line, and parser flags
            "half",
            headline=None,
            last="did it",
            last_headline="did it",
            contract_issues=["multiple-blocks: 2"],
        ),
    ]
    return {
        "keisaku": 1,
        "generated_at": "2026-11-16T10:30:00",
        "works": works,
        "drift": {
            "missing": ["missing-state-file: x"],
            "stale": ["stale: beta-stale"],
            "contract_flags": ["contract-flags: tok-missing: token-missing"],
            "levels": [],
            "graph": [],
        },
    }


@pytest.fixture(scope="module")
def page() -> str:
    return render_status_page(_envelope(), levels=LEVELS)


# ── the pure helpers ──────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("word", "expected"),
    [
        ("Door", "Doors"),
        ("Family", "Families"),
        ("Day", "Days"),
        ("Class", "Classes"),
        ("Box", "Boxes"),
        ("Branch", "Branches"),
        ("Range", "Ranges"),
        ("y", "ys"),
    ],
)
def test_plural(word: str, expected: str) -> None:
    assert plural(word) == expected


def test_type_of_is_the_first_type() -> None:
    assert type_of(_row("x", types=["site", "tool"])) == "site"
    assert type_of(_row("x", types=[])) is None


def test_repo_age_counts_days_since_the_last_commit_to_the_given_day() -> None:
    today = date(2026, 11, 16)
    assert repo_age_days(_row("a", last_updated="2026-11-10"), today) == 6
    assert repo_age_days(_row("a", last_updated="2026-11-16"), today) == 0
    assert repo_age_days(_row("a", last_updated=None), today) is None


def test_row_note_explains_a_missing_headline() -> None:
    assert row_note(_row("a")) is None
    assert row_note(_row("a", headline=None, contract_issues=["no-contract-source"])) == (
        "no state memory"
    )
    assert row_note(_row("a", headline=None, contract_issues=["token-missing", "x"])) == (
        "state memory: token-missing, x"
    )
    assert row_note(_row("a", headline=None)) is None


def test_drift_count_sums_the_report() -> None:
    assert drift_count(_envelope()["drift"]) == 3
    assert drift_count({}) == 0


def _ids(rows: list[dict[str, Any]]) -> list[str]:
    return [row["id"] for row in rows]


def _corpus() -> list[dict[str, Any]]:
    """Blocked, stale, both, plain, partial and null dates, families
    interleaved, a row with no headline but a last line, and the three ways a
    row has no readable state memory, in scrambled manifest order."""
    return [
        _row("plain-old", stage="dev", as_of="2026-07-09", age_days=131),
        _row("fam-b", stage="kamae", family="beta-fam", as_of="2026-11-16"),
        _row("stale-new", stage="production", stale=True, as_of="2026-11-08"),
        _row("blocked-old", stage="dev", blocked=True, as_of="2026-09-07"),
        _row("no-k6", headline=None, contract_issues=["no-contract-source"]),
        _row("fam-a", stage="production", family="alpha-fam", as_of="2026-08-07"),
        _row(
            "last-only",
            headline=None,
            last="2026-11-14 shipped",
            as_of="2026-11-16",
            contract_issues=["multiple-blocks: 4"],
        ),
        _row("plain-new", stage="beta", as_of="2026-11-17", name="alpha"),
        _row("tok", stage="dev", contract_issues=["token-missing"], as_of="2026-11-01"),
        _row("blank", stage="dev", headline=None, last=None, as_of="2026-10-01"),
        _row("both", stage="dev", blocked=True, stale=True, as_of="2026-10-15"),
        _row("fam-a2", stage="dev", family="alpha-fam", as_of=None, name="Zed"),
        _row("plain-month", stage="dev", as_of="2026-11"),
        _row("stale-old", stage="dev", stale=True, as_of="2026-07-01"),
        _row("plain-tie", stage="dev", as_of="2026-07-09", name="aardvark"),
        _row("web", types=["site", "method"], as_of=None, headline="h"),
        _row("nothing", types=[], stage="kamae", as_of="2026-11-02"),
    ]


@pytest.mark.parametrize(
    ("age", "label"),
    [
        (None, "—"),
        (-1, "-1d"),
        (0, "0d"),
        (13, "13d"),
        (14, "2w"),
        (42, "6w"),
        (55, "7w"),
        (56, "1mo"),
        (121, "4mo"),
        (364, "12mo"),
        (365, "1y"),
        (800, "2y"),
    ],
)
def test_age_label_is_a_short_span_rounded_down(age: int | None, label: str) -> None:
    assert age_label(age) == label


def test_stage_of_and_rank_follow_the_stage_order() -> None:
    ranks = [stage_rank(_row("x", stage=s)) for s in ("production", "beta", "dev", "kamae")]
    assert ranks == [0, 1, 2, 3]
    assert stage_of(_row("x", stage=None)) == "unset" and stage_rank(_row("x")) == 4
    assert stage_of(_row("x", stage="someday")) == "unset"


def test_is_folded_on_each_trigger_and_not_on_a_last_only_row() -> None:
    assert is_folded(_row("a", contract_issues=["no-contract-source"]))
    assert is_folded(_row("a", contract_issues=["x", "token-missing"]))
    assert is_folded(_row("a", headline=None, last=None))
    assert not is_folded(_row("a", headline=None, last="did it", contract_issues=["y"]))
    assert not is_folded(_row("a", headline="next", last=None))


def test_the_order_of_attention_leaves_out_the_unreadable() -> None:
    assert _ids(needs_me_rows(_corpus())) == [
        "both",  # blocked and stale: the blocked band, newest first
        "blocked-old",
        "stale-new",
        "stale-old",
        "plain-new",
        "fam-b",
        "last-only",
        "nothing",
        "plain-month",  # a partial date reads as the earliest day of its month
        "fam-a",
        "plain-old",  # equal as_of: manifest order
        "plain-tie",
        "fam-a2",  # null as_of last
        "web",
    ]
    works = _corpus()
    unfolded = [row for row in works if not is_folded(row)]
    assert needs_me_order(unfolded) == needs_me_rows(works)


def test_shade_rows_are_the_order_of_attention_then_the_unreadable_by_name() -> None:
    works = _corpus()
    assert _ids(folded_rows(works)) == ["blank", "no-k6", "tok"]
    assert shade_rows(works) == needs_me_rows(works) + folded_rows(works)


def test_family_groups_families_first_then_the_rest_by_type() -> None:
    groups = family_groups(_corpus(), LEVELS)
    shape = [(g.key, g.label, g.tag, _ids(g.rows)) for g in groups]
    assert shape == [
        ("beta-fam", "beta-fam", "family", ["fam-b"]),
        ("alpha-fam", "alpha-fam", "family", ["fam-a", "fam-a2"]),
        (
            "tool",
            "Tool",
            "no family",
            [
                "both",
                "blocked-old",
                "stale-new",
                "stale-old",
                "plain-new",
                "last-only",
                "plain-month",
                "plain-old",
                "plain-tie",
                "blank",  # the unreadable close the group, by name
                "no-k6",
                "tok",
            ],
        ),
        ("site", "Site", "no family", ["web"]),  # the first type counts
        ("", "no type", "no family", ["nothing"]),
    ]
    tool = groups[2]
    assert (tool.count, tool.blocked, tool.stale) == (12, 2, 3)
    assert (groups[0].count, groups[0].blocked, groups[0].stale) == (1, 0, 0)


def test_without_types_the_projects_in_no_family_are_one_group() -> None:
    levels = PageLevels(families=True, labels={**PageLevels().labels, "family": "Range"})
    groups = family_groups(_corpus(), levels)
    assert [(g.key, g.label, g.tag) for g in groups] == [
        ("beta-fam", "beta-fam", "range"),
        ("alpha-fam", "alpha-fam", "range"),
        ("", "no range", ""),
    ]
    assert family_groups([], levels) == []


def test_family_order_is_first_appearance_not_the_default_order() -> None:
    works = [
        _row("a", family="alpha-fam", as_of="2026-01-01"),
        _row("b", family="beta-fam", as_of="2026-11-01"),
    ]
    assert [g.key for g in family_groups(works, LEVELS)] == ["alpha-fam", "beta-fam"]


def test_type_groups_in_vocabulary_order_with_counts() -> None:
    works = [*_corpus(), _row("essay", types=["method", "site"]), _row("deck", stale=True)]
    groups = type_groups(works, LEVELS)
    assert [(g.key, g.tag, g.count) for g in groups] == [
        ("tool", "type", 16),
        ("site", "type", 1),
        ("method", "type", 1),
        ("", "type", 1),
    ]
    assert _ids(groups[0].rows) == [r for r in _ids(shade_rows(works)) if r in _ids(groups[0].rows)]
    assert type_groups([], LEVELS) == []


def test_door_groups_follow_the_declared_order_then_the_rest() -> None:
    levels = PageLevels(doors=[("b", "Bee"), ("a", "Ay"), ("c", "Sea")])
    works = [_row("x", door="a"), _row("y"), _row("z", door="b"), _row("w", door="gone")]
    groups = door_groups(works, levels)
    assert [(g.key, g.label, _ids(g.rows)) for g in groups] == [
        ("b", "Bee", ["z"]),
        ("a", "Ay", ["x"]),
        ("", "no door", ["y"]),
        ("gone", "gone", ["w"]),
    ]


def test_group_index_maps_each_project_to_its_groups_position() -> None:
    at = group_index(type_groups(_corpus(), LEVELS))
    assert at["web"] == 1 and at["nothing"] == 2 and at["plain-new"] == 0
    assert sorted(at) == sorted(_ids(_corpus()))


def test_every_project_is_in_each_view_exactly_once() -> None:
    works = _corpus()
    every = sorted(_ids(works))
    assert sorted(_ids(shade_rows(works))) == every
    assert sorted(_ids([r for g in family_groups(works, LEVELS) for r in g.rows])) == every
    assert sorted(_ids([r for g in type_groups(works, LEVELS) for r in g.rows])) == every


def test_search_keys_are_lower_case_one_field_per_line_nulls_skipped() -> None:
    row = _row(
        "lantern",
        name="Lantern",
        family="lamp-fam",
        stage="production",
        types=["tool", "site"],
        headline="Fix THE Wick",
        holdup="BLOCKED: Oil",
    )
    assert search_text(row, LEVELS) == "lantern\nlantern\nlamp-fam\nproduction\ntool\nsite"
    bare = _row("bare", name="Bare", headline=None, types=[])
    assert search_text(bare, LEVELS) == "bare\nbare\nunset"


def test_columns_show_type_and_door_only_when_declared() -> None:
    assert [c.key for c in columns(PageLevels())] == [
        "name",
        "stage",
        "state",
        "repo",
        "blocked",
        "stale",
        "next",
    ]
    full = PageLevels(
        types=TYPES, doors=[("a", "A")], labels={**PageLevels().labels, "door": "Wing"}
    )
    assert [(c.key, c.heading) for c in columns(full)][1] == ("type", "Type")
    assert columns(full)[-1].heading == "Wing"


# ── the rendered page ─────────────────────────────────────────────────────────

WORKS = {w["id"]: w for w in _envelope()["works"]}
ALL_IDS = sorted(WORKS)
DEFAULT_ORDER = [
    "blocked-one",
    "beta-stale",
    "dev-two",
    "kam-web",
    "prod-sw",
    "prod-web",  # no as_of: manifest order
    "beta-meth",
    "dev-empty",
    "dev-one",
    "half",
    "no-k6",  # the unreadable close the list, by name
    "tok-missing",
]


def _list(page: str) -> str:
    return page[page.index('<div class="list" id="list"') : page.index("</main>")]


def _shades(page: str) -> dict[str, str]:
    """Each project's <details>, whole, keyed by its id."""
    found = re.findall(r'(<details class="shade[^"]*" id="w-([^"]+)".*?</details>)', page, re.S)
    return {work_id: html for html, work_id in found}


def _summary(shade: str) -> str:
    return shade[shade.index("<summary>") : shade.index("</summary>")]


def _cells(shade: str) -> list[str]:
    """The closed line's cells: one per line between the line's own tags."""
    line = _summary(shade)
    inner = line[line.index('<span class="cols line">') + len('<span class="cols line">') :]
    inner = inner[: inner.rindex("</span>")]
    return [cell for cell in inner.split("\n") if cell]


def _body(shade: str) -> str:
    return shade[shade.index('<div class="body">') : shade.rindex("</details>")]


def _script(text: str) -> str:
    """The inline script (the head's htmx tag is `<script src=…>`)."""
    start = text.index("<script>")
    return text[start : text.index("</script>", start)]


def _escaped(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def test_one_shade_per_project_with_its_anchor_and_search_key(page: str) -> None:
    shades = _shades(page)
    assert sorted(shades) == ALL_IDS
    assert page.count('<details class="shade') == len(ALL_IDS)
    assert page.count("<details") == page.count("</details>")
    assert sorted(re.findall(r'data-id="([^"]+)"', page)) == ALL_IDS
    assert len(re.findall(r"data-q=", page)) == len(ALL_IDS)
    for work_id, shade in shades.items():
        assert shade.count("<summary>") == 1, work_id
        assert " open" not in shade.split(">", 1)[0]  # every line ships closed


def test_the_list_runs_in_the_default_order_ranked_and_striped(page: str) -> None:
    order = re.findall(r'<details class="shade[^"]*" id="w-([^"]+)"', page)
    assert order == DEFAULT_ORDER
    assert re.findall(
        r'<details class="shade[^"]*" id="w-[^"]+" data-id="[^"]+" data-rank="(\d+)"', page
    ) == [str(i) for i in range(len(DEFAULT_ORDER))]
    stripes = re.findall(r'<details class="shade( alt)?"', page)
    assert [bool(s) for s in stripes] == [i % 2 == 1 for i in range(len(DEFAULT_ORDER))]


def test_the_column_headings_are_sortable_and_carry_the_grid(page: str) -> None:
    head = page[page.index('<div class="cols head" id="head">') :]
    head = head[: head.index("</div>")]
    assert re.findall(r'<button type="button"[^>]*>([^<]+)</button>', head) == [
        "Project",
        "Type",
        "Stage",
        "State",
        "Repo",
        "Blocked",
        "Stale",
        "Next",
    ]
    assert re.findall(r'data-type="(\w+)"', head) == [
        "text",
        "text",
        "number",
        "number",
        "number",
        "flag",
        "flag",
        "text",
    ]
    assert re.findall(r'<button type="button" title="([^"]+)">(\w+)</button>', head) == [
        ("days since the state memory last changed", "State"),
        ("days since the repository last moved", "Repo"),
    ]
    assert 'style="--cols:minmax(0,1.6fr) 5.5rem 6.3rem' in page and "--meta:6" in page
    assert _list(page).index('id="head"') < _list(page).index("<details")


def test_every_closed_line_has_one_cell_per_column(page: str) -> None:
    for work_id, shade in _shades(page).items():
        cells = _cells(shade)
        assert len(cells) == 8, (work_id, cells)
        assert cells[0] == (
            f'<span class="name c-name"><span class="nm">{_escaped(WORKS[work_id]["name"])}'
            "</span></span>"
        )
        first = type_of(WORKS[work_id])
        assert cells[1] == f'<span class="type c-type">{TYPES[first] if first else "—"}</span>'
        assert cells[7].startswith('<span class="next c-next"'), work_id


def test_the_clocks_are_short_spans_keyed_for_sort_with_the_date_in_the_title(page: str) -> None:
    shades = _shades(page)
    two = _cells(shades["dev-two"])
    assert two[3] == (
        '<span class="c-state" data-k="2"><span class="age" title="as of 2026-11-14 · 2 days">'
        "2d</span></span>"
    )
    assert two[4] == (
        '<span class="c-repo" data-k="1"><span class="age" title="last moved 2026-11-15 · 1 day">'
        "1d</span></span>"
    )
    assert _cells(shades["kam-web"])[4] == (
        '<span class="c-repo" data-k="46"><span class="age" title="last moved 2026-10-01 · 46 '
        'days">6w</span></span>'
    )
    assert _cells(shades["prod-sw"])[3] == (
        '<span class="c-state" data-k=""><span class="age" title="as of 2026-11">—</span></span>'
    )
    assert _cells(shades["dev-one"])[3:5] == [
        '<span class="c-state" data-k=""><span class="age">—</span></span>',
        '<span class="c-repo" data-k=""><span class="age">—</span></span>',
    ]


def test_stage_cells_carry_the_rank_and_the_chip(page: str) -> None:
    shades = _shades(page)
    assert _cells(shades["prod-sw"])[2] == (
        '<span class="c-stage" data-k="0"><span class="chip production">production</span></span>'
    )
    assert _cells(shades["no-k6"])[2] == (
        '<span class="c-stage" data-k="4"><span class="chip unset">unset</span></span>'
    )


def test_marks_appear_only_where_the_row_says_true(page: str) -> None:
    for work_id, shade in _shades(page).items():
        cells = _cells(shade)
        blocked = WORKS[work_id]["blocked"] is True
        stale = WORKS[work_id]["stale"] is True
        assert cells[5] == (
            '<span class="c-blocked" data-k="1"><span class="flag blocked">blocked</span></span>'
            if blocked
            else '<span class="c-blocked" data-k="0"></span>'
        ), work_id
        assert cells[6] == (
            '<span class="c-stale" data-k="1"><span class="flag stale">stale</span></span>'
            if stale
            else '<span class="c-stale" data-k="0"></span>'
        ), work_id


def test_the_next_cell_is_the_headline_or_the_note(page: str) -> None:
    shades = _shades(page)
    assert (
        _cells(shades["dev-two"])[7]
        == '<span class="next c-next"><span class="s">dev-two headline</span></span>'
    )
    assert _cells(shades["half"])[7] == (
        '<span class="next c-next" data-k=""><span class="note">'
        "state memory: multiple-blocks: 2</span></span>"
    )
    assert _cells(shades["no-k6"])[7] == (
        '<span class="next c-next" data-k=""><span class="note">no state memory</span></span>'
    )


def test_the_body_carries_the_full_next_escaped_with_its_line_breaks(page: str) -> None:
    body = _body(_shades(page)["dev-two"])
    assert (
        '<h3>Next</h3>\n<div class="txt s">Ship the &lt;script&gt;alert(2)&lt;/script&gt; fix.\n'
        "  - then &lt;i&gt;verify&lt;/i&gt; it</div>"
    ) in body
    assert "<i>" not in page and "alert(2)</script>" not in page


def test_the_body_reads_last_then_holdup_then_next(page: str) -> None:
    body = _body(_shades(page)["dev-two"])
    assert body.index("<h3>Last</h3>") < body.index("<h3>Next</h3>")
    assert (
        '<p class="lh"><span class="d">2026-11-13</span>'
        '<span class="s">shipped &lt;b&gt;it&lt;/b&gt;.</span></p>'
    ) in body
    blocked = _body(_shades(page)["blocked-one"])
    assert blocked.index("<h3>Holdup</h3>") < blocked.index("<h3>Next</h3>")
    assert '<div class="txt s holdup blocked">BLOCKED: &lt;script&gt;alert(1)' in blocked
    assert '<div class="txt s holdup">waiting</div>' in _body(_shades(page)["beta-meth"])
    assert "<h3>Holdup</h3>" not in _body(_shades(page)["dev-one"])
    assert '<p class="lh"><span class="d">2026-11-12</span></p>' in _body(_shades(page)["kam-web"])
    assert "<h3>Last</h3>" not in _body(_shades(page)["prod-web"])


def test_the_body_without_a_next_says_why(page: str) -> None:
    shades = _shades(page)
    assert '<h3>Next</h3>\n<p class="txt note">no next</p>' in _body(shades["prod-web"])
    assert '<p class="txt note">state memory: multiple-blocks: 2</p>' in _body(shades["half"])
    assert '<p class="txt note">no state memory</p>' in _body(shades["no-k6"])


def test_the_body_closes_with_the_dates_and_a_muted_identity_line(page: str) -> None:
    shades = _shades(page)
    two = _body(shades["dev-two"])
    assert '<p class="meta">as of 2026-11-14 · repository last moved 2026-11-15</p>' in two
    assert '<p class="meta id">suite · dev-two</p>' in two
    assert '<p class="meta id">no family · tok-missing · token-missing</p>' in _body(
        shades["tok-missing"]
    )


def test_every_piece_of_hot_text_is_in_the_search_index(page: str) -> None:
    assert 'querySelectorAll(".s")' in _script(page)
    for work_id, shade in _shades(page).items():
        texts = re.findall(r'class="(?:[\w ]+ )?s(?: [\w ]+)?">([^<]*)<', shade)
        for field_name in ("headline", "next", "last", "holdup", "last_headline"):
            value = WORKS[work_id][field_name]
            if value:
                assert _escaped(value) in texts, (work_id, field_name)
    assert [w for w, shade in _shades(page).items() if "zanzibar" in shade] == ["dev-one"]


def test_controls_ship_hidden_with_the_declared_groupings(page: str) -> None:
    controls = page[page.index('<div class="controls"') : page.index("<main>")]
    assert controls.startswith('<div class="controls" id="controls" hidden>')
    assert '<span class="count" id="count" aria-live="polite">12 projects</span>' in controls
    assert '<button type="button" id="expand">Expand all</button>' in controls
    assert re.findall(r'<option value="(\w+)"( selected)?>(\w+)</option>', controls) == [
        ("none", " selected", "none"),
        ("family", "", "family"),
        ("type", "", "type"),
    ]
    assert 'placeholder="Filter: name, stage, type, family, next, last, holdup"' in controls


def test_group_headers_ship_hidden_with_their_counts(page: str) -> None:
    heads = re.findall(
        r'<div class="ghead" data-by="(\w+)" data-gi="(\d+)" hidden>'
        r'<span class="g">([\w -]+)</span>'
        r'<span class="tag">([\w ]*)</span><span class="tally"><span class="c">(\d+)</span>',
        page,
    )
    assert heads == [
        ("family", "0", "suite", "family", "2"),
        ("family", "1", "Tool", "no family", "5"),
        ("family", "2", "Site", "no family", "3"),
        ("family", "3", "Method", "no family", "1"),
        ("family", "4", "no type", "no family", "1"),
        ("type", "0", "Tool", "type", "7"),
        ("type", "1", "Site", "type", "3"),
        ("type", "2", "Method", "type", "1"),
        ("type", "3", "no type", "type", "1"),
    ]
    tools = page[page.index('data-by="type" data-gi="0"') :]
    tools = tools[: tools.index("</div>")]
    assert '<span class="nb on">1 blocked</span> · <span class="ns on">1 stale</span>' in tools


def test_each_shade_names_its_groups(page: str) -> None:
    works = _envelope()["works"]
    family_at = group_index(family_groups(works, LEVELS))
    type_at = group_index(type_groups(works, LEVELS))
    for work_id, shade in _shades(page).items():
        assert f'data-gf="{family_at[work_id]}" data-gt="{type_at[work_id]}"' in shade, work_id
        assert "data-gd=" not in shade


def test_hostile_hot_text_renders_escaped(page: str) -> None:
    assert "&lt;script&gt;alert(1)&lt;/script&gt; &amp; &lt;b&gt;" in page
    assert page.count("<script") == 5  # htmx, two inert data records, two trusted scripts
    assert "<b>" not in page
    assert re.search(r"\son\w+\s*=", page) is None  # no inline event handler


def test_the_one_script_is_last_in_the_body_and_constant() -> None:
    page = render_status_page(_envelope(), levels=LEVELS)
    assert page.count("<script>") == 1 and page.count("</script>") == 5
    assert page.rstrip().endswith("</script>\n</body>\n</html>")
    source = (TEMPLATES / "status.html").read_text(encoding="utf-8")
    trusted = _script(source)
    for name in ("theme.js", "project_mode.js", "chain.js"):
        text = (TEMPLATES / name).read_text(encoding="utf-8").rstrip("\n")
        trusted = trusted.replace(f'{{% include "{name}" %}}\n', text)
    assert not any(delim in trusted for delim in ("{{", "{%", "{#"))
    assert _script(page) == trusted  # trusted source code only, whatever the projects say


def test_the_script_inserts_no_code_and_makes_no_request(page: str) -> None:
    forbidden = re.compile(
        r"\b(?:innerHTML|outerHTML|insertAdjacentHTML|createContextualFragment|DOMParser|"
        r"eval|Function|setTimeout|setInterval|fetch|XMLHttpRequest|WebSocket|EventSource|"
        r"sendBeacon|Worker|SharedWorker|Image|Audio|importScripts|createElementNS)\b"
        r"|\bdocument\s*\.\s*write(?:ln)?\b|\bimport\s*\(|\.\s*(?:src|srcset|srcdoc)\s*="
    )
    assert forbidden.search(_script(page)) is None


def test_the_chain_pane_builds_its_elements_from_fixed_tags(page: str) -> None:
    script = _script(page)
    assert re.findall(r"\.createElement\s*\(([^)]*)\)", script) == ["tag"]
    node_args = re.findall(r"\bnode\(\s*([^,)]+)", script)
    assert node_args.count("tag") == 2  # the declaration, and filePath's forwarding call
    allowed = {"a", "dd", "details", "dl", "dt", "h3", "h4", "li", "p", "section", "span"}
    allowed |= {"summary", "ul"}
    assert all(arg in {repr(tag) for tag in allowed} for arg in node_args if arg != "tag")
    path_tags = re.findall(r"\bfilePath\([^,()]+,\s*([^,)]+)", script)
    assert set(path_tags) == {"tag='code'", "'code'", "'dd'"}


def test_the_script_remembers_the_page_preferences_and_the_theme(page: str) -> None:
    script = _script(page)
    keys = re.findall(r'"(keisaku\.status\.\w+)"', script)
    assert keys == ["keisaku.status.open", "keisaku.status.group", "keisaku.status.sort"]
    assert '"keisaku.theme"' in script
    assert script.count("localStorage.getItem") == 3
    assert script.count("localStorage.setItem") == 3


def test_the_chain_inventory_is_inert_and_links_work_in_both_modes() -> None:
    envelope = _envelope()
    envelope["chains"] = {"dev-two": {"docs": {"K4": "</script><b>outline</b>"}, "hos": []}}
    links = {"dev-two": {"docs": {"README.md": "/chain-doc/example"}, "fields": {}}}
    for editing in (False, True):
        page = render_status_page(envelope, edit_mode=editing, chain_links=links)
        data = re.search(r'<script type="application/json" id="chain-data">(.*?)</script>', page)
        assert data and json.loads(data[1]) == envelope["chains"]
        assert "</script><b>outline</b>" not in page
        assert page.count('class="chain-button"') == len(envelope["works"])
        assert 'aria-controls="chain-pane"' in page and 'role="separator"' in page
        assert "/chain-doc/example" in page and 'id="chain-edit"' in page
        assert 'href="/" aria-current="page">Projects</a>' in page


def test_the_page_loads_its_script_library_from_the_dashboard_itself(page: str) -> None:
    assert '<script src="/static/htmx.min.js"></script>' in page
    assert re.search(r"(?:src|href)=\"(?:https?:)?//", page) is None
    assert 'name="htmx-config"' in page


def test_name_renders_as_written(page: str) -> None:
    assert '<span class="name c-name"><span class="nm">警策 keisaku</span></span>' in page


def test_title_header_and_footer(page: str) -> None:
    assert "<title>keisaku — Projects · 2026-11-16</title>" in page
    assert "<h1>Projects</h1>" in page
    assert (
        '<p class="sum">12 projects · <span class="b">1 blocked</span> · '
        '<span class="s">1 stale</span></p>'
    ) in page
    assert "<footer>read 2026-11-16T10:30:00 · 12 projects · 3 drift items</footer>" in page


def test_the_footer_counts_one_in_the_singular() -> None:
    envelope = _envelope()
    envelope["works"] = envelope["works"][:1]
    envelope["drift"] = {"missing": ["missing-state-file: x"], "stale": [], "contract_flags": []}
    html = render_status_page(envelope, levels=LEVELS)
    assert "<footer>read 2026-11-16T10:30:00 · 1 project · 1 drift item</footer>" in html


class _Structure(HTMLParser):
    """HTML5 well-formedness, as far as this page needs: the doctype first,
    one html, head and body, every non-void element closed in order."""

    VOID = frozenset({"meta", "link", "br", "hr", "img", "input", "source", "wbr"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.events: list[str] = []
        self.stack: list[str] = []
        self.counts: dict[str, int] = {}
        self.metas: list[dict[str, str | None]] = []
        self.errors: list[str] = []

    def handle_decl(self, decl: str) -> None:
        self.events.append(f"decl:{decl.lower()}")

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.events.append(tag)
        self.counts[tag] = self.counts.get(tag, 0) + 1
        if tag == "meta":
            self.metas.append(dict(attrs))
        if tag not in self.VOID:
            self.stack.append(tag)

    def handle_endtag(self, tag: str) -> None:
        if not self.stack or self.stack[-1] != tag:
            self.errors.append(f"unexpected </{tag}> with open {self.stack}")
            return
        self.stack.pop()


@pytest.mark.parametrize("editing", [False, True])
def test_page_is_well_formed_html5(page: str, editing: bool) -> None:
    html = render_status_page(_envelope(), levels=LEVELS, edit_mode=editing) if editing else page
    parser = _Structure()
    parser.feed(html)
    parser.close()
    assert html.startswith("<!doctype html>")
    assert parser.events[0] == "decl:doctype html"
    assert parser.errors == [] and parser.stack == []
    assert parser.counts["html"] == parser.counts["head"] == parser.counts["body"] == 1
    assert {"charset": "utf-8"} in parser.metas
    assert {"name": "viewport", "content": "width=device-width, initial-scale=1"} in parser.metas


def test_the_structure_checker_catches_a_misnested_close() -> None:
    parser = _Structure()
    parser.feed("<div><p></div>")
    assert parser.errors and parser.stack == ["div", "p"]


def test_page_carries_the_shared_tokens(page: str) -> None:
    style = page[page.index("<style>") : page.index("</style>")]
    assert ":root {" in style and "--ground:#f6f7f4" in style
    assert "@media (prefers-color-scheme: dark)" in style and "--ground:#0b0d0c" in style


def test_tokens_css_carries_no_jinja_delimiter() -> None:
    text = (TEMPLATES / "tokens.css").read_text(encoding="utf-8")
    assert not any(delim in text for delim in ("{{", "{%", "{#"))


def test_a_row_missing_a_field_raises_naming_it() -> None:
    envelope = _envelope()
    del envelope["works"][4]["blocked"]
    with pytest.raises(ValueError, match=r"'blocked-one' lacks fields: blocked"):
        render_status_page(envelope)


def test_an_undefined_template_variable_raises() -> None:
    with pytest.raises(UndefinedError):
        ENVIRONMENT.from_string("{{ nowhere }}").render()


def test_autoescape_is_on_for_the_whole_environment() -> None:
    assert ENVIRONMENT.from_string("{{ x }}").render(x="<i>") == "&lt;i&gt;"


# ── a manifest with nothing but projects ─────────────────────────────────────


def test_with_no_levels_declared_no_level_shows() -> None:
    envelope = _envelope()
    for row in envelope["works"]:
        row.update(types=[], family=None, door=None)
    html = render_status_page(envelope)
    head = html[html.index('id="head"') : html.index("</div>", html.index('id="head"'))]
    assert ">Type<" not in head and ">Door<" not in head
    assert '<select id="group">' not in html and "Group by" not in html
    assert 'class="ghead"' not in html
    assert "no family" not in html and "data-gf=" not in html and "data-gt=" not in html
    assert 'class="classification"' not in html
    assert "--meta:5" in html
    assert 'placeholder="Filter: name, stage, next, last, holdup"' in html
    assert '<p class="meta id">dev-two</p>' in html
    assert all(len(_cells(shade)) == 7 for shade in _shades(html).values())


def test_doors_add_a_column_a_grouping_and_the_labels_rename_them() -> None:
    envelope = _envelope()
    envelope["works"][0]["door"] = "east"
    levels = PageLevels(
        labels={**PageLevels().labels, "door": "Section", "family": "Range"},
        doors=[("east", "East wing")],
        families=True,
    )
    html = render_status_page(envelope, levels=levels)
    head = html[html.index('id="head"') : html.index("</div>", html.index('id="head"'))]
    assert ">Section</button>" in head
    assert '<option value="door">section</option>' in html
    assert '<option value="family">range</option>' in html
    assert '<span class="door c-door" data-k="0">East wing</span>' in html
    assert '<span class="g">no section</span><span class="tag">section</span>' in html
    assert '<span class="g">no range</span>' in html
    assert ">Families<" not in html and ">Ranges</a>" in html


def test_the_page_imports_without_the_server_extra() -> None:
    code = (
        "import sys\n"
        "for m in ('fastapi', 'starlette', 'uvicorn', 'multipart'): sys.modules[m] = None\n"
        "import keisaku.status_page as p\n"
        "env = {'generated_at': '2026-11-16T00:00:00', 'works': [], 'drift': {}}\n"
        "assert '0 projects' in p.render_status_page(env)\n"
        "assert 'keisaku.web' not in sys.modules\n"
    )
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
