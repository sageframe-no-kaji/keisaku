"""A first run, end to end, as a new user meets keisaku: a temporary folder,
no manifest anywhere, two invented Ho projects, the command line, and then
the agent tools over the same folder."""

import json
from pathlib import Path
from typing import Any

import anyio
import pytest
from mcp.shared.memory import create_connected_server_and_client_session
from typer.testing import CliRunner

from conftest import make_project
from keisaku import mcp_server
from keisaku.cli import app
from keisaku.manifest import MANIFEST_FILENAME, load_manifest
from keisaku.statefile import state_file_path
from test_overlay import write_k6

runner = CliRunner()


def keisaku(*args: str, code: int = 0) -> str:
    """Run one command; fail the test with its output on an unexpected exit."""
    result = runner.invoke(app, list(args))
    assert result.exit_code == code, f"keisaku {' '.join(args)}\n{result.output}"
    return result.stdout if code == 0 else result.stderr


@pytest.fixture
def first_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An empty home and an empty working folder holding two invented Ho
    projects, Lantern (dev, clear) and Orchard (beta, blocked)."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    work = tmp_path / "work"
    for name in ("lantern", "orchard"):
        make_project(work, name)
    write_k6(
        work / "orchard",
        stage="beta",
        next_text="graft the new stock. Then prune.",
        holdup="BLOCKED: the nursery has not shipped.",
    )
    monkeypatch.chdir(work)
    return work


def test_a_first_run_from_nothing_to_three_projections(first_run: Path) -> None:
    # No manifest anywhere: the message says where keisaku looked and what to do.
    err = keisaku("status", code=1)
    assert "no manifest found" in err and "keisaku init" in err

    out = keisaku("init")
    manifest = first_run / MANIFEST_FILENAME
    assert f"Wrote {manifest}." in out
    assert load_manifest(manifest).projects == []

    for name in ("lantern", "orchard"):
        out = keisaku("add", name)
        assert f"Added {name} ({name})" in out
        assert "a state-summary block (stage" in out
    assert [e.registered_id() for e in load_manifest(manifest).projects] == ["lantern", "orchard"]

    out = keisaku("refresh")
    assert "2 state file(s) written" in out
    for name in ("lantern", "orchard"):
        assert state_file_path(first_run / name).exists()

    rows = keisaku("status").splitlines()
    assert rows[1].split()[:3] == ["lantern", "dev", "more"]
    assert rows[2].split()[:3] == ["orchard", "beta", "graft"]
    assert rows[3] == "  !! BLOCKED: the nursery has not shipped."

    out = keisaku("aggregate")
    aggregate = first_run / "aggregate"
    assert sorted(p.name for p in aggregate.iterdir()) == [
        "full.json",
        "public.json",
        "status.json",
    ]
    status = json.loads((aggregate / "status.json").read_text(encoding="utf-8"))
    assert [row["id"] for row in status["works"]] == ["lantern", "orchard"]

    assert keisaku("set", "lantern", "importance", "7") == "Set importance on lantern: 7\n"
    keisaku("refresh")
    lantern = json.loads(state_file_path(first_run / "lantern").read_text(encoding="utf-8"))
    assert lantern["works"][0]["importance"] == 7


def test_the_six_agent_tools_answer_over_the_same_folder(
    first_run: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    keisaku("init")
    keisaku("add", "lantern")
    keisaku("add", "orchard")
    keisaku("refresh")
    monkeypatch.setattr(mcp_server, "_manifest_override", None)  # found by the lookup, as in use

    async def go() -> None:
        async with create_connected_server_and_client_session(mcp_server.server) as session:
            calls: list[tuple[str, dict[str, Any]]] = [
                ("overview", {}),
                ("needs_me", {}),
                ("work_state", {"work_id": "orchard"}),
                ("graph", {}),
                ("drift", {}),
                ("set_editorial", {"work_id": "lantern", "field": "importance", "value": 7}),
            ]
            answers: dict[str, dict[str, Any]] = {}
            for tool, arguments in calls:
                result = await session.call_tool(tool, arguments)
                assert not result.isError, (tool, result.content)
                assert result.structuredContent is not None, tool
                answers[tool] = result.structuredContent
            assert [row["id"] for row in answers["overview"]["works"]] == ["lantern", "orchard"]
            assert answers["needs_me"]["works"][0]["id"] == "orchard"  # blocked first
            assert answers["work_state"]["status"]["blocked"] is True
            assert answers["graph"]["edges"] == []
            assert answers["drift"]["count"] == 0
            assert answers["set_editorial"]["work"]["importance"] == 7

            refused = await session.call_tool(
                "set_editorial", {"work_id": "lantern", "field": "last_updated", "value": "x"}
            )
            assert refused.isError
            assert "derived" in str(refused.content)

    anyio.run(go)
    lantern = json.loads(state_file_path(first_run / "lantern").read_text(encoding="utf-8"))
    assert lantern["works"][0]["importance"] == 7
    assert lantern["works"][0]["last_updated"] != "x"


def test_the_watch_keeps_the_same_folder_current(first_run: Path) -> None:
    keisaku("init")
    keisaku("add", "lantern")
    keisaku("refresh")
    seen = first_run / "seen.txt"
    keisaku("watch", "--once", "--after", f'echo "$KEISAKU_STATUS_PATH" > {seen}')
    status = first_run / "aggregate" / "status.json"
    assert seen.read_text(encoding="utf-8").strip() == str(status.resolve())
    rows = json.loads(status.read_text(encoding="utf-8"))["works"]
    assert [row["id"] for row in rows] == ["lantern"]
