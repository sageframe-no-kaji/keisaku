"""Withdrawing a judged name or id.

`id` and `name` are override fields every record must carry. Withdrawing a
judgment on one restores the identity the derivation gives the project, so
the state file stays valid, the project answers to that identity at once,
and the next refresh treats the value as derived again rather than as a
judgment.
"""

import json
from pathlib import Path

from typer.testing import CliRunner

from conftest import make_project, write_state
from keisaku.cli import app
from keisaku.editorial import write_editorial
from keisaku.live import compose_live
from keisaku.manifest import load_manifest
from keisaku.refresh import refresh_all


def _record(root: Path) -> dict[str, object]:
    works: list[dict[str, object]] = json.loads((root / ".keisaku.json").read_text())["works"]
    assert len(works) == 1
    return works[0]


def _body(tmp_path: Path, entry: str = "  - path: lantern\n") -> tuple[Path, Path]:
    root = make_project(tmp_path, "lantern")
    path = tmp_path / "keisaku.yaml"
    path.write_text(f"version: 1\nprojects:\n{entry}", "utf-8")
    assert not refresh_all(load_manifest(path)).failed
    return root, path


def test_withdrawing_a_name_restores_the_derived_name(tmp_path: Path) -> None:
    root, path = _body(tmp_path)
    write_editorial(load_manifest(path), "lantern", "name", "New label")
    write_editorial(load_manifest(path), "lantern", "name", None)
    assert _record(root)["name"] == "Lantern"
    # Derived again, not judged: a changed README heading flows on refresh.
    (root / "README.md").write_text("# Lantern Two\n", "utf-8")
    refresh_all(load_manifest(path))
    assert _record(root)["name"] == "Lantern Two"


def test_withdrawing_an_id_restores_the_derived_id_and_the_lookup(tmp_path: Path) -> None:
    root, path = _body(tmp_path)
    write_editorial(load_manifest(path), "lantern", "id", "custom")
    write_editorial(load_manifest(path), "custom", "id", None)
    assert _record(root)["id"] == "lantern"
    write_editorial(load_manifest(path), "lantern", "importance", 5)  # found by its id again
    refresh_all(load_manifest(path))
    assert (_record(root)["id"], _record(root)["importance"]) == ("lantern", 5)


def test_withdrawing_an_id_restores_the_manifests_declared_id(tmp_path: Path) -> None:
    root, path = _body(tmp_path, "  - path: lantern\n    id: lamp\n")
    assert _record(root)["id"] == "lamp"
    write_editorial(load_manifest(path), "lamp", "id", "custom")
    write_editorial(load_manifest(path), "custom", "id", None)
    assert _record(root)["id"] == "lamp"
    write_editorial(load_manifest(path), "lamp", "importance", 6)
    refresh_all(load_manifest(path))
    assert (_record(root)["id"], _record(root)["importance"]) == ("lamp", 6)
    assert [record.id for record in compose_live(load_manifest(path)).records] == ["lamp"]


def test_withdrawing_a_name_with_no_recorded_default_derives_one(tmp_path: Path) -> None:
    # A record written by hand carries no provenance to restore from.
    root = make_project(tmp_path, "lantern")
    write_state(root, {"id": "lantern", "name": "Hand Written"})
    path = tmp_path / "keisaku.yaml"
    path.write_text("version: 1\nprojects:\n  - path: lantern\n", "utf-8")
    write_editorial(load_manifest(path), "lantern", "name", None)
    assert _record(root)["name"] == "Lantern"


def test_the_command_line_withdraws_a_name(tmp_path: Path) -> None:
    root, path = _body(tmp_path)
    runner = CliRunner()
    for value in ("New label", "null"):
        result = runner.invoke(app, ["set", "lantern", "name", value, "--manifest", str(path)])
        assert result.exit_code == 0, result.output
    assert "Withdrew name on lantern." in result.stdout
    assert _record(root)["name"] == "Lantern"
