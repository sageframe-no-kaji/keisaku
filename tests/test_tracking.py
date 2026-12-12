"""Stop tracking leaves the project itself intact, and removes a registration
only when nothing depends on it and the person's confirmation is current."""

import hashlib
from pathlib import Path

import pytest

from conftest import make_project, snapshot, write_state
from keisaku.manifest import load_manifest
from keisaku.manifest_edit import ManifestEditError, create_family
from keisaku.tracking import Registration, stop_target, stop_tracking


def manifest_with(tmp: Path, *ids: str) -> Path:
    path = tmp / "keisaku.yaml"
    lines = []
    for work_id in ids:
        root = tmp / work_id
        root.mkdir()
        write_state(root, {"id": work_id, "name": work_id.title()})
        lines.append(f"  - path: {work_id}  # tracked")
    path.write_text("projects:\n" + "\n".join(lines) + "\n# keep this comment\n", "utf-8")
    return path


def revision(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_a_confirmed_registration_leaves_the_manifest_and_nothing_else(tmp_path: Path) -> None:
    path = manifest_with(tmp_path, "alpha", "bravo")
    state = tmp_path / "alpha" / ".keisaku.json"
    state_before = state.read_bytes()
    target = stop_target(load_manifest(path), "alpha")
    assert target == Registration("alpha", 0)

    manifest = stop_tracking(path, "alpha", revision(path), target.source)
    assert [entry.path.name for entry in manifest.projects] == ["bravo"]
    assert [entry.path.name for entry in load_manifest(path).projects] == ["bravo"]
    text = path.read_text(encoding="utf-8")
    assert "# keep this comment" in text and "alpha" not in text
    assert state.read_bytes() == state_before  # the project is untouched
    with pytest.raises(ManifestEditError, match="No registered project matches 'alpha'"):
        stop_tracking(path, "alpha", revision(path), target.source)


def test_the_last_registration_leaves_an_empty_list(tmp_path: Path) -> None:
    path = manifest_with(tmp_path, "alpha")
    stop_tracking(path, "alpha", revision(path), "alpha")
    assert path.read_text(encoding="utf-8") == "projects: []\n# keep this comment\n"
    assert load_manifest(path).projects == []


def test_a_project_never_refreshed_is_found_by_its_registered_id(tmp_path: Path) -> None:
    path = manifest_with(tmp_path, "alpha")
    (tmp_path / "Bare_Folder").mkdir()
    path.write_text(
        path.read_text("utf-8").replace(
            "# keep", "  - path: Bare_Folder\n  - path: named\n    id: chosen\n# keep"
        ),
        "utf-8",
    )
    (tmp_path / "named").mkdir()
    manifest = load_manifest(path)
    assert stop_target(manifest, "bare-folder") == Registration("Bare_Folder", 1)
    assert stop_target(manifest, "chosen") == Registration("named", 2)


def test_a_project_whose_folder_is_gone_can_be_stopped(tmp_path: Path) -> None:
    path = manifest_with(tmp_path, "alpha", "bravo", "charlie")
    path.write_text(
        path.read_text("utf-8").replace("  - path: charlie", "  - path: charlie\n    id: chosen"),
        "utf-8",
    )
    for name in ("alpha", "charlie"):
        (tmp_path / name / ".keisaku.json").unlink()
        (tmp_path / name).rmdir()
    manifest = load_manifest(path)
    assert stop_target(manifest, "alpha") == Registration("alpha", 0)
    assert stop_target(manifest, "chosen") == Registration("charlie", 2)
    stop_tracking(path, "alpha", revision(path), "alpha")
    stop_tracking(path, "chosen", revision(path), "charlie")
    assert [entry.path.name for entry in load_manifest(path).projects] == ["bravo"]
    assert "# keep this comment" in path.read_text("utf-8")


def test_a_gone_project_still_needed_by_a_family_is_refused(tmp_path: Path) -> None:
    path = manifest_with(tmp_path, "alpha")
    (tmp_path / "alpha" / ".keisaku.json").unlink()
    (tmp_path / "alpha").rmdir()
    with path.open("a", encoding="utf-8") as fh:
        fh.write("families: [{id: f, name: Lamps, members: [alpha]}]\n")
    with pytest.raises(ManifestEditError, match="Remove alpha from the Lamps family first"):
        stop_target(load_manifest(path), "alpha")


def test_a_read_only_project_can_be_stopped(tmp_path: Path) -> None:
    root = make_project(tmp_path, "vendored")
    path = tmp_path / "keisaku.yaml"
    path.write_text("projects:\n  - path: vendored\n    read_only: true\n", "utf-8")
    before = snapshot(root)
    stop_tracking(path, "vendored", revision(path), "vendored")
    assert load_manifest(path).projects == []
    assert snapshot(root) == before


def test_a_stale_confirmation_cannot_change_the_manifest(tmp_path: Path) -> None:
    path = manifest_with(tmp_path, "alpha", "bravo")
    seen = revision(path)
    create_family(path, "new-family", "New")
    before = path.read_bytes()
    with pytest.raises(ManifestEditError, match="The manifest changed"):
        stop_tracking(path, "alpha", seen, "alpha")
    assert path.read_bytes() == before


def test_a_changed_source_cannot_be_removed_on_an_old_confirmation(tmp_path: Path) -> None:
    path = manifest_with(tmp_path, "alpha", "bravo")
    source = stop_target(load_manifest(path), "alpha").source
    write_state(tmp_path / "alpha", {"id": "bravo", "name": "B"})
    write_state(tmp_path / "bravo", {"id": "alpha", "name": "A"})
    before = path.read_bytes()
    with pytest.raises(ManifestEditError, match="registration changed"):
        stop_tracking(path, "alpha", revision(path), source)
    assert path.read_bytes() == before


def test_dependencies_are_checked_again_on_submission(tmp_path: Path) -> None:
    path = manifest_with(tmp_path, "alpha", "bravo")
    source = stop_target(load_manifest(path), "alpha").source
    write_state(tmp_path / "alpha", {"id": "alpha", "name": "Alpha"}, {"id": "new", "name": "New"})
    with pytest.raises(ManifestEditError, match="multiple or unreadable"):
        stop_tracking(path, "alpha", revision(path), source)
    assert len(load_manifest(path).projects) == 2


@pytest.mark.parametrize(
    "dependency",
    ["shared", "duplicate", "invalid", "companion", "family", "edge", "articulated", "unknown"],
)
def test_a_dependency_is_explained_and_nothing_changes(tmp_path: Path, dependency: str) -> None:
    path = manifest_with(tmp_path, "alpha", "bravo")
    alpha = {"id": "alpha", "name": "A"}
    work_id = "alpha"
    if dependency == "shared":
        write_state(tmp_path / "alpha", alpha, {"id": "also", "name": "Also"})
        message = "multiple or unreadable"
    elif dependency == "duplicate":
        write_state(tmp_path / "bravo", alpha)
        message = "Several entries register 'alpha'"
    elif dependency == "invalid":
        write_state(tmp_path / "alpha", alpha, {"name": "missing id"})
        message = "multiple or unreadable"
    elif dependency == "companion":
        with path.open("a", encoding="utf-8") as fh:
            fh.write("  - path: site\n    companion_of: alpha\n    role: sales\n")
        message = "site is a companion of alpha"
    elif dependency == "family":
        with path.open("a", encoding="utf-8") as fh:
            fh.write("families: [{id: f, name: Lamps, members: [alpha]}]\n")
        message = "Remove alpha from the Lamps family first"
    elif dependency in {"edge", "articulated"}:
        edge = {"target": "alpha" if dependency == "edge" else "third", "type": "documents"}
        if dependency == "articulated":
            edge["articulated_in"] = "alpha"
        write_state(tmp_path / "bravo", {"id": "bravo", "name": "B", "relationships": [edge]})
        message = "bravo refers to alpha in its relationships"
    else:
        work_id = "ghost"
        message = "No registered project matches 'ghost'"
    before = path.read_bytes()
    with pytest.raises(ManifestEditError, match=message):
        stop_target(load_manifest(path), work_id)
    with pytest.raises(ManifestEditError, match=message):
        stop_tracking(path, work_id, revision(path), work_id)
    assert path.read_bytes() == before
