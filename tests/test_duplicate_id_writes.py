"""A write addressed by id when the id has more than one home.

Two records can carry one id: two folders whose ids collide, or one state
file holding two records with the same id. A write names only the id, so it
cannot tell which home was meant. Every writer refuses before touching any
file, and every file is byte-for-byte what it was.
"""

import json
from pathlib import Path

import anyio
import pytest
from mcp.shared.memory import create_connected_server_and_client_session
from typer.testing import CliRunner

from conftest import make_project, write_state
from keisaku import manifest_edit as me
from keisaku import mcp_server
from keisaku.cli import app
from keisaku.editorial import write_editorial
from keisaku.manifest import load_manifest
from keisaku.refresh import refresh_all


def _state_bytes(*roots: Path) -> list[bytes]:
    return [(root / ".keisaku.json").read_bytes() for root in roots]


@pytest.fixture
def colliding(tmp_path: Path) -> Path:
    """Two refreshed projects, `first` then `second`, after `first`'s state
    file was given the id `second` by hand. The writers refuse to make such
    a collision, so only a hand edit, or a registration added outside
    keisaku, can."""
    for name in ("first", "second"):
        make_project(tmp_path, name)
    path = tmp_path / "keisaku.yaml"
    path.write_text(
        "version: 1\nprojects:\n  - path: first\n  - path: second\n"
        "  - path: site\n    companion_of: second\n    role: sales\n",
        "utf-8",
    )
    make_project(tmp_path, "site")
    manifest = load_manifest(path)
    refresh_all(manifest)
    state = tmp_path / "first" / ".keisaku.json"
    envelope = json.loads(state.read_text("utf-8"))
    envelope["works"][0]["id"] = "second"
    state.write_text(json.dumps(envelope, indent=2) + "\n", "utf-8")
    return path


def test_an_id_carried_by_two_folders_refuses_a_judgment(colliding: Path) -> None:
    roots = (colliding.parent / "first", colliding.parent / "second")
    before = _state_bytes(*roots)
    with pytest.raises(ValueError, match=r"second.*more than one project"):
        write_editorial(load_manifest(colliding), "second", "importance", 7)
    assert _state_bytes(*roots) == before


def test_an_id_carried_by_two_folders_refuses_a_tag_judgment(colliding: Path) -> None:
    roots = (colliding.parent / "first", colliding.parent / "second")
    before = _state_bytes(*roots)
    with pytest.raises(ValueError, match="more than one project"):
        write_editorial(load_manifest(colliding), "second", "types", ["tool"])
    assert _state_bytes(*roots) == before


def test_an_id_carried_by_two_folders_refuses_a_companion_edit(colliding: Path) -> None:
    # The companion keys live on the manifest entry the id finds.
    before = colliding.read_bytes()
    with pytest.raises(me.ManifestEditError, match="more than one project"):
        me.set_companion(colliding, "second", "first", "demo")
    assert colliding.read_bytes() == before


def test_two_records_with_one_id_in_one_file_refuse_a_judgment(tmp_path: Path) -> None:
    root = make_project(tmp_path, "pair")
    state = write_state(root, {"id": "pair", "name": "One"}, {"id": "pair", "name": "Two"})
    path = tmp_path / "keisaku.yaml"
    path.write_text("version: 1\nprojects:\n  - path: pair\n", "utf-8")
    before = state.read_bytes()
    with pytest.raises(ValueError, match="expected one record for 'pair'; found 2"):
        write_editorial(load_manifest(path), "pair", "importance", 7)
    assert state.read_bytes() == before


def test_a_distinct_id_still_writes_to_its_one_home(colliding: Path) -> None:
    roots = (colliding.parent / "first", colliding.parent / "second")
    write_editorial(load_manifest(colliding), "site", "importance", 4)
    assert (colliding.parent / "site" / ".keisaku.json").read_text("utf-8").count(
        '"importance": 4'
    ) == 1
    # Once the collision is resolved in the file that caused it, the write
    # lands where it was meant.
    state = roots[0] / ".keisaku.json"
    state.write_text(state.read_text("utf-8").replace('"id": "second"', '"id": "first"'), "utf-8")
    write_editorial(load_manifest(colliding), "second", "importance", 7)
    first, second = (root / ".keisaku.json" for root in roots)
    assert '"importance"' not in first.read_text("utf-8")
    assert '"importance": 7' in second.read_text("utf-8")


def test_the_command_line_refuses_an_ambiguous_id(colliding: Path) -> None:
    roots = (colliding.parent / "first", colliding.parent / "second")
    before = _state_bytes(*roots)
    result = CliRunner().invoke(
        app, ["set", "second", "importance", "7", "--manifest", str(colliding)]
    )
    assert result.exit_code == 1
    assert "more than one project" in result.stderr
    assert _state_bytes(*roots) == before


def test_the_agent_tool_refuses_an_ambiguous_id(
    colliding: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    roots = (colliding.parent / "first", colliding.parent / "second")
    before = _state_bytes(*roots)
    monkeypatch.setattr(mcp_server, "_manifest_override", colliding)

    async def call() -> tuple[bool, str]:
        async with create_connected_server_and_client_session(mcp_server.server) as session:
            result = await session.call_tool(
                "set_editorial", {"work_id": "second", "field": "importance", "value": 7}
            )
            text = " ".join(getattr(item, "text", "") for item in result.content)
            return result.isError, text

    is_error, text = anyio.run(call)
    assert is_error and "more than one project" in text
    assert _state_bytes(*roots) == before
