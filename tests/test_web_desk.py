"""The desk, `/desk`: every project in one table, judged in bulk.

Invented projects with state files and Kamae 6s (no git: the stage comes from
the Kamae 6, the clock from its modification time), and one registered
project with no state file yet.
"""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from dashboard_kit import between, client, on_disk, project
from keisaku.web.common import EDITABLE
from keisaku.web.desk import DESK_FIELDS, DeskRow, sort_rows

PROJECTS: list[tuple[str, dict[str, Any], str | None]] = [
    ("alpha", {"importance": 8, "availability": "shipped", "visibility": "public"}, "production"),
    ("beta", {"types": ["site"]}, "dev"),
    ("gamma", {"importance": 3, "visibility": "public", "prominent": False}, "kamae"),
    ("delta", {"usage": "me", "visibility": "public", "types": ["method"]}, None),
]


@pytest.fixture
def setup(tmp_path: Path) -> tuple[TestClient, Path]:
    lines = []
    for name, record, stage in PROJECTS:
        lines.append(f"  - path: {project(tmp_path, name, record, stage=stage)}")
    (tmp_path / "eps").mkdir()  # registered, no state file yet
    lines.append(f"  - path: {tmp_path / 'eps'}")
    manifest = tmp_path / "keisaku.yaml"
    manifest.write_text(
        "version: 1\nprojects:\n" + "\n".join(lines) + "\ntypes: {site: Site, method: Method}\n",
        encoding="utf-8",
    )
    return client(manifest), tmp_path


def row_ids(html: str) -> list[str]:
    return [part.split('"')[0] for part in html.split('<tr id="desk-')[1:]]


def test_the_desk_lists_every_project(setup: tuple[TestClient, Path]) -> None:
    c, _ = setup
    r = c.get("/desk")
    assert r.status_code == 200
    assert row_ids(r.text) == ["alpha", "beta", "gamma", "delta", "eps"]  # manifest order
    assert "Private <b>1</b> · Public <b>3</b> (not prominent <b>1</b>)" in r.text
    assert "No state file yet <b>1</b> · 5 projects" in r.text
    assert 'name="htmx-config"' in r.text and 'id="desk-q"' in r.text
    beta = between(r.text, '<tr id="desk-beta"', "</tr>")
    assert 'class="private"' in beta and 'value="private" selected' in beta
    assert ">Site<" in beta and "prominent" not in beta  # only a public row has the tick
    alpha = between(r.text, '<tr id="desk-alpha"', "</tr>")
    assert 'value="public" selected' in alpha and 'value="8"' in alpha
    assert '<option value="shipped" selected>' in alpha and ">production<" in alpha
    assert 'value="true" checked hx-post' in alpha
    gamma = between(r.text, '<tr id="desk-gamma"', "</tr>")
    assert "checked" not in between(gamma, "Prominent", "</label>")
    delta = between(r.text, '<tr id="desk-delta"', "</tr>")
    assert ">unset<" in delta and ">Method<" in delta
    head = between(r.text, "<thead>", "</thead>")
    assert ">Type</a>" in head and "Door" not in head and "Introduces" not in head


def test_the_count_line_has_its_own_route(setup: tuple[TestClient, Path]) -> None:
    c, _ = setup
    r = c.get("/desk/count")
    assert r.status_code == 200 and "Private <b>1</b> · Public <b>3</b>" in r.text
    assert 'hx-trigger="desk-changed from:body"' in r.text


def test_visibility_and_prominent(setup: tuple[TestClient, Path]) -> None:
    c, base = setup
    r = c.post("/desk/beta/edit", data={"field": "visibility", "value": "public"})
    assert r.status_code == 200 and on_disk(base / "beta")["visibility"] == "public"
    assert r.text.lstrip().startswith("<tr") and "saved ✓" in r.text
    assert r.headers["HX-Trigger"] == "desk-changed"
    assert 'aria-label="Beta prominent"' in r.text
    r = c.post("/desk/beta/edit", data={"field": "prominent"})  # an unticked box posts nothing
    assert on_disk(base / "beta")["prominent"] is False
    assert "(not prominent <b>2</b>)" in c.get("/desk/count").text
    c.post("/desk/beta/edit", data={"field": "prominent", "value": "true"})
    assert "prominent" not in on_disk(base / "beta")


def test_importance_availability_and_in_production(setup: tuple[TestClient, Path]) -> None:
    c, base = setup
    r = c.post("/desk/beta/edit", data={"field": "importance", "value": "7"})
    assert 'value="7"' in r.text and on_disk(base / "beta")["importance"] == 7
    c.post("/desk/beta/edit", data={"field": "importance", "value": ""})
    assert "importance" not in on_disk(base / "beta")
    r = c.post("/desk/beta/edit", data={"field": "availability", "value": "demo"})
    assert '<option value="demo" selected>' in r.text
    r = c.post("/desk/delta/edit", data={"field": "in_production", "value": "false"})
    assert on_disk(base / "delta")["in_production"] is False
    assert '<option value="false" selected>' in r.text
    r = c.post("/desk/delta/edit", data={"field": "in_production", "value": ""})
    assert "in_production" not in on_disk(base / "delta")
    # Withdrawn, the row shows the default the project's usage gives, as composed.
    assert '<option value="true" selected>in production' in r.text


def test_a_refused_value_returns_the_row_with_the_sentence(setup: tuple[TestClient, Path]) -> None:
    c, base = setup
    before = (base / "alpha" / ".keisaku.json").read_bytes()
    r = c.post("/desk/alpha/edit", data={"field": "importance", "value": "99"})
    assert r.status_code == 422 and "Input should be less than or equal to 10" in r.text
    assert 'value="8"' in r.text  # the row shows what is on disk
    assert "HX-Trigger" not in r.headers
    r = c.post("/desk/alpha/edit", data={"field": "importance", "value": "lots"})
    assert r.status_code == 422 and "invalid literal for int()" in r.text
    r = c.post("/desk/alpha/edit", data={"field": "availability", "value": "everywhere"})
    assert r.status_code == 422 and "Input should be" in r.text
    assert (base / "alpha" / ".keisaku.json").read_bytes() == before


def test_a_project_with_no_state_file_shows_but_refuses(setup: tuple[TestClient, Path]) -> None:
    c, base = setup
    row = between(c.get("/desk").text, '<tr id="desk-eps"', "</tr>")
    assert "no readable state file yet" in row and "hx-post" not in row
    r = c.post("/desk/eps/edit", data={"field": "importance", "value": "5"})
    assert r.status_code == 422 and "no readable state file yet" in r.text
    assert not (base / "eps" / ".keisaku.json").exists()


def test_other_fields_and_unknown_projects_are_refused(setup: tuple[TestClient, Path]) -> None:
    c, _ = setup
    assert c.post("/desk/alpha/edit", data={"field": "hero", "value": "x"}).status_code == 422
    assert c.post("/desk/ghost/edit", data={"field": "importance"}).status_code == 404


def test_the_desk_fields_are_the_detail_pages_too() -> None:
    assert set(DESK_FIELDS) <= EDITABLE


def test_doors_add_two_columns_that_write_and_sort(tmp_path: Path) -> None:
    for name, door in (("app", None), ("tool", "tools"), ("lamp", "workshop")):
        project(tmp_path, name, {"door": door} if door else {})
    manifest = tmp_path / "keisaku.yaml"
    manifest.write_text(
        "projects:\n"
        + "".join(f"  - path: {tmp_path / n}\n" for n in ("app", "tool", "lamp"))
        + "  - path: " + str(tmp_path / "site") + "\n    companion_of: app\n    role: sales\n"
        + "labels: {door: Wing}\n"
        + "doors: [{id: tools, number: 1, name: Tools}, {id: workshop, number: 10, name: Shop}]\n"
    )  # fmt: skip
    project(tmp_path, "site")
    c = client(manifest)
    html = c.get("/desk").text
    head = between(html, "<thead>", "</thead>")
    assert ">Wing</a>" in head and ">Introduces it</a>" in head
    assert html.count('<option value="workshop"') == 4
    site = between(html, '<tr id="desk-site"', "</tr>")
    assert 'disabled title="Wing from app"' in site
    r = c.post("/desk/app/edit", data={"field": "door", "value": "workshop"})
    assert r.status_code == 200 and on_disk(tmp_path / "app")["door"] == "workshop"
    assert r.headers["HX-Trigger-After-Swap"] == "desk-doors-changed"
    r = c.post("/desk/app/edit", data={"field": "door", "value": "elsewhere"})
    assert r.status_code == 422 and "door elsewhere is not in the manifest" in r.text
    r = c.post("/desk/site/edit", data={"field": "door", "value": "tools"})
    assert r.status_code == 422 and "inherits its door from app" in r.text
    r = c.post("/desk/tool/edit", data={"field": "featured", "value": "true"})
    assert on_disk(tmp_path / "tool")["featured"] is True
    assert row_ids(c.get("/desk?sort=door").text) == ["tool", "app", "lamp", "site"]
    r = c.post("/desk/app/edit", data={"field": "door", "value": ""})
    assert "door" not in on_disk(tmp_path / "app")


def test_an_undeclared_door_shows_on_the_desk(tmp_path: Path) -> None:
    project(tmp_path, "tool", {"door": "old-one"})
    manifest = tmp_path / "keisaku.yaml"
    manifest.write_text(
        f"projects:\n  - path: {tmp_path / 'tool'}\ndoors: [{{id: a, number: 1, name: A}}]\n"
    )
    c = client(manifest)
    # Composition drops an undeclared door from the record; the desk shows none chosen.
    row = between(c.get("/desk").text, '<tr id="desk-tool"', "</tr>")
    assert '<option value="" selected>none</option>' in row


# ── sorting ──────────────────────────────────────────────────────────────────


def row(
    name: str,
    *,
    type_rank: int | None = None,
    stage: str = "dev",
    visibility: str = "public",
    prominent: bool | None = None,
    importance: int | None = None,
    availability: str | None = None,
    in_production: bool | None = None,
    awaiting: bool = False,
) -> DeskRow:
    return DeskRow(
        id=name.lower(),
        name=name,
        stage=stage,
        family=None,
        visibility=visibility,
        prominent=prominent,
        importance=importance,
        availability=availability,
        in_production=in_production,
        type_rank=type_rank,
        awaiting_state=awaiting,
    )


ROWS = [
    row("Cedar", type_rank=1, stage="unset", importance=5, availability="demo"),
    row("alder", stage="production", visibility="private", in_production=True),
    row("Birch", type_rank=2, stage="kamae", importance=9, in_production=False, prominent=False),
    row("Aspen", type_rank=0, stage="production", importance=5, availability="internal"),
]


def names(rows: list[DeskRow]) -> list[str]:
    return [r.name for r in rows]


@pytest.mark.parametrize(
    ("sort", "expected"),
    [
        ("name", ["alder", "Aspen", "Birch", "Cedar"]),
        ("-name", ["Cedar", "Birch", "Aspen", "alder"]),
        ("type", ["Aspen", "Cedar", "Birch", "alder"]),  # untyped is a blank: last
        ("-type", ["Birch", "Cedar", "Aspen", "alder"]),
        ("stage", ["alder", "Aspen", "Birch", "Cedar"]),  # unset is a blank: last
        ("-stage", ["Birch", "alder", "Aspen", "Cedar"]),
        ("visibility", ["alder", "Birch", "Aspen", "Cedar"]),  # private, quiet, public
        ("-visibility", ["Aspen", "Cedar", "Birch", "alder"]),
        ("importance", ["Aspen", "Cedar", "Birch", "alder"]),  # ties by name, blank last
        ("-importance", ["Birch", "Aspen", "Cedar", "alder"]),
        ("availability", ["Aspen", "Cedar", "alder", "Birch"]),  # vocabulary order
        ("in_production", ["alder", "Birch", "Aspen", "Cedar"]),
        ("-in_production", ["Birch", "alder", "Aspen", "Cedar"]),
        ("featured", ["alder", "Aspen", "Birch", "Cedar"]),
        ("door", ["alder", "Aspen", "Birch", "Cedar"]),
    ],
)
def test_every_sort_key_both_directions_blanks_last(sort: str, expected: list[str]) -> None:
    ordered, applied = sort_rows(ROWS, sort)
    assert names(ordered) == expected and applied == sort


def test_a_row_awaiting_its_state_file_sorts_last_by_visibility() -> None:
    rows = [row("b", awaiting=True), row("a")]
    assert names(sort_rows(rows, "visibility")[0]) == ["a", "b"]


@pytest.mark.parametrize("sort", [None, "", "vibes", "-vibes"])
def test_no_or_an_unknown_sort_keeps_the_manifest_order(sort: str | None) -> None:
    assert sort_rows(ROWS, sort) == (ROWS, None)


def test_the_headings_link_the_sorts_and_mark_the_active_one(
    setup: tuple[TestClient, Path],
) -> None:
    c, _ = setup
    r = c.get("/desk?sort=importance")
    assert row_ids(r.text) == ["gamma", "alpha", "beta", "delta", "eps"]
    assert '<th class="on" data-dir="asc"><a href="?sort=-importance">Importance</a></th>' in r.text
    assert '<a href="?sort=name">Name</a>' in r.text
    r = c.get("/desk?sort=-importance")
    assert row_ids(r.text)[:2] == ["alpha", "gamma"]
    assert 'data-dir="desc"><a href="?sort=importance">' in r.text


def test_a_visibility_choice_reads_the_same_on_every_screen(
    setup: tuple[TestClient, Path],
) -> None:
    c, _ = setup
    routes = [
        ("/work/beta/judge", {"visibility": "public"}, "public"),
        ("/desk/beta/edit", {"value": "private"}, "private"),
        ("/work/beta/edit", {"value": "public"}, "public"),
    ]
    for url, data, choice in routes:
        response = c.post(url, data={"field": "visibility", **data})
        assert response.status_code == 200, response.text
        assert f'value="{choice}" selected' in response.text
        index = between(c.get("/").text, 'id="judge-beta"', "</form>")
        desk = between(c.get("/desk").text, 'id="desk-beta"', "</tr>")
        for page in (index, desk, c.get("/work/beta").text):
            assert f'value="{choice}" selected' in page


@pytest.mark.parametrize(
    ("page", "start", "end"),
    [
        ("/", 'id="w-eps"', "</details>"),
        ("/desk", 'id="desk-eps"', "</tr>"),
        ("/work/eps", 'id="work-detail"', "</body>"),
    ],
)
def test_a_project_awaiting_its_state_file_explains_why_it_has_no_edits(
    setup: tuple[TestClient, Path], page: str, start: str, end: str
) -> None:
    c, _ = setup
    response = c.get(page)
    assert response.status_code == 200
    section = between(response.text, start, end)
    assert "no readable state file yet" in section and "keisaku refresh" in section
    assert "hx-post" not in section


@pytest.mark.parametrize(
    ("url", "key"),
    [
        ("/work/alpha/judge", "visibility"),
        ("/desk/alpha/edit", "value"),
        ("/work/alpha/edit", "value"),
    ],
)
def test_an_edit_after_the_state_file_disappears_says_why(
    setup: tuple[TestClient, Path], url: str, key: str
) -> None:
    c, base = setup
    state = base / "alpha" / ".keisaku.json"
    state.unlink()
    response = c.post(url, data={"field": "visibility", key: "public"})
    assert response.status_code == 422
    assert "no readable state file yet" in response.text
    assert "saved ✓" not in response.text and not state.exists()


def test_a_folder_that_is_gone_is_listed_with_a_way_to_stop_tracking_it(
    setup: tuple[TestClient, Path],
) -> None:
    c, base = setup
    (base / "eps").rmdir()
    html = c.get("/desk").text
    assert 'id="desk-eps"' not in html
    section = between(html, "Registered, but the folder is gone", "</section>")
    assert f"{base / 'eps'} (eps)" in section
    assert 'href="/work/eps/stop-tracking"' in section
