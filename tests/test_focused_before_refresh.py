"""A focused read of a project registered but not yet refreshed.

The full live read derives every registered project, so it already shows a
project before its first refresh. The focused read must find the same
project by the same id, derived live, while an id no registered project
carries still degrades to the plain persisted read, and a write still
needs a state file.
"""

import json
from pathlib import Path
from typing import Any

import anyio
import pytest
from mcp.shared.memory import create_connected_server_and_client_session

from conftest import make_project
from keisaku import mcp_server
from keisaku.editorial import write_editorial
from keisaku.live import compose_focused, compose_live
from keisaku.manifest import load_manifest
from keisaku.refresh import refresh_all

MANIFEST = "version: 1\nprojects:\n  - path: first\n  - path: second\n    id: chosen\n"


@pytest.fixture
def unrefreshed(tmp_path: Path) -> Path:
    for name in ("first", "second"):
        make_project(tmp_path, name)
    path = tmp_path / "keisaku.yaml"
    path.write_text(MANIFEST, "utf-8")
    return path


@pytest.mark.parametrize("work_id", ["first", "chosen"])
def test_a_focused_read_finds_a_project_before_its_first_refresh(
    unrefreshed: Path, work_id: str
) -> None:
    manifest = load_manifest(unrefreshed)
    assert {record.id for record in compose_live(manifest).records} == {"first", "chosen"}
    focused = compose_focused(manifest, work_id)
    (record,) = (record for record in focused.records if record.id == work_id)
    assert record.state is not None and record.state.next == "more fixture work."
    assert not (unrefreshed.parent / "first" / ".keisaku.json").exists()  # a read writes nothing


def test_an_unknown_id_still_degrades_to_the_persisted_read(unrefreshed: Path) -> None:
    manifest = load_manifest(unrefreshed)
    refresh_all(manifest, [manifest.projects[0]])
    focused = compose_focused(manifest, "nowhere")
    assert [record.id for record in focused.records] == ["first"]
    assert "missing-state-file: second" in focused.drift.missing


def test_a_write_still_needs_a_state_file(unrefreshed: Path) -> None:
    with pytest.raises(ValueError, match="refresh it first"):
        write_editorial(load_manifest(unrefreshed), "first", "importance", 3)


def test_the_agent_work_state_answers_before_the_first_refresh(
    unrefreshed: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(mcp_server, "_manifest_override", unrefreshed)

    async def call() -> dict[str, Any]:
        async with create_connected_server_and_client_session(mcp_server.server) as session:
            result = await session.call_tool("work_state", {"work_id": "chosen"})
            assert not result.isError, result.content
            payload: dict[str, Any] = json.loads(getattr(result.content[0], "text", ""))
            return payload

    state = anyio.run(call)
    assert state["work"]["id"] == "chosen"
    assert state["work"]["state"]["stage"] == "dev"
