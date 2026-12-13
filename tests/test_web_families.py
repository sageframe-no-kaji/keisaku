"""The families editor, `/families`, through the running application.

Invented projects with state files (no git: names are read cold) and a
commented manifest. `manifest_edit`'s own tests prove the comment rule in
depth; here one write proves the screen goes through it.
"""

import os
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from dashboard_kit import between, client, project
from keisaku.manifest import load_manifest

MANIFEST = """\
# fixture manifest: the comments must survive the editor
version: 1
projects:
{projects}
families:
  # the families block
  - id: first
    name: First
    closeness: bonded
    lead: alpha   # alpha leads
    members: [alpha]   # first's members
    attached: [beta]
  - id: second
    name: Second
    closeness: suite
    members: [gamma, ghost]
  - id: empty
    name: Empty
    members: []
# after families
"""


def comments(text: str) -> list[str]:
    return [m.group(0).strip() for m in re.finditer(r"#[^\n]*", text)]


@pytest.fixture
def manifest(tmp_path: Path) -> Path:
    """Six projects: five with state files, `zeta` with none yet (it still
    counts). `ghost` is a member id no project carries."""
    lines = []
    for name in ("alpha", "beta", "gamma", "delta", "eps", "zeta"):
        root = tmp_path / name
        if name == "zeta":
            root.mkdir()
        else:
            project(tmp_path, name, stage=None)
        lines.append(f"  - path: {root}")
    path = tmp_path / "keisaku.yaml"
    path.write_text(MANIFEST.format(projects="\n".join(lines)), encoding="utf-8")
    return path


@pytest.fixture
def c(manifest: Path) -> TestClient:
    return client(manifest)


def families(manifest: Path) -> dict[str, list[str]]:
    return {f.id: f.all_members() for f in load_manifest(manifest).families}


def test_the_page_lists_every_family_and_the_projects_in_none(c: TestClient) -> None:
    r = c.get("/families")
    assert r.status_code == 200
    text = r.text
    for word in ("First", "Second", "Empty", "bonded", "suite"):
        assert word in text
    assert "<b>3</b> families · <b>3</b> projects in no family · 6 projects" in text
    assert 'class="mchip is-lead"' in text and '<span class="role">lead</span>' in text
    assert '<span class="role">attached</span>' in text
    assert 'ghost</span> <span class="role warn">not a registered project</span>' in text
    assert 'href="/work/zeta"' in text  # a project with no state file is still a project
    assert 'name="htmx-config"' in text
    assert text.count("delete family") == 1  # only `empty` qualifies
    assert 'name="closeness" value="bonded"' in text


def test_the_add_select_offers_free_projects_then_moves_but_never_another_lead(
    c: TestClient,
) -> None:
    card = between(c.get("/families").text, 'id="family-empty"', "</section>")
    assert '<optgroup label="in no family">' in card
    assert '<optgroup label="move from First">' in card
    assert '<option value="beta">Beta</option>' in card  # an attached project can move
    assert '<option value="alpha">' not in card  # first's lead cannot
    assert '<option value="ghost">' not in card  # not a project: never offered


def test_create_writes_the_manifest_and_keeps_its_comments(c: TestClient, manifest: Path) -> None:
    before = comments(manifest.read_text(encoding="utf-8"))
    r = c.post("/families", data={"id": "new-one", "name": "New One", "closeness": "loose"})
    assert r.status_code == 200
    assert "saved ✓ created new-one" in r.text and 'id="family-new-one"' in r.text
    assert "new-one" in families(manifest)
    assert load_manifest(manifest).families[-1].closeness == "loose"
    assert comments(manifest.read_text(encoding="utf-8")) == before
    c.post("/families", data={"id": "bare", "name": "Bare"})
    assert load_manifest(manifest).families[-1].closeness is None


def test_a_refused_create_is_a_422_fragment_and_the_file_is_untouched(
    c: TestClient, manifest: Path
) -> None:
    before = manifest.read_bytes()
    r = c.post("/families", data={"id": "New One", "name": "N"})
    assert r.status_code == 422
    assert '<div class="refusal" role="alert"><b>Not saved.</b>' in r.text
    assert "kebab-case" in r.text and 'id="family-first"' in r.text
    assert manifest.read_bytes() == before


def test_rename_closeness_and_lead(c: TestClient, manifest: Path) -> None:
    assert "first is named Summit" in c.post("/families/first/name", data={"name": "Summit"}).text
    assert (
        "first is kindred"
        in c.post("/families/first/closeness", data={"closeness": "kindred"}).text
    )
    r = c.post("/families/second/lead", data={"lead": "gamma"})
    assert "second: lead gamma" in r.text
    family = {f.id: f for f in load_manifest(manifest).families}
    assert (family["first"].name, family["first"].closeness) == ("Summit", "kindred")
    assert family["second"].lead == "gamma"
    r = c.post("/families/second/lead", data={"lead": ""})
    assert "second: no lead" in r.text
    assert next(f for f in load_manifest(manifest).families if f.id == "second").lead is None
    r = c.post("/families/second/closeness", data={"closeness": " "})
    assert "second: no closeness" in r.text
    assert next(f for f in load_manifest(manifest).families if f.id == "second").closeness is None


def test_lead_refusals(c: TestClient) -> None:
    r = c.post("/families/second/lead", data={"lead": "delta"})
    assert r.status_code == 422 and "is not a member of second" in r.text
    r = c.post("/families/first/lead", data={"lead": ""})
    assert r.status_code == 422 and "attached projects need a lead" in r.text


def test_add_and_move_members(c: TestClient, manifest: Path) -> None:
    r = c.post("/families/first/members", data={"work_id": "delta"})
    assert r.status_code == 200 and "added delta to first" in r.text
    r = c.post("/families/empty/members", data={"work_id": "gamma"})
    assert "moved gamma from second to empty" in r.text
    assert families(manifest) == {
        "first": ["alpha", "delta", "beta"],
        "second": ["ghost"],
        "empty": ["gamma"],
    }
    assert "<b>2</b> projects in no family" in r.text  # eps and zeta


def test_add_refusals(c: TestClient, manifest: Path) -> None:
    before = manifest.read_bytes()
    r = c.post("/families/first/members", data={"work_id": ""})
    assert r.status_code == 422 and "choose a project to add" in r.text
    r = c.post("/families/first/members", data={"work_id": "ghost"})
    assert r.status_code == 422 and "&#39;ghost&#39; is not a project in the manifest" in r.text
    r = c.post("/families/second/members", data={"work_id": "alpha"})
    assert r.status_code == 422 and "alpha is the lead of first" in r.text
    assert manifest.read_bytes() == before


def test_remove_members_and_attached(c: TestClient, manifest: Path) -> None:
    r = c.post("/families/first/remove", data={"work_id": "beta"})
    assert r.status_code == 200 and "took beta out of first" in r.text
    c.post("/families/second/remove", data={"work_id": "ghost"})
    assert families(manifest) == {"first": ["alpha"], "second": ["gamma"], "empty": []}
    r = c.post("/families/first/remove", data={"work_id": "alpha"})
    assert r.status_code == 422 and "alpha is the lead of first" in r.text


def test_delete_only_an_empty_family(c: TestClient, manifest: Path) -> None:
    r = c.post("/families/second/delete")
    assert r.status_code == 422 and "second still has members" in r.text
    r = c.post("/families/empty/delete")
    assert r.status_code == 200 and "deleted empty" in r.text
    assert list(families(manifest)) == ["first", "second"]
    assert comments(manifest.read_text(encoding="utf-8"))[-1] == "# after families"


@pytest.mark.parametrize(
    ("route", "data"),
    [
        ("name", {"name": "X"}),
        ("closeness", {"closeness": "suite"}),
        ("lead", {"lead": ""}),
        ("members", {"work_id": "eps"}),
        ("remove", {"work_id": "eps"}),
        ("delete", {}),
    ],
)
def test_an_unknown_family_is_404(c: TestClient, route: str, data: dict[str, str]) -> None:
    assert c.post(f"/families/nope/{route}", data=data).status_code == 404


def test_a_hand_edit_while_the_server_runs_shows_on_the_next_request(
    c: TestClient, manifest: Path
) -> None:
    c.get("/families")
    text = manifest.read_text(encoding="utf-8")
    manifest.write_text(
        text.replace("# after families\n", "  - id: by-hand\n    name: By Hand\n"),
        encoding="utf-8",
    )
    stat = manifest.stat()
    os.utime(manifest, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000_000))
    assert 'id="family-by-hand"' in c.get("/families").text


def test_a_family_write_reaches_the_other_screens(c: TestClient) -> None:
    assert "first (member)" not in c.get("/work/delta").text
    c.post("/families/first/members", data={"work_id": "delta"})
    assert "first (member)" in c.get("/work/delta").text
    assert "first (lead)" in c.get("/work/alpha").text


def test_the_words_come_from_the_labels(manifest: Path) -> None:
    text = manifest.read_text(encoding="utf-8")
    manifest.write_text(
        text + "labels: {family: Range, lead: Summit, attached: Foothill}\n", encoding="utf-8"
    )
    c = client(manifest)
    page = c.get("/families").text
    assert "<title>Ranges — keisaku</title>" in page and '<h1 class="page-h">Ranges</h1>' in page
    assert '<span class="k">Summit</span>' in page and '<span class="role">summit</span>' in page
    assert "Foothill (1): set by hand in the manifest" in page
    assert "projects in no range" in page and "New range" in page
    assert "second: summit gamma" in c.post("/families/second/lead", data={"lead": "gamma"}).text
    assert (
        "Range</span>" in c.get("/work/alpha").text
        and "first (summit)" in c.get("/work/alpha").text
    )


def test_the_count_line_counts_in_the_singular(tmp_path: Path) -> None:
    root = project(tmp_path, "solo", stage=None)
    path = tmp_path / "keisaku.yaml"
    path.write_text(
        f"version: 1\nprojects:\n  - path: {root}\n"
        "families:\n  - id: one\n    name: One\n    members: []\n",
        encoding="utf-8",
    )
    text = client(path).get("/families").text
    assert "<b>1</b> family · <b>1</b> project in no family · 1 project</p>" in text
