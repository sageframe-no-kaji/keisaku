"""Withdrawing a judged name or id.

`id` and `name` are override fields every record must carry. Withdrawing a
judgment on one restores the identity the derivation gives the project, so
the state file stays valid, the project answers to that identity at once,
and the next refresh treats the value as derived again rather than as a
judgment.
"""

import json
from pathlib import Path

import anyio
import pytest
from mcp.shared.memory import create_connected_server_and_client_session
from typer.testing import CliRunner

from conftest import make_project, write_state
from keisaku import mcp_server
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


# ── after the withdrawal, the identity keeps following its source ────────────

_PROVENANCE = {"generated_at": "2026-01-01T00:00:00", "generator_version": "1"}

# The record a person wrote before keisaku ever refreshed the project: no
# provenance, provenance with no recorded defaults, provenance whose
# recorded defaults leave out the field.
HAND_WRITTEN: dict[str, dict[str, object]] = {
    "no-provenance": {},
    "provenance-without-defaults": {"_keisaku": dict(_PROVENANCE)},
    "defaults-without-the-field": {
        "_keisaku": {**_PROVENANCE, "derived_defaults": {"tags": ["python"]}}
    },
}


def _hand_written(tmp_path: Path, extra: dict[str, object], entry: str = "") -> tuple[Path, Path]:
    root = make_project(tmp_path, "first")
    (root / "README.md").write_text("# First\n", "utf-8")
    write_state(root, {"id": "first", "name": "Hand Named", "importance": 4, **extra})
    path = tmp_path / "keisaku.yaml"
    path.write_text(f"version: 1\nprojects:\n  - path: first\n{entry}", "utf-8")
    return root, path


@pytest.mark.parametrize("extra", HAND_WRITTEN.values(), ids=list(HAND_WRITTEN))
def test_a_withdrawn_name_follows_the_readme_after_it_changes(
    tmp_path: Path, extra: dict[str, object]
) -> None:
    root, path = _hand_written(tmp_path, extra)
    write_editorial(load_manifest(path), "first", "name", None)
    assert _record(root)["name"] == "First"
    (root / "README.md").write_text("# Second title\n", "utf-8")
    # The live read follows at once, before any refresh.
    assert [r.name for r in compose_live(load_manifest(path)).records] == ["Second title"]
    assert not refresh_all(load_manifest(path)).failed
    assert (_record(root)["name"], _record(root)["importance"]) == ("Second title", 4)
    # And on: the next change flows too.
    (root / "README.md").write_text("# Third title\n", "utf-8")
    refresh_all(load_manifest(path))
    assert _record(root)["name"] == "Third title"


@pytest.mark.parametrize("extra", HAND_WRITTEN.values(), ids=list(HAND_WRITTEN))
def test_a_withdrawn_id_follows_the_manifest_after_it_changes(
    tmp_path: Path, extra: dict[str, object]
) -> None:
    root, path = _hand_written(tmp_path, {**extra, "id": "custom"}, "    id: lamp-a\n")
    write_editorial(load_manifest(path), "custom", "id", None)
    assert _record(root)["id"] == "lamp-a"
    path.write_text("version: 1\nprojects:\n  - path: first\n    id: lamp-b\n", "utf-8")
    assert [r.id for r in compose_live(load_manifest(path)).records] == ["lamp-b"]
    assert not refresh_all(load_manifest(path)).failed
    assert (_record(root)["id"], _record(root)["importance"]) == ("lamp-b", 4)
    write_editorial(load_manifest(path), "lamp-b", "importance", 6)  # found by it
    assert _record(root)["importance"] == 6


@pytest.mark.parametrize("extra", HAND_WRITTEN.values(), ids=list(HAND_WRITTEN))
def test_a_withdrawn_id_follows_the_folder_after_it_moves(
    tmp_path: Path, extra: dict[str, object]
) -> None:
    root, path = _hand_written(tmp_path, {**extra, "id": "custom"})
    write_editorial(load_manifest(path), "custom", "id", None)
    assert _record(root)["id"] == "first"
    moved = root.rename(tmp_path / "moved")
    path.write_text("version: 1\nprojects:\n  - path: moved\n", "utf-8")
    assert not refresh_all(load_manifest(path)).failed
    assert (_record(moved)["id"], _record(moved)["importance"]) == ("moved", 4)


def test_withdrawing_again_changes_nothing(tmp_path: Path) -> None:
    root, path = _hand_written(tmp_path, {})
    write_editorial(load_manifest(path), "first", "name", None)
    before = (root / ".keisaku.json").read_bytes()
    write_editorial(load_manifest(path), "first", "name", None)
    assert (root / ".keisaku.json").read_bytes() == before


def test_a_withdrawal_through_the_faces_follows_the_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, path = _hand_written(tmp_path, {})
    result = CliRunner().invoke(app, ["set", "first", "name", "null", "--manifest", str(path)])
    assert result.exit_code == 0, result.output
    (root / "README.md").write_text("# Second title\n", "utf-8")
    refresh_all(load_manifest(path))
    assert _record(root)["name"] == "Second title"

    write_editorial(load_manifest(path), "first", "name", "Judged")
    monkeypatch.setattr(mcp_server, "_manifest_override", path)

    async def withdraw() -> None:
        async with create_connected_server_and_client_session(mcp_server.server) as session:
            answer = await session.call_tool(
                "set_editorial", {"work_id": "first", "field": "name", "value": None}
            )
            assert not answer.isError, answer.content

    anyio.run(withdraw)
    (root / "README.md").write_text("# Third title\n", "utf-8")
    refresh_all(load_manifest(path))
    assert (_record(root)["name"], _record(root)["importance"]) == ("Third title", 4)
