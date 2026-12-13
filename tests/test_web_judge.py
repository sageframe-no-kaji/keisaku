"""The Projects page in View and Edit: companions placed under their parents,
the judge form on every open line, link roles, and reading again, through
the running application and over envelopes built in the test."""

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from dashboard_kit import client, on_disk, project
from keisaku.manifest import load_manifest
from keisaku.models import Link, WorkRecord
from keisaku.status_page import (
    Judgments,
    LinkJudgment,
    PageLevels,
    family_groups,
    judgments_for,
    nested,
    render_judge_fragment,
    render_status_page,
    shade_rows,
    stripes,
    type_groups,
)
from keisaku.status_projection import STATUS_FIELDS, cold_members
from test_overlay import write_k6

LEVELS = PageLevels(types={"tool": "Tool", "site": "Site", "venture": "Venture"}, families=True)

# ── companions on the page ───────────────────────────────────────────────────


def _row(work_id: str, **values: Any) -> dict[str, Any]:
    row: dict[str, Any] = dict.fromkeys(STATUS_FIELDS)
    row.update(id=work_id, name=work_id.title(), types=["tool"], themes=[])
    row.update(headline=f"{work_id} next", contract_issues=[], as_of="2026-11-01")
    row.update(values)
    return row


def _envelope() -> dict[str, Any]:
    """app (family fam) has two companions, one blocked and stale, which must
    not lift it; biz is a venture; about explains the family; lost points at
    nobody; loop points at a companion."""
    works = [
        _row("app", family="fam", family_name="The Fam", as_of="2026-10-01"),
        _row("biz", types=["venture"], as_of="2026-11-10"),
        _row("site", types=["site"], companion_of="app", role="sales",
             blocked=True, stale=True, as_of="2026-11-15"),
        _row("about", types=["site"], companion_of="family:fam", role="informational"),
        _row("mate", family="fam", family_name="The Fam", as_of="2026-09-01"),
        _row("demo", types=["site"], companion_of="app", role="demo"),
        _row("lost", types=["site"], companion_of="ghost", role="sales"),
        _row("loop", types=["site"], companion_of="site", role="sales"),
        _row("tool", as_of="2026-11-12"),
    ]  # fmt: skip
    return {
        "keisaku": 1,
        "generated_at": "2026-11-19T09:00:00",
        "works": works,
        "drift": {"missing": [], "stale": [], "contract_flags": [], "levels": [],
                  "graph": ["companion-parent-unknown: lost -> ghost"]},
    }  # fmt: skip


WORKS = _envelope()["works"]


def _ids(rows: list[dict[str, Any]]) -> list[str]:
    return [row["id"] for row in rows]


def test_companions_follow_their_parent_and_never_lift_it() -> None:
    assert nested(WORKS) == {"app": [WORKS[2], WORKS[5]]}
    assert _ids(shade_rows(WORKS)) == [
        "tool",
        "biz",
        "about",  # a family's companion: a line of its own, ranked
        "lost",
        "loop",
        "app",
        "site",
        "demo",
        "mate",
    ]


def test_by_family_the_familys_companion_heads_and_companions_follow_their_parent() -> None:
    groups = family_groups(WORKS, LEVELS)
    fam = groups[0]
    assert (fam.key, fam.label, fam.tag) == ("fam", "The Fam", "family")
    assert _ids(fam.rows) == ["about", "app", "site", "demo", "mate"]
    rest = {g.key: _ids(g.rows) for g in groups[1:]}
    assert rest == {"tool": ["tool"], "site": ["lost", "loop"], "venture": ["biz"]}
    assert sum(g.count for g in groups) == len(WORKS)


def test_by_type_a_companion_follows_its_parent_in_the_parents_group() -> None:
    groups = {g.key: _ids(g.rows) for g in type_groups(WORKS, LEVELS)}
    assert groups == {
        "tool": ["tool", "app", "site", "demo", "mate"],
        "site": ["about", "lost", "loop"],
        "venture": ["biz"],
    }


def test_a_companion_carries_its_parents_stripe() -> None:
    order = shade_rows(WORKS)
    marks = stripes(order, WORKS)
    assert [marks[r["id"]] for r in order] == [
        False,
        True,
        False,
        True,
        False,
        True,
        True,
        True,
        False,
    ]


@pytest.fixture(scope="module")
def project_page() -> str:
    return render_status_page(_envelope(), levels=LEVELS)


def _shade(page: str, work_id: str) -> str:
    match = re.search(rf'<details class="[^"]*" id="w-{work_id}"[^>]*>.*?</details>', page, re.S)
    assert match is not None
    return match.group(0)


def test_the_page_renders_companion_lines_after_their_parent(project_page: str) -> None:
    order = re.findall(r'<details class="[^"]*" id="w-([^"]+)"', project_page)
    assert order == _ids(shade_rows(WORKS))
    site = _shade(project_page, "site")
    assert site.startswith('<details class="shade companion alt" id="w-site"')
    assert 'data-parent="app"' in site and "data-fam" not in site
    assert (
        '<span class="via">↳</span><span class="nm">Site</span><span class="rolechip">sales</span>'
        in site
    )
    assert "companion of app (sales)" in site
    about = _shade(project_page, "about")
    assert 'class="shade companion"' in about and 'data-fam="fam"' in about
    assert "data-parent" not in about
    assert '<span class="fam">↳ fam</span>' in about
    assert '<span class="note">companion of ghost, which is not on this page</span>' in _shade(
        project_page, "lost"
    )
    assert "companion of site, which is itself a companion" in _shade(project_page, "loop")
    assert project_page.count('<details class="shade companion') == 5
    assert project_page.count("data-parent=") == 2
    assert '<span class="g">The Fam</span>' in project_page
    assert '<p class="sum">9 projects' in project_page


def test_the_companion_word_comes_from_the_labels() -> None:
    levels = PageLevels(labels={**PageLevels().labels, "companion": "Satellite"})
    page = render_status_page(_envelope(), levels=levels)
    assert "satellite of app (sales)" in _shade(page, "site")
    assert "satellite of ghost, which is not on this page" in _shade(page, "lost")


def test_the_script_moves_parents_and_carries_their_companions(project_page: str) -> None:
    script = project_page[project_page.index("<script>") :]
    assert "details.shade" in script and "el.dataset.parent === undefined" in script
    assert "function place(el)" in script and "el.dataset.fam" in script


# ── the judge form ───────────────────────────────────────────────────────────


def _judgments(work_id: str, **extra: Any) -> Judgments:
    base: dict[str, Any] = dict(
        id=work_id, name=work_id.title(), companion_of=None, visibility="public",
        prominent=None, importance=None, door=None, availability=None, in_production=None,
        in_production_shown=True,
    )  # fmt: skip
    base.update(extra)
    return Judgments(**base)


def test_edit_mode_adds_a_form_per_project_the_nav_and_the_drift_report() -> None:
    judgments = {row["id"]: _judgments(row["id"]) for row in WORKS}
    judgments["site"] = _judgments("site", companion_of="app")
    levels = PageLevels(doors=[("workshop", "Workshop")])
    page = render_status_page(_envelope(), levels=levels, edit_mode=True, judgments=judgments)
    assert page.count('<form class="judge"') == len(WORKS)
    assert 'href="/families"' in page and 'href="/desk"' in page
    assert '<a href="/work/app">App: details</a>' in page
    assert "<summary>Drift report (1)</summary>" in page and "lost -&gt; ghost" in page
    form = _shade(page, "site")
    assert form.index('<form class="judge"') < form.index("<h3>Next</h3>")
    assert 'disabled title="A companion is shown through app"' in form
    assert '<option value="workshop">Workshop</option>' in page
    summary = _shade(page, "app").split("</summary>")[0]
    assert "<form" not in summary and "/work/" not in summary


def test_the_judge_fragment_marks_own_and_companion_links() -> None:
    j = _judgments(
        "app",
        door="gone",
        in_production=False,
        links=[
            LinkJudgment(slot="role-0", label="Repo", url="https://g.x", role=None, index=0),
            LinkJudgment(
                slot="role-1", label="Site", url="https://s.x", role="sales", via="site",
                via_name="Site",
            ),
        ],
    )  # fmt: skip
    html = render_judge_fragment(j, PageLevels(doors=[("a", "A")]), saved=True)
    assert html.count("<select") == 6  # visibility, door, availability, in production, two roles
    assert "from Site, a companion (written to the manifest)" in html
    assert '<option value="gone" selected>gone (not declared)</option>' in html
    assert json.loads(j.links[0].vals) == {"slot": "role-0", "index": 0}
    assert json.loads(j.links[1].vals) == {"slot": "role-1", "via": "site"}
    assert 'role="status">saved ✓' in html
    assert '<option value="false" selected>not in production</option>' in html
    assert 'aria-label="App prominent"' in html and "checked" in html
    refused = render_judge_fragment(_judgments("app", visibility="private"), error="no")
    assert 'role="alert">no</span>' in refused and "saved" not in refused
    assert "automatic (in production)" in refused
    assert "prominent" not in refused  # only a public project is offered the tick
    assert 'name="door"' not in refused  # no doors declared: no door control


def test_judgments_for_reads_authored_values_and_marks_companion_links() -> None:
    persisted = WorkRecord.model_validate(
        {"id": "app", "name": "App", "visibility": "public", "prominent": False, "door": "g",
         "availability": "internal",
         "links": [{"label": "Repo", "url": "https://g.x"},
                   {"label": "Product", "url": "https://p.x"}]}
    )  # fmt: skip
    composed = persisted.model_copy(deep=True)
    composed.in_production = True
    composed.links = [
        Link(label="Repo", url="https://g.x"),
        Link(label="Site", url="https://P.x/", role="sales"),
    ]
    j = judgments_for(persisted, composed, {"p.x": "site"}, {"site": "Site"})
    assert (j.visibility, j.prominent, j.door, j.availability) == ("public", False, "g", "internal")
    assert (j.in_production, j.in_production_shown) == (None, True)
    assert [(link.index, link.via, link.via_name) for link in j.links] == [
        (0, None, None),
        (None, "site", "Site"),
    ]


# ── through the application ──────────────────────────────────────────────────

MANIFEST = """\
# A commented manifest of invented projects.
version: 1
projects:
  - path: {base}/app   # the app
  - path: {base}/site   # it sells the app
    companion_of: app
    role: sales
  - path: {base}/tool
# doors follow
doors:
  - id: tools
    number: 1
    name: Tools
  - id: workshop
    number: 10
    name: The workshop   # the newest
"""


@pytest.fixture
def body(tmp_path: Path) -> tuple[TestClient, Path]:
    project(
        tmp_path,
        "app",
        {"usage": "me",
         "links": [{"label": "Repo", "url": "https://github.com/example/app"},
                   {"label": "Product", "url": "https://app.example", "role": "live"}]},
    )  # fmt: skip
    project(tmp_path, "site", {"links": [{"label": "Home", "url": "https://app.example/"}]})
    project(tmp_path, "tool", {"door": "tools"})
    manifest = tmp_path / "keisaku.yaml"
    manifest.write_text(MANIFEST.format(base=tmp_path), encoding="utf-8")
    return client(manifest), tmp_path


def _form(html: str, work_id: str) -> str:
    match = re.search(rf'<form class="judge" id="judge-{work_id}".*?</form>', html, re.S)
    assert match is not None
    return match.group(0)


@pytest.mark.parametrize("editing", [False, True])
def test_projects_starts_in_view_and_reads_again_in_the_chosen_mode(
    body: tuple[TestClient, Path], editing: bool
) -> None:
    c, _ = body
    query = {"mode": "edit"} if editing else {}
    for params in (query, {**query, "reread": "1"}):
        page = c.get("/", params=params).text
        mode = "edit" if editing else "view"
        assert f'data-mode="{mode}"' in page
        assert f'value="{mode}" aria-pressed="true"' in page
        assert (
            '<fieldset class="editor-fields" data-edit-only hidden disabled>' in page
        ) != editing
        assert (
            'id="reread-mode" type="hidden" name="mode" value="edit" disabled' in page
        ) != editing
        # The navigation is the same in both modes and on every page.
        assert '<a href="/desk">Bulk edit</a>' in page


def test_the_index_has_one_form_per_project(body: tuple[TestClient, Path]) -> None:
    c, _ = body
    html = c.get("/").text
    assert html.count('<form class="judge"') == 3
    app = _form(html, "app")
    assert "from Site, a companion (written to the manifest)" in app
    assert '<option value="sales" selected>sales</option>' in app
    assert '<option value="tools">Tools</option>' in app
    assert 'disabled title="A companion is shown through app"' in _form(html, "site")


def test_reading_again_shows_changed_state_and_writes_nothing(
    body: tuple[TestClient, Path],
) -> None:
    c, base = body
    initial = c.get("/").text
    assert 'name="reread" value="1"' in initial and "Read again at" not in initial
    write_k6(base / "app", next_text="New session closeout for the app.")
    write_k6(base / "tool", next_text="The tool now has a different next step.")

    def files() -> dict[Path, tuple[bytes, int]]:
        return {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in base.rglob("*") if p.is_file()}

    before = files()
    started = datetime.now().astimezone().replace(microsecond=0)
    response = c.get("/", params={"reread": 1})
    finished = datetime.now().astimezone()
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    for work, sentence in [
        ("app", "New session closeout for the app."),
        ("tool", "The tool now has a different next step."),
    ]:
        assert sentence not in initial and sentence in _shade(response.text, work)
    stamp = re.search(r'Read again at\s*<time[^>]*datetime="([^"]+)"', response.text)
    assert stamp is not None
    assert started <= datetime.fromisoformat(stamp[1]) <= finished
    assert files() == before


@pytest.mark.parametrize("route", ["/", "/desk", "/work/tool", "/families"])
def test_every_screen_shares_the_header(body: tuple[TestClient, Path], route: str) -> None:
    c, _ = body
    page = c.get(route)
    assert page.status_code == 200
    header = re.search(r"<header\b[^>]*>(.*?)</header>", page.text, re.S)
    assert header is not None
    for target in ["/", "/desk", "/families"]:
        assert f'href="{target}"' in header[1]
    assert "Writings" not in header[1]
    assert 'id="theme-toggle"' in header[1]
    assert ("Read again" in header[1]) == (route == "/")


@pytest.mark.parametrize(
    ("field", "raw", "key", "stored"),
    [
        ("importance", "7", "importance", 7),
        ("door", "workshop", "door", "workshop"),
        ("featured", "true", "featured", True),
        ("featured", "", "featured", False),
        ("availability", "internal", "availability", "internal"),
        ("in_production", "false", "in_production", False),
        ("visibility", "public", "visibility", "public"),
        ("prominent", "", "prominent", False),
    ],
)
def test_each_judge_control_writes_and_says_so(
    body: tuple[TestClient, Path], field: str, raw: str, key: str, stored: Any
) -> None:
    c, base = body
    r = c.post("/work/tool/judge", data={"field": field, field: raw})
    assert r.status_code == 200
    assert 'role="status">saved ✓' in r.text and r.text.startswith('<form class="judge"')
    assert on_disk(base / "tool")[key] == stored
    assert ("HX-Refresh" in r.headers) == (field in ("door", "featured"))


def test_ticking_prominent_withdraws_the_judgment(body: tuple[TestClient, Path]) -> None:
    c, base = body
    c.post("/work/tool/judge", data={"field": "visibility", "visibility": "public"})
    c.post("/work/tool/judge", data={"field": "prominent"})
    assert on_disk(base / "tool")["prominent"] is False
    r = c.post("/work/tool/judge", data={"field": "prominent", "prominent": "true"})
    assert "prominent" not in on_disk(base / "tool") and 'aria-label="Tool prominent"' in r.text


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ({"field": "door", "door": "elsewhere"}, "door elsewhere is not in the manifest"),
        ({"field": "importance", "importance": "x"}, "invalid literal"),
        ({"field": "hero", "hero": "x"}, "not a judgment here"),
        ({"field": "visibility", "visibility": "everyone"}, "Input should be"),
    ],
)
def test_judge_refusals(body: tuple[TestClient, Path], data: dict[str, str], message: str) -> None:
    c, base = body
    before = (base / "tool" / ".keisaku.json").read_bytes()
    r = c.post("/work/tool/judge", data=data)
    assert r.status_code == 422 and message in r.text
    assert (base / "tool" / ".keisaku.json").read_bytes() == before


def test_a_companions_visibility_is_refused(body: tuple[TestClient, Path]) -> None:
    c, _ = body
    r = c.post("/work/site/judge", data={"field": "visibility", "visibility": "public"})
    assert r.status_code == 422 and "companions never" in r.text


def test_a_companion_inherits_its_parents_door(body: tuple[TestClient, Path]) -> None:
    c, base = body
    state = (base / "site" / ".keisaku.json").read_bytes()
    assert c.post("/work/app/judge", data={"field": "door", "door": "tools"}).status_code == 200
    r = c.post("/work/site/judge", data={"field": "door", "door": "workshop"})
    assert r.status_code == 422 and "inherits its door from app" in r.text
    assert 'disabled title="Door from app"' in r.text and 'value="tools" selected' in r.text
    assert (base / "site" / ".keisaku.json").read_bytes() == state


def test_unknown_projects_are_404(body: tuple[TestClient, Path]) -> None:
    c, _ = body
    assert c.post("/work/ghost/judge", data={"field": "importance"}).status_code == 404
    r = c.post("/work/ghost/links/role", data={"slot": "r", "r": "live", "index": "0"})
    assert r.status_code == 404


def test_a_role_on_an_own_link_writes_the_projects_links(body: tuple[TestClient, Path]) -> None:
    c, base = body
    r = c.post("/work/app/links/role", data={"slot": "role-0", "role-0": "live", "index": "0"})
    assert r.status_code == 200 and "saved ✓" in r.text
    links = on_disk(base / "app")["links"]
    assert links[0] == {"label": "Repo", "url": "https://github.com/example/app", "role": "live"}
    c.post("/work/app/links/role", data={"slot": "role-0", "role-0": "", "index": "0"})
    assert "role" not in on_disk(base / "app")["links"][0]  # blank withdraws the role


def test_a_role_on_a_companions_link_writes_the_manifest(body: tuple[TestClient, Path]) -> None:
    c, base = body
    manifest = base / "keisaku.yaml"
    before = manifest.read_text(encoding="utf-8")
    state = (base / "app" / ".keisaku.json").read_bytes()
    r = c.post("/work/app/links/role", data={"slot": "role-1", "role-1": "demo", "via": "site"})
    assert r.status_code == 200 and '<option value="demo" selected>demo</option>' in r.text
    after = manifest.read_text(encoding="utf-8")
    assert after == before.replace("    role: sales\n", "    role: demo\n")  # comments kept
    assert (base / "app" / ".keisaku.json").read_bytes() == state  # never the parent's file
    assert load_manifest(manifest).projects[1].role == "demo"


def test_a_companion_url_from_the_manifest_lands_on_the_parent(
    body: tuple[TestClient, Path],
) -> None:
    c, base = body
    path = base / "keisaku.yaml"
    project(base, "site")
    state = base / "site" / ".keisaku.json"
    before_child = state.read_bytes()
    before_parent = (base / "app" / ".keisaku.json").read_bytes()
    first, replacement = "https://sales.example/", "https://new-sales.example/"
    path.write_text(
        path.read_text().replace("    role: sales", f"    role: sales\n    companion_url: {first}")
    )

    def check_card(expected: str) -> str:
        page = c.get("/")
        assert page.status_code == 200
        card = _form(page.text, "app")
        assert expected in card and 'value="sales" selected' in card
        child_form = _form(page.text, "site")
        assert expected not in child_form and "/links/role" not in child_form
        child = next(r for r in cold_members(load_manifest(path)) if r.id == "site")
        assert child.links == []
        return card

    check_card(first)
    rejected = c.post(
        "/work/site/links/role", data={"slot": "role-0", "role-0": "demo", "index": "0"}
    )
    assert rejected.status_code == 422 and "no link 0 on site" in rejected.text
    assert state.read_bytes() == before_child and first in path.read_text()

    path.write_text(path.read_text().replace(first, replacement))
    assert first not in check_card(replacement)
    updated = c.post(
        "/work/app/links/role", data={"slot": "role-2", "role-2": "demo", "via": "site"}
    )
    assert updated.status_code == 200 and replacement in updated.text
    assert load_manifest(path).projects[1].role == "demo"
    assert state.read_bytes() == before_child
    assert (base / "app" / ".keisaku.json").read_bytes() == before_parent


def test_role_refusals_answer_422(body: tuple[TestClient, Path]) -> None:
    c, base = body
    manifest = (base / "keisaku.yaml").read_bytes()
    r = c.post("/work/tool/links/role", data={"slot": "s", "s": "demo", "via": "site"})
    assert r.status_code == 422 and "site is not a companion of tool" in r.text
    r = c.post("/work/ghost/links/role", data={"slot": "s", "s": "demo", "via": "site"})
    assert r.status_code == 404
    r = c.post("/work/app/links/role", data={"slot": "s", "s": "", "via": "site"})
    assert r.status_code == 422 and "role must be one of" in r.text
    r = c.post("/work/app/links/role", data={"slot": "s", "s": "live", "index": "9"})
    assert r.status_code == 422 and "no link 9 on app" in r.text
    r = c.post("/work/app/links/role", data={"slot": "s", "s": "x", "index": "0"})
    assert r.status_code == 422
    assert (base / "keisaku.yaml").read_bytes() == manifest
