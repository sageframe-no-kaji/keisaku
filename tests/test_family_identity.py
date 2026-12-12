"""A family's id names one declaration.

The feed carries a family's name and closeness when a work in the feed is
in that family, and finds the family by id. Two declarations with one id
would let a public member of the first publish the second's metadata,
whose members may all be private. So a manifest that declares one family
id twice does not load, whichever face reads it, and nothing is emitted
from it.
"""

from pathlib import Path

import pytest
from typer.testing import CliRunner

from conftest import make_project
from keisaku.cli import app
from keisaku.editorial import write_editorial
from keisaku.emit import emit_projections
from keisaku.manifest import load_manifest, projections_dir
from keisaku.refresh import refresh_all

TWICE = """\
version: 1
projects:
  - path: lantern
  - path: cinder
families:
  - id: lamps
    name: The Lamps
    members: [lantern]
  - id: lamps
    name: The Hidden Kiln
    closeness: secret-closeness
    members: [cinder]
"""


def test_a_family_id_declared_twice_does_not_load(tmp_path: Path) -> None:
    path = tmp_path / "keisaku.yaml"
    path.write_text(TWICE, "utf-8")
    with pytest.raises(ValueError, match="family lamps: id is declared twice"):
        load_manifest(path)


def test_the_feed_is_never_written_from_an_ambiguous_family(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("lantern", "cinder"):
        make_project(tmp_path, name)
    path = tmp_path / "keisaku.yaml"
    single = TWICE.split("  - id: lamps\n    name: The Hidden Kiln")[0]
    path.write_text(single, "utf-8")
    manifest = load_manifest(path)
    refresh_all(manifest)
    write_editorial(manifest, "lantern", "visibility", "public")
    path.write_text(TWICE, "utf-8")  # the hand edit that declares the id again
    monkeypatch.chdir(tmp_path)
    result = CliRunner().invoke(app, ["aggregate", "--manifest", str(path)])
    assert result.exit_code == 1
    assert "family lamps: id is declared twice" in result.stderr
    assert not projections_dir(path).exists()


def test_distinct_families_still_reach_the_feed_with_their_own_metadata(tmp_path: Path) -> None:
    for name in ("lantern", "cinder"):
        make_project(tmp_path, name)
    path = tmp_path / "keisaku.yaml"
    path.write_text(
        TWICE.replace("  - id: lamps\n    name: The Hidden", "  - id: kiln\n    name: The Hidden"),
        "utf-8",
    )
    manifest = load_manifest(path)
    refresh_all(manifest)
    write_editorial(manifest, "lantern", "visibility", "public")
    emission = emit_projections(load_manifest(path), projections_dir(path))
    public = (emission.paths[1]).read_text("utf-8")
    assert '"The Lamps"' in public
    assert "Hidden" not in public and "secret-closeness" not in public
