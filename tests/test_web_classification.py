"""The classification panel: a project's types and themes, judged from the
vocabularies the manifest declares, written through the one write path, and
shown on every screen from the same composed records as `status.json`."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from dashboard_kit import between, client, on_disk, project
from keisaku.manifest import load_manifest
from keisaku.status_projection import compose_status, status_envelope


@pytest.fixture
def manifest(tmp_path: Path) -> Path:
    for name in ("lamp", "lamp-site", "vendored"):
        project(tmp_path, name, stage=None)
    path = tmp_path / "keisaku.yaml"
    path.write_text(
        f"version: 1\nprojects:\n  - path: {tmp_path / 'lamp'}\n"
        f"  - path: {tmp_path / 'lamp-site'}\n    companion_of: lamp\n    role: sales\n"
        f"  - path: {tmp_path / 'vendored'}\n    read_only: true\n"
        "types: {tool: Tool, instrument: Instrument}\n"
        "themes:\n  craft: {label: Craft}\n  light: {label: Light, description: About light.}\n"
    )
    return path


def test_choices_round_trip_and_a_parent_edit_refreshes_its_companion(manifest: Path) -> None:
    c = client(manifest)
    response = c.post(
        "/work/lamp/classification",
        data={"types": ["instrument", "tool"], "themes": ["light", "craft"]},
    )
    assert response.status_code == 200 and 'role="status" class="flash">Saved.' in response.text
    assert "<span>Instrument</span><span>Tool</span>" in response.text
    assert response.text.count("<span>Light</span><span>Craft</span>") == 2
    assert 'id="classification-lamp-site" hx-swap-oob="outerHTML"' in response.text
    for url in ("/", "/?reread=1", "/?mode=edit", "/work/lamp"):
        page = c.get(url)
        assert page.status_code == 200
        assert "<span>Instrument</span><span>Tool</span>" in page.text
    envelope = status_envelope(compose_status(load_manifest(manifest)))
    row = next(row for row in envelope["works"] if row["id"] == "lamp")
    assert row["types"] == ["instrument", "tool"] and row["themes"] == ["light", "craft"]
    site = next(row for row in envelope["works"] if row["id"] == "lamp-site")
    assert site["types"] == ["instrument", "tool"]  # a companion takes its parent's
    assert "types" not in on_disk(manifest.parent / "lamp-site")


def test_refusals_leave_the_file_and_clearing_withdraws(manifest: Path) -> None:
    c = client(manifest)
    lamp = manifest.parent / "lamp"
    c.post("/work/lamp/classification", data={"types": ["tool"]})
    before = (lamp / ".keisaku.json").read_bytes()
    invalid = c.post("/work/lamp/classification", data={"types": ["tool", "tool"]})
    assert invalid.status_code == 422 and 'role="alert"' in invalid.text
    assert "at most 3 distinct ids" in invalid.text
    unknown = c.post("/work/lamp/classification", data={"themes": ["dark"]})
    assert unknown.status_code == 422 and "unknown themes id" in unknown.text
    nothing = c.post("/work/lamp/classification", data={})
    assert nothing.status_code == 422 and "Choose types or themes" in nothing.text
    assert (lamp / ".keisaku.json").read_bytes() == before
    cleared = c.post("/work/lamp/classification", data={"types": "", "themes": ""})
    assert cleared.status_code == 200 and "none" in cleared.text
    record = on_disk(lamp)
    assert "types" not in record and "themes" not in record


def test_a_companion_and_a_read_only_project_offer_no_form(manifest: Path) -> None:
    c = client(manifest)
    projects = c.get("/?mode=edit").text
    lamp = between(projects, 'id="w-lamp"', "</details>")
    assert "Type choice 1" in lamp and ">Save</button>" in lamp
    for work_id, note in (("lamp-site", "Taken from lamp."), ("vendored", "")):
        shade = between(projects, f'id="w-{work_id}"', "</details>")
        assert ">Save</button>" not in shade and note in shade
        detail = c.get(f"/work/{work_id}").text
        assert ">Save</button>" not in detail
    refused = c.post("/work/lamp-site/classification", data={"themes": "craft"})
    assert refused.status_code == 422 and "judge its parent" in refused.text
    refused = c.post("/work/vendored/classification", data={"themes": "craft"})
    assert refused.status_code == 422 and "read-only" in refused.text
    assert not (manifest.parent / "vendored" / ".keisaku.json").read_text().count("craft")


def test_the_panel_shows_only_the_declared_levels(tmp_path: Path) -> None:
    project(tmp_path, "lamp", stage=None)
    path = tmp_path / "keisaku.yaml"
    path.write_text(
        f"projects:\n  - path: {tmp_path / 'lamp'}\nthemes: {{craft: {{label: Craft}}}}\n"
        "labels: {theme: Subject}\n"
    )
    c = client(path)
    panel = between(c.get("/work/lamp").text, '<div class="classification"', "</div>\n</div>")
    assert "<dt>Subjects</dt>" in panel and "Types" not in panel and "Door" not in panel
    assert 'aria-label="Subject choice 1"' in c.get("/?mode=edit").text


def test_a_shared_id_is_refused_with_a_sentence(tmp_path: Path) -> None:
    project(tmp_path, "lamp", stage=None)
    project(tmp_path, "copy", {"id": "lamp"}, stage=None)
    path = tmp_path / "keisaku.yaml"
    path.write_text(
        f"projects:\n  - path: {tmp_path / 'lamp'}\n  - path: {tmp_path / 'copy'}\n"
        "types: {tool: Tool}\n"
    )
    c: TestClient = client(path)
    refused = c.post("/work/lamp/classification", data={"types": ["tool"]})
    assert (
        refused.status_code == 422 and "More than one project carries the id lamp" in refused.text
    )
