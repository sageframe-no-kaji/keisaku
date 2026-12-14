"""A relationship names another project by id, so it is a write that names a
project: an edge whose target, or whose `articulated_in`, more than one
registered project answers to is refused, because it cannot say which one
it means. An id no project answers to stays allowed and is flagged as a
dangling edge, as before."""

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from conftest import make_project, snapshot
from keisaku.cli import app
from keisaku.manifest import load_manifest
from keisaku.refresh import refresh_all


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    """`solo` and `birch`, refreshed, beside two projects that both declare
    `shared`."""
    for name in ("solo", "birch", "one", "two"):
        make_project(tmp_path, name)
    path = tmp_path / "keisaku.yaml"
    path.write_text(
        "version: 1\nprojects:\n  - path: solo\n  - path: birch\n"
        "  - path: one\n    id: shared\n  - path: two\n    id: shared\n",
        "utf-8",
    )
    refresh_all(load_manifest(path))
    return path


@pytest.mark.parametrize(
    "edge",
    [
        {"target": "shared", "type": "validates"},
        {"target": "birch", "type": "documents", "articulated_in": "shared"},
    ],
    ids=["target", "articulated-in"],
)
def test_an_edge_to_an_ambiguous_id_is_refused(workspace: Path, edge: dict[str, str]) -> None:
    before = snapshot(workspace.parent)
    result = CliRunner().invoke(
        app,
        ["set", "solo", "relationships", json.dumps([edge]), "--manifest", str(workspace)],
    )
    assert result.exit_code == 1
    assert "more than one project" in result.output
    assert snapshot(workspace.parent) == before


def test_an_edge_to_one_project_or_to_none_is_written(workspace: Path) -> None:
    edges = [
        {"target": "birch", "type": "validates"},
        {"target": "elsewhere", "type": "responds_to"},
    ]
    result = CliRunner().invoke(
        app,
        ["set", "solo", "relationships", json.dumps(edges), "--manifest", str(workspace)],
    )
    assert result.exit_code == 0, result.output
    work = json.loads((workspace.parent / "solo" / ".keisaku.json").read_text("utf-8"))["works"][0]
    assert [edge["target"] for edge in work["relationships"]] == ["birch", "elsewhere"]
