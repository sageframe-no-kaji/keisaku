"""A manifest kept inside a folder it registers as read-only.

Keisaku never writes into a read-only project's folder, and the manifest is
a file like any other: when it sits inside a protected folder, every editor
that would replace it refuses, the edit that would remove the protecting
registration included, and the folder is byte-for-byte unchanged. A
manifest outside every protected folder edits as before.
"""

import hashlib
from collections.abc import Callable
from pathlib import Path

import pytest
from typer.testing import CliRunner

from conftest import make_project, snapshot
from keisaku import manifest_edit as me
from keisaku.cli import app
from keisaku.manifest import load_manifest
from keisaku.tracking import stop_tracking

Edit = Callable[[Path], object]


def _revision(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


EDITS: dict[str, Edit] = {
    "vocabularies": lambda path: me.set_vocabularies(path, types={"tool": "Tool"}),
    "create-family": lambda path: me.create_family(path, "lamps", "Lamps"),
    "add-project": lambda path: me.add_project(path, "elsewhere"),
    "stop-tracking-the-protector": lambda path: stop_tracking(
        path, "vendored", _revision(path), "."
    ),
}


def _protected(tmp_path: Path) -> tuple[Path, Path]:
    """A read-only project that holds the manifest registering it, by a
    relative path to its own folder."""
    root = make_project(tmp_path, "vendored")
    (tmp_path / "elsewhere").mkdir()
    manifest = root / "keisaku.yaml"
    manifest.write_text("version: 1\nprojects:\n  - path: .\n    read_only: true\n", "utf-8")
    return root, manifest


@pytest.mark.parametrize("edit", EDITS.values(), ids=list(EDITS))
def test_an_edit_to_a_manifest_inside_a_read_only_project_is_refused(
    tmp_path: Path, edit: Edit
) -> None:
    root, manifest = _protected(tmp_path)
    before = snapshot(root)
    with pytest.raises(me.ManifestEditError, match="read-only"):
        edit(manifest)
    assert snapshot(root) == before


def test_a_manifest_in_a_subfolder_of_a_read_only_project_is_protected(tmp_path: Path) -> None:
    root = make_project(tmp_path, "vendored")
    manifest = root / "config" / "keisaku.yaml"
    manifest.parent.mkdir()
    manifest.write_text("projects:\n  - path: ..\n    read_only: true\n", "utf-8")
    before = snapshot(root)
    with pytest.raises(me.ManifestEditError, match="read-only"):
        me.create_family(manifest, "lamps", "Lamps")
    assert snapshot(root) == before


def test_an_edit_that_would_protect_the_manifests_own_folder_is_refused(tmp_path: Path) -> None:
    # After this edit the folder would be read-only, with keisaku's write in it.
    root = make_project(tmp_path, "lantern")
    manifest = root / "keisaku.yaml"
    manifest.write_text("version: 1\nprojects: []\n", "utf-8")
    before = snapshot(root)
    with pytest.raises(me.ManifestEditError, match="read-only"):
        me.add_project(manifest, ".", read_only=True)
    assert snapshot(root) == before


def test_a_manifest_beside_a_read_only_project_edits_as_before(tmp_path: Path) -> None:
    root = make_project(tmp_path, "vendored")
    manifest = tmp_path / "keisaku.yaml"
    manifest.write_text("version: 1\nprojects:\n  - path: vendored\n    read_only: true\n", "utf-8")
    before = snapshot(root)
    me.create_family(manifest, "lamps", "Lamps")
    assert [family.id for family in load_manifest(manifest).families] == ["lamps"]
    assert snapshot(root) == before


def test_the_command_line_refuses_to_register_into_a_protected_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, manifest = _protected(tmp_path)
    monkeypatch.chdir(tmp_path)
    before = snapshot(root)
    result = CliRunner().invoke(app, ["add", "elsewhere", "--manifest", str(manifest)])
    assert result.exit_code == 1
    assert "read-only" in result.stderr
    assert snapshot(root) == before
