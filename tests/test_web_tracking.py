"""Stop tracking from the dashboard leaves the project itself intact and
needs a current confirmation; a registered project whose state file or
folder is unavailable keeps its address and refuses every write."""

from html import unescape
from pathlib import Path
from re import findall

import pytest

from conftest import write_state
from dashboard_kit import between, client, project
from keisaku.manifest import load_manifest
from keisaku.manifest_edit import create_family


def manifest_with(tmp: Path, *ids: str) -> Path:
    path = tmp / "keisaku.yaml"
    lines = []
    for work_id in ids:
        project(tmp, work_id, stage=None)
        lines.append(f"  - path: {tmp / work_id}  # tracked")
    path.write_text("projects:\n" + "\n".join(lines) + "\n# keep this comment\n")
    return path


def fields(html: str) -> dict[str, str]:
    return {name: unescape(value) for name, value in findall(r'name="(\w+)" value="([^"]*)"', html)}


def test_only_a_confirmed_registration_leaves_the_manifest(tmp_path: Path) -> None:
    path = manifest_with(tmp_path, "alpha", "bravo")
    before = path.read_bytes()
    state = tmp_path / "alpha" / ".keisaku.json"
    state_before = state.read_bytes()
    c = client(path)
    url = "/work/alpha/stop-tracking"
    assert url in c.get("/work/alpha").text
    preview = c.get(url)
    assert preview.status_code == 200 and "Cancel" in preview.text
    assert preview.headers["cache-control"] == "no-store"
    assert 'method="post"' in preview.text and str(state.parent) in preview.text
    form = fields(preview.text)
    assert c.post(url).status_code == 422
    assert c.post(url, data={**form, "token": "invented"}).status_code == 409
    assert c.post("/work/bravo/stop-tracking", data=form).status_code == 409
    assert path.read_bytes() == before
    response = c.post(url, data=form, follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == "/desk"
    assert [entry.path.name for entry in load_manifest(path).projects] == ["bravo"]
    assert "# keep this comment" in path.read_text()
    assert state.read_bytes() == state_before
    assert 'id="desk-alpha"' not in c.get("/desk").text
    assert c.post(url, data=form).status_code == 409


def test_a_stale_confirmation_cannot_change_another_registration(tmp_path: Path) -> None:
    path = manifest_with(tmp_path, "alpha", "bravo")
    c = client(path)
    url = "/work/alpha/stop-tracking"
    form = fields(c.get(url).text)
    create_family(path, "new-family", "New")
    before = path.read_bytes()
    assert c.post(url, data=form).status_code == 409
    assert before == path.read_bytes()

    form = fields(c.get(url).text)
    write_state(tmp_path / "alpha", {"id": "bravo", "name": "B"})
    write_state(tmp_path / "bravo", {"id": "alpha", "name": "A"})
    assert "registration changed" in c.post(url, data=form).text
    assert before == path.read_bytes()


@pytest.mark.parametrize(
    ("dependency", "message"),
    [
        ("shared", "multiple or unreadable"),
        ("duplicate", "Several entries register"),
        ("companion", "is a companion of alpha"),
        ("family", "Remove alpha from the F family first"),
        ("edge", "bravo refers to alpha"),
        ("unknown", "No registered project matches"),
    ],
)
def test_a_dependency_is_explained_and_nothing_changes(
    tmp_path: Path, dependency: str, message: str
) -> None:
    path = manifest_with(tmp_path, "alpha", "bravo")
    alpha = {"id": "alpha", "name": "A"}
    work_id = "alpha"
    if dependency == "shared":
        write_state(tmp_path / "alpha", alpha, {"id": "also", "name": "Also"})
    elif dependency == "duplicate":
        write_state(tmp_path / "bravo", alpha)
    elif dependency == "companion":
        with path.open("a") as fh:
            fh.write(f"  - path: {tmp_path / 'site'}\n    companion_of: alpha\n    role: sales\n")
    elif dependency == "family":
        with path.open("a") as fh:
            fh.write("families: [{id: f, name: F, members: [alpha]}]\n")
    elif dependency == "edge":
        edge = {"target": "alpha", "type": "documents"}
        write_state(tmp_path / "bravo", {"id": "bravo", "name": "B", "relationships": [edge]})
    else:
        work_id = "ghost"
    before = path.read_bytes()
    response = client(path).get(f"/work/{work_id}/stop-tracking")
    assert response.status_code == 409 and message in response.text
    assert "Stop tracking</button>" not in response.text
    assert path.read_bytes() == before


def test_dependencies_are_checked_again_on_submission(tmp_path: Path) -> None:
    path = manifest_with(tmp_path, "alpha", "bravo")
    c = client(path)
    url = "/work/alpha/stop-tracking"
    form = fields(c.get(url).text)
    write_state(tmp_path / "alpha", {"id": "alpha", "name": "Alpha"}, {"id": "new", "name": "New"})
    assert c.post(url, data=form).status_code == 409
    assert len(load_manifest(path).projects) == 2


@pytest.mark.parametrize("declared", [False, True])
def test_a_project_whose_folder_is_gone_can_be_stopped(tmp_path: Path, declared: bool) -> None:
    path = manifest_with(tmp_path, "alpha", "bravo")
    if declared:
        path.write_text(
            path.read_text().replace("/alpha  # tracked", "/alpha  # tracked\n    id: lamp")
        )
    work_id = "lamp" if declared else "alpha"
    (tmp_path / "alpha" / ".keisaku.json").unlink()
    (tmp_path / "alpha").rmdir()
    c = client(path)
    assert f'href="/work/{work_id}/stop-tracking"' in between(
        c.get("/desk").text, "the folder is gone", "</section>"
    )
    url = f"/work/{work_id}/stop-tracking"
    preview = c.get(url)
    assert preview.status_code == 200 and str(tmp_path / "alpha") in preview.text
    response = c.post(url, data=fields(preview.text), follow_redirects=False)
    assert response.status_code == 303
    assert [entry.path.name for entry in load_manifest(path).projects] == ["bravo"]
    assert "the folder is gone" not in c.get("/desk").text


@pytest.mark.parametrize("missing", ["state file", "folder", "unreadable state"])
def test_a_pending_project_keeps_its_address_and_refuses_every_write(
    tmp_path: Path, missing: str
) -> None:
    root = tmp_path / "Different_Folder"
    root.mkdir()
    state = write_state(root, {"id": "chosen", "name": "Chosen"})
    companion = project(tmp_path, "site", stage=None)
    manifest = tmp_path / "keisaku.yaml"
    manifest.write_text(
        f"version: 1\nprojects:\n  - path: {root}\n    id: chosen\n"
        f"  - path: {companion}\n    companion_of: chosen\n    role: sales\n"
    )
    c = client(manifest)
    assert '"field":"visibility"' in c.get("/work/chosen").text
    if missing == "unreadable state":
        state.write_text("{")
    else:
        state.unlink()
        if missing == "folder":
            root.rmdir()
    companion_state = companion / ".keisaku.json"
    before = {path: path.read_bytes() for path in (manifest, companion_state)}
    for route, row_id, end in [("/", "w-chosen", "</details>"), ("/desk", "desk-chosen", "</tr>")]:
        response = c.get(route)
        assert response.status_code == 200
        assert 'id="w-different-folder"' not in response.text
        if missing == "folder":
            assert f'id="{row_id}"' not in response.text
        else:
            row = between(response.text, f'id="{row_id}"', end)
            assert "no readable state file yet" in row and "hx-post" not in row
    detail = c.get("/work/chosen")
    assert detail.status_code == 200
    assert "no readable state file yet" in detail.text and '"field":"visibility"' not in detail.text
    assert c.get("/work/different-folder").status_code == 404

    for url, data in [
        ("/work/chosen/judge", {"field": "visibility", "visibility": "public"}),
        ("/work/chosen/judge", {"field": "importance", "importance": "10"}),
        ("/desk/chosen/edit", {"field": "visibility", "value": "private"}),
        ("/desk/chosen/edit", {"field": "importance", "value": "10"}),
        ("/work/chosen/edit", {"field": "visibility", "value": "public"}),
        ("/work/chosen/edit", {"field": "hero", "value": "Updated"}),
        ("/work/chosen/links/role", {"slot": "role", "role": "demo", "index": "0"}),
        ("/work/chosen/links/role", {"slot": "role", "role": "demo", "via": "site"}),
        ("/work/chosen/classification", {"types": "tool"}),
    ]:
        response = c.post(url, data=data)
        assert response.status_code == 422, url
        assert "no readable state file yet" in response.text and "saved ✓" not in response.text
    assert {path: path.read_bytes() for path in before} == before
    assert root.exists() == (missing != "folder")


def test_a_registered_id_names_each_record_in_its_folder(tmp_path: Path) -> None:
    root = tmp_path / "Different_Folder"
    root.mkdir()
    write_state(root, {"id": "chosen", "name": "Primary"}, {"id": "unit-two", "name": "Another"})
    manifest = tmp_path / "keisaku.yaml"
    manifest.write_text(f"version: 1\nprojects:\n  - path: {root}\n    id: chosen\n")
    c = client(manifest)
    for work_id in ("chosen", "unit-two"):
        assert f'id="w-{work_id}"' in c.get("/").text
        assert f'id="desk-{work_id}"' in c.get("/desk").text
        detail = c.get("/work/" + work_id)
        assert detail.status_code == 200 and '"field":"visibility"' in detail.text
    assert c.get("/work/different-folder").status_code == 404
    result = c.post("/desk/unit-two/edit", data={"field": "visibility", "value": "public"})
    assert result.status_code == 200
    assert 'value="public" selected' in c.get("/work/unit-two").text
    assert 'value="private" selected' in c.get("/work/chosen").text
