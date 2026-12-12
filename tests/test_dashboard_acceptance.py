"""The dashboard's acceptance, over invented Ho projects with git history.

One manifest exercises every tag level (types, themes, doors, a family with a
lead, a member and an attached project, a companion, labels), a read-only
project, and two folders that carry one id. Another holds nothing but
`projects:`. Every screen answers for both; a judgment made on each editing
surface lands in the right file and survives a refresh; the refusals read as
sentences; the chain pane opens a document and refuses anything else.
"""

import json
import re
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from conftest import make_project, snapshot, write_state
from dashboard_kit import BASE, between, client, on_disk
from keisaku.manifest import load_manifest
from keisaku.refresh import refresh_all
from keisaku.web import create_app

LEVELS = """\
# Every optional level, for the dashboard's acceptance.
version: 1
projects:
  - path: lantern
  - path: wick
  - path: oil
  - path: lantern-site   # sells the lantern
    companion_of: lantern
    role: sales
  - path: vendored
    read_only: true
  - path: twin-a
  - path: twin-b
labels:
  door: Section
  family: Range
  lead: Summit
types:
  tool: Tool
  lamp: Lamp
themes:
  light:
    label: Light
doors:
  - id: east
    number: 1
    name: East wing
  - id: west
    number: 2
    name: West wing
families:
  - id: lamps
    name: The Lamps
    closeness: close
    lead: lantern
    members: [lantern, wick]
    attached: [oil]
"""

STATE_FILES = ("lantern", "wick", "oil", "lantern-site", "twin-a", "twin-b")


def _chain(root: Path) -> None:
    process = root / "ho-process"
    (process / "hos").mkdir(exist_ok=True)
    (process / f"kamae-1-{root.name}-seed.md").write_text("# Seed\n", encoding="utf-8")
    (process / f"kamae-4-{root.name}-ho-overview.md").write_text(
        "## Phase 1 — Light\n### ho-01 — The wick\n### ho-02 — The glass\n", encoding="utf-8"
    )
    (process / "hos" / "ho-01-the-wick.md").write_text(
        "---\nho: '01'\nstatus: in-progress\n---\n# ho-01 — The wick\n", encoding="utf-8"
    )


@pytest.fixture
def levels(tmp_path: Path) -> Path:
    for name in ("lantern", "wick", "oil", "lantern-site", "vendored", "twin-a", "twin-b"):
        make_project(tmp_path, name)
    _chain(tmp_path / "lantern")
    manifest = tmp_path / "keisaku.yaml"
    manifest.write_text(LEVELS, encoding="utf-8")
    refresh_all(load_manifest(manifest))
    for twin in ("twin-a", "twin-b"):  # two folders, one id
        write_state(tmp_path / twin, {"id": "twin", "name": "Twin"})
    return manifest


@pytest.fixture
def plain(tmp_path: Path) -> Path:
    for name in ("lantern", "wick"):
        make_project(tmp_path, name)
    (tmp_path / "unrefreshed").mkdir()
    manifest = tmp_path / "keisaku.yaml"
    manifest.write_text(
        "projects:\n  - path: lantern\n  - path: wick\n  - path: unrefreshed\n", encoding="utf-8"
    )
    refresh_all(load_manifest(manifest))
    return manifest


def _every_screen(c: TestClient, ids: list[str]) -> dict[str, str]:
    pages = {}
    for url in [
        "/",
        "/?mode=edit",
        "/?reread=1",
        "/desk",
        "/desk/count",
        "/families",
        "/static/htmx.min.js",
        *(f"/work/{work_id}" for work_id in ids),
        *(f"/work/{work_id}/stop-tracking" for work_id in ids),
    ]:
        response = c.get(url)
        assert response.status_code in (200, 409), url  # 409: a refused removal explained
        pages[url] = response.text
    return pages


def test_every_screen_answers_for_every_level(levels: Path) -> None:
    c = client(levels)
    pages = _every_screen(c, ["lantern", "wick", "oil", "lantern-site", "vendored"])
    home = pages["/"]
    assert home.count('<details class="shade') == 7
    head = between(home, 'id="head"', "</div>")
    assert ">Type</button>" in head and ">Section</button>" in head
    assert re.findall(
        r'<option value="(\w+)">(\w+)</option>', between(home, 'id="group"', "</select>")
    ) == [
        ("family", "range"),
        ("type", "type"),
        ("door", "section"),
    ]
    assert "companion of lantern (sales)" in home
    assert '<span class="g">The Lamps</span>' in home
    edit = pages["/?mode=edit"]
    assert "Read-only project: keisaku never writes into its folder." in edit
    assert "More than one project carries the id twin" in edit
    assert pages["/work/lantern"].count("Range") >= 1 and "lamps (summit)" in pages["/work/lantern"]
    assert "lamps (attached)" in pages["/work/oil"]
    assert "Range" in pages["/families"] and "Summit" in pages["/families"]
    assert "close" in pages["/families"]
    assert ">Section</a>" in pages["/desk"]
    assert "Read-only project" in between(pages["/desk"], 'id="desk-vendored"', "</tr>")
    assert "Remove lantern from the The Lamps family first" in pages["/work/lantern/stop-tracking"]
    assert c.get("/work/twin").status_code == 409
    assert "More than one project carries the id twin" in c.get("/work/twin").text


def test_every_screen_answers_for_a_manifest_of_only_projects(plain: Path) -> None:
    c = client(plain)
    pages = _every_screen(c, ["lantern", "wick", "unrefreshed"])
    home = pages["/"]
    assert home.count('<details class="shade') == 3
    head = between(home, 'id="head"', "</div>")
    assert ">Type<" not in head and ">Door<" not in head
    assert 'id="group"' not in home and 'class="ghead"' not in home
    assert 'class="classification"' not in pages["/?mode=edit"]
    assert 'name="door"' not in pages["/?mode=edit"] and "Introduces" not in pages["/?mode=edit"]
    desk_head = between(pages["/desk"], "<thead>", "</thead>")
    assert ">Type<" not in desk_head and ">Door<" not in desk_head and "Introduces" not in desk_head
    detail = pages["/work/lantern"]
    assert 'class="classification"' not in detail and "Family" not in detail
    assert "Door" not in detail
    assert "no readable state file yet" in pages["/work/unrefreshed"]
    assert "0</b> families" in pages["/families"]
    for page in (home, pages["/desk"], pages["/families"], detail):
        assert re.search(r"(?:src|href)=\"(?:https?:)?//", page) is None


def test_the_labels_change_the_words_on_the_page(levels: Path) -> None:
    c = client(levels)
    home = c.get("/").text
    assert ">Section</button>" in home and ">Door<" not in home
    assert '<option value="family">range</option>' in home
    assert 'href="/families">Ranges</a>' in home
    families = c.get("/families").text
    assert (
        '<span class="k">Summit</span>' in families
        and '<span class="role">summit</span>' in families
    )
    assert "Lead" not in families
    plain = levels.read_text().replace(
        "labels:\n  door: Section\n  family: Range\n  lead: Summit\n", ""
    )
    levels.write_text(plain)
    home = client(levels).get("/").text
    assert ">Door</button>" in home and 'href="/families">Families</a>' in home
    assert '<span class="k">Lead</span>' in client(levels).get("/families").text


@pytest.mark.parametrize(
    ("url", "data", "project", "key", "value"),
    [
        ("/work/wick/judge", {"field": "importance", "importance": "7"}, "wick", "importance", 7),
        ("/desk/wick/edit", {"field": "door", "value": "west"}, "wick", "door", "west"),
        ("/work/wick/edit", {"field": "hero", "value": "A wick."}, "wick", "hero", "A wick."),
        ("/work/wick/classification", {"types": ["lamp"]}, "wick", "types", ["lamp"]),
    ],
)
def test_a_judgment_on_each_surface_lands_in_its_file_and_survives_a_refresh(
    levels: Path, url: str, data: dict[str, str], project: str, key: str, value: object
) -> None:
    c = client(levels)
    root = levels.parent / project
    others = {name: (levels.parent / name / ".keisaku.json").read_bytes() for name in STATE_FILES}
    response = c.post(url, data=data)
    assert response.status_code == 200, response.text
    assert on_disk(root)[key] == value
    for name, before in others.items():
        if name != project:
            assert (levels.parent / name / ".keisaku.json").read_bytes() == before
    report = refresh_all(load_manifest(levels))
    assert report.failed == [] and root not in report.no_git
    assert on_disk(root)[key] == value


def test_a_family_judgment_lands_in_the_manifest_and_survives_a_refresh(levels: Path) -> None:
    c = client(levels)
    before = levels.read_text()
    assert c.post("/families/lamps/lead", data={"lead": "wick"}).status_code == 200
    assert levels.read_text() == before.replace("    lead: lantern\n", "    lead: wick\n")
    refresh_all(load_manifest(levels))
    assert load_manifest(levels).families[0].lead == "wick"
    assert "lamps (summit)" in c.get("/work/wick").text


def test_a_write_to_a_read_only_project_is_refused_with_a_sentence(levels: Path) -> None:
    c = client(levels)
    vendored = levels.parent / "vendored"
    before = snapshot(vendored)
    for url, data in [
        ("/work/vendored/judge", {"field": "importance", "importance": "3"}),
        ("/desk/vendored/edit", {"field": "visibility", "value": "public"}),
        ("/work/vendored/edit", {"field": "hero", "value": "Mine"}),
        ("/work/vendored/classification", {"types": ["tool"]}),
    ]:
        response = c.post(url, data=data)
        assert response.status_code == 422, url
        assert "vendored is read-only: keisaku never writes into its folder" in response.text
    assert snapshot(vendored) == before


def test_a_write_to_a_shared_id_is_refused_with_a_sentence(levels: Path) -> None:
    c = client(levels)
    twins = {
        name: (levels.parent / name / ".keisaku.json").read_bytes() for name in ("twin-a", "twin-b")
    }
    for url, data in [
        ("/work/twin/judge", {"field": "importance", "importance": "3"}),
        ("/desk/twin/edit", {"field": "importance", "value": "3"}),
        ("/work/twin/edit", {"field": "hero", "value": "Which?"}),
        ("/work/twin/classification", {"types": ["tool"]}),
    ]:
        response = c.post(url, data=data)
        assert response.status_code == 422, url
        assert "more than one project" in response.text.lower(), url
        assert "another id" in response.text, url
    for name, before in twins.items():
        assert (levels.parent / name / ".keisaku.json").read_bytes() == before


def test_the_chain_pane_lists_the_chain_and_opens_one_document(
    levels: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("keisaku.web.judge.sys.platform", "darwin")
    c = TestClient(create_app(levels), base_url=BASE, client=("127.0.0.1", 5000))
    page = c.get("/").text
    chains = json.loads(
        between(page, '<script type="application/json" id="chain-data">', "</script>")
    )
    lantern = chains["lantern"]
    assert lantern["docs"]["K1"] == "ho-process/kamae-1-lantern-seed.md"
    assert lantern["docs"]["K3"] == "README.md"
    assert lantern["docs"]["K4"] == "ho-process/kamae-4-lantern-ho-overview.md"
    assert lantern["docs"]["K6"] == "ho-process/kamae-6-lantern-state-memory.md"
    assert [(h["id"], h["title"], h["status"]) for h in lantern["hos"]] == [
        ("01", "The wick", "in-progress"),
        ("02", "The glass", "planned"),
    ]
    links = json.loads(
        between(page, '<script type="application/json" id="verified-links">', "</script>")
    )
    href = links["lantern"]["docs"]["ho-process/hos/ho-01-the-wick.md"]
    with patch("keisaku.web.judge.run") as launch:
        assert c.post(href, headers={"origin": BASE}).status_code == 204
        assert launch.call_args.args[0][1] == str(
            (levels.parent / "lantern" / "ho-process" / "hos" / "ho-01-the-wick.md").resolve()
        )
        launch.reset_mock()
        for outside in ("/chain-doc/../../keisaku.yaml", "/chain-doc/" + "f" * 64):
            assert c.post(outside, headers={"origin": BASE}).status_code in (404, 405)
        launch.assert_not_called()


def test_stop_tracking_removes_a_project_whose_folder_is_gone(plain: Path) -> None:
    import shutil

    shutil.rmtree(plain.parent / "wick")
    c = client(plain)
    preview = c.get("/work/wick/stop-tracking")
    assert preview.status_code == 200
    form = dict(re.findall(r'name="(\w+)" value="([^"]*)"', preview.text))
    assert c.post("/work/wick/stop-tracking", data=form, follow_redirects=False).status_code == 303
    assert [str(entry.path) for entry in load_manifest(plain).projects] == [
        "lantern",
        "unrefreshed",
    ]
