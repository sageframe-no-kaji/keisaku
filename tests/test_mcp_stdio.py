"""The agent face over a real stdio session: `keisaku mcp` as its own
process, driven by the MCP client the way an agent host drives it.

After a write, the reply is built from the record the write produced: a
write that changes the project's id answers with the project under its new
id, and a withdrawal answers with the id it falls back to. A caller that
reads the status of a reply can trust it: an error means nothing was
written, success means the reply describes what is on disk.
"""

import json
import sys
from pathlib import Path
from typing import Any

import anyio
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from conftest import make_project
from keisaku.manifest import load_manifest
from keisaku.refresh import refresh_all


def _on_disk(root: Path) -> dict[str, Any]:
    work: dict[str, Any] = json.loads((root / ".keisaku.json").read_text("utf-8"))["works"][0]
    return work


def test_a_session_of_writes_answers_from_what_was_written(tmp_path: Path) -> None:
    alder = make_project(tmp_path, "alder")
    make_project(tmp_path, "birch")
    path = tmp_path / "keisaku.yaml"
    path.write_text("version: 1\nprojects:\n  - path: alder\n  - path: birch\n", "utf-8")
    refresh_all(load_manifest(path))
    server = StdioServerParameters(
        command=sys.executable,
        args=["-m", "keisaku.cli", "mcp", "--manifest", str(path)],
        cwd=str(tmp_path),
    )

    async def session_of_writes() -> list[tuple[bool, Any]]:
        replies: list[tuple[bool, Any]] = []
        with anyio.fail_after(60):
            await _run(replies)
        return replies

    async def _run(replies: list[tuple[bool, Any]]) -> None:
        async with stdio_client(server) as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            for work_id, field, value in (
                ("alder", "importance", 4),
                ("alder", "id", "alder-next"),
                ("alder-next", "id", None),
                ("alder", "hero", "Still here."),
            ):
                result = await session.call_tool(
                    "set_editorial", {"work_id": work_id, "field": field, "value": value}
                )
                text = getattr(result.content[0], "text", "")
                replies.append((bool(result.isError), text))

    replies = anyio.run(session_of_writes)

    assert [error for error, _ in replies] == [False, False, False, False], replies
    ids = [json.loads(text)["work"]["id"] for _, text in replies]
    assert ids == ["alder", "alder-next", "alder", "alder"]
    second = json.loads(replies[1][1])
    assert second["work"]["importance"] == 4
    assert _on_disk(alder)["id"] == "alder"
    assert (_on_disk(alder)["importance"], _on_disk(alder)["hero"]) == (4, "Still here.")
