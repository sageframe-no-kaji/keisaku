"""Emitting the three projections: written atomically, readable by another
user, never into a read-only project, and whole for a manifest that holds
nothing but projects."""

import json
import stat
from datetime import date
from pathlib import Path

import pytest

from conftest import make_project, write_state
from keisaku.emit import PUBLIC_FILENAME, emit_projections, render
from keisaku.manifest import KeisakuManifest, ProjectEntry, load_manifest, projections_dir
from keisaku.refresh import refresh_all


def test_a_manifest_with_only_projects_composes_and_emits_all_three(tmp_path: Path) -> None:
    for name in ("alpha", "beta"):
        make_project(tmp_path, name)
    path = tmp_path / "keisaku.yaml"
    path.write_text("projects:\n  - path: alpha\n  - path: beta\n", encoding="utf-8")
    manifest = load_manifest(path)
    refresh_all(manifest)
    out = projections_dir(path)
    emission = emit_projections(manifest, out, date(2026, 12, 1))
    assert [p.name for p in emission.paths] == ["full.json", "public.json", "status.json"]
    full, public, status = (json.loads(p.read_text("utf-8")) for p in emission.paths)
    assert [w["id"] for w in full["works"]] == ["alpha", "beta"]
    assert [w["id"] for w in status["works"]] == ["alpha", "beta"]
    assert public["works"] == []  # nothing judged public, so nothing published
    assert public["doors"] == [] and public["families"] == [] and public["labels"] == {}
    assert full["drift"]["missing"] == []
    assert sorted(p.name for p in out.iterdir()) == ["full.json", "public.json", "status.json"]


def test_an_empty_manifest_emits_empty_projections(tmp_path: Path) -> None:
    out = tmp_path / "aggregate"
    emission = emit_projections(KeisakuManifest(), out)
    for path in emission.paths:
        assert json.loads(path.read_text("utf-8"))["works"] == []


def test_the_files_are_readable_by_another_user_and_replaced_whole(tmp_path: Path) -> None:
    root = make_project(tmp_path, "alpha")
    write_state(root, {"id": "alpha", "name": "Alpha", "visibility": "public"})
    out = tmp_path / "out"
    manifest = KeisakuManifest(projects=[ProjectEntry(path=root)])
    emit_projections(manifest, out)
    public = out / PUBLIC_FILENAME
    assert stat.S_IMODE(public.stat().st_mode) == 0o644
    write_state(root, {"id": "alpha", "name": "Alpha"})  # withdrawn from the feed
    emit_projections(manifest, out)
    assert json.loads(public.read_text("utf-8"))["works"] == []
    assert not [p for p in out.iterdir() if p.name.endswith(".tmp")]  # no temporary left


def test_never_into_a_read_only_project(tmp_path: Path) -> None:
    vendored = make_project(tmp_path, "vendored")
    manifest = KeisakuManifest(projects=[ProjectEntry(path=vendored, read_only=True)])
    with pytest.raises(ValueError, match="read-only"):
        emit_projections(manifest, vendored / "aggregate")
    assert not (vendored / "aggregate").exists()


def test_render_is_indented_utf8_with_a_trailing_newline() -> None:
    assert render({"name": "灯"}) == '{\n  "name": "灯"\n}\n'
