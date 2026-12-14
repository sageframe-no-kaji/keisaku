"""Ids across a change that a refresh has not caught up with yet.

A project registered at `alder` declares `cedar` and is refreshed; then its
declaration changes to `elm`. Until the next refresh its state file still
carries `cedar` while every live read already calls it `elm`, so it
answers to both. Through that window:

- a write by id lands only where the file and the live read agree on the
  id; a write by either spelling is refused, before anything is written,
  with the instruction to refresh, on every face, and the next write after
  the refresh lands and answers under the id that is on disk;
- stop-tracking checks what depends on the registration under every id it
  answers to, so a family, a companion or a relationship naming it by its
  other spelling still stops the removal;
- a proposed registration, or a change of id, is judged by every id it
  will answer to once saved, the live one included, and refused when one
  of them is already another project's.
"""

import json
import sys
from pathlib import Path
from typing import Any

import anyio
import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from typer.testing import CliRunner

from conftest import make_project, snapshot, write_state
from dashboard_kit import client
from keisaku.cli import app
from keisaku.live import shared_ids
from keisaku.manifest import load_manifest
from keisaku.refresh import refresh_all


def _manifest(base: Path, alder_id: str | None, extra: str = "") -> Path:
    path = base / "keisaku.yaml"
    declared = f"    id: {alder_id}\n" if alder_id else ""
    path.write_text(
        f"version: 1\nprojects:\n  - path: alder\n{declared}  - path: birch\n{extra}", "utf-8"
    )
    return path


@pytest.fixture
def renamed(tmp_path: Path) -> Path:
    """`alder` refreshed as `cedar`, then declared `elm`; `birch` beside it."""
    make_project(tmp_path, "alder")
    make_project(tmp_path, "birch")
    path = _manifest(tmp_path, "cedar")
    refresh_all(load_manifest(path))
    _manifest(tmp_path, "elm")
    return path


def _record(root: Path) -> dict[str, Any]:
    work: dict[str, Any] = json.loads((root / ".keisaku.json").read_text("utf-8"))["works"][0]
    return work


def _stdio(path: Path, calls: list[tuple[str, str, Any]]) -> list[tuple[bool, str]]:
    server = StdioServerParameters(
        command=sys.executable, args=["-m", "keisaku.cli", "mcp", "--manifest", str(path)]
    )
    replies: list[tuple[bool, str]] = []

    async def run() -> None:
        with anyio.fail_after(60):
            async with stdio_client(server) as (read, write), ClientSession(read, write) as s:
                await s.initialize()
                for work_id, field, value in calls:
                    result = await s.call_tool(
                        "set_editorial", {"work_id": work_id, "field": field, "value": value}
                    )
                    replies.append((bool(result.isError), getattr(result.content[0], "text", "")))

    anyio.run(run)
    return replies


@pytest.mark.parametrize("declared", ["elm", None], ids=["renamed", "declaration-removed"])
def test_a_write_in_the_window_is_refused_on_every_face(
    tmp_path: Path, declared: str | None
) -> None:
    make_project(tmp_path, "alder")
    make_project(tmp_path, "birch")
    path = _manifest(tmp_path, "cedar")
    refresh_all(load_manifest(path))
    _manifest(tmp_path, declared)
    live_id = declared or "alder"
    before = snapshot(tmp_path)

    replies = _stdio(path, [("cedar", "importance", 4), (live_id, "importance", 4)])
    assert [error for error, _ in replies] == [True, True]
    assert "keisaku refresh" in replies[0][1]
    result = CliRunner().invoke(app, ["set", "cedar", "importance", "4", "--manifest", str(path)])
    assert result.exit_code == 1
    assert "keisaku refresh" in result.output
    with client(path) as browser:
        response = browser.post(
            "/work/cedar/judge", data={"field": "importance", "importance": "4"}
        )
        assert response.status_code in (404, 422)
    assert snapshot(tmp_path) == before

    refresh_all(load_manifest(path))
    replies = _stdio(path, [(live_id, "importance", 4), (live_id, "hero", "After.")])
    assert [error for error, _ in replies] == [False, False]
    assert [json.loads(text)["work"]["id"] for _, text in replies] == [live_id, live_id]
    record = _record(tmp_path / "alder")
    assert (record["id"], record["importance"], record["hero"]) == (live_id, 4, "After.")


DEPENDANTS = {
    "family": "families:\n  - id: grove\n    name: Grove\n    members: [elm]\n",
    "companion": "",
    "relationship": "",
}


@pytest.mark.parametrize("dependant", list(DEPENDANTS))
def test_stop_tracking_checks_every_id_the_registration_answers_to(
    renamed: Path, dependant: str
) -> None:
    base = renamed.parent
    if dependant == "family":
        _manifest(base, "elm", DEPENDANTS["family"])
    elif dependant == "companion":
        make_project(base, "site")
        _manifest(base, "elm", "  - path: site\n    companion_of: elm\n    role: sales\n")
        refresh_all(load_manifest(renamed), [load_manifest(renamed).projects[2]])
    else:
        record = _record(base / "birch")
        record["relationships"] = [{"target": "elm", "type": "validates"}]
        write_state(base / "birch", record)
    before = renamed.read_bytes()
    with client(renamed) as browser:
        page = browser.get("/work/cedar/stop-tracking")
        assert page.status_code == 409, page.text
    assert renamed.read_bytes() == before
    assert [str(entry.path) for entry in load_manifest(renamed).projects][:2] == [
        "alder",
        "birch",
    ]


def test_a_read_only_registration_is_judged_as_read_only(tmp_path: Path) -> None:
    """`birch`'s state file holds an id judgment, `other`, that a read-only
    registration ignores: registered read-only, it answers to `birch`,
    which `alder` already declares. And an id of its own is accepted even
    though the ignored judgment would collide."""
    make_project(tmp_path, "alder")
    make_project(tmp_path, "birch")
    path = _manifest(tmp_path, None)
    refresh_all(load_manifest(path))
    record = _record(tmp_path / "birch")
    record["id"] = "other"
    write_state(tmp_path / "birch", record)
    path.write_text("version: 1\nprojects:\n  - path: alder\n    id: birch\n", "utf-8")
    before = path.read_bytes()
    runner = CliRunner()
    result = runner.invoke(
        app, ["add", str(tmp_path / "birch"), "--read-only", "--manifest", str(path)]
    )
    assert result.exit_code == 1
    assert path.read_bytes() == before
    result = runner.invoke(
        app,
        [
            "add",
            str(tmp_path / "birch"),
            "--read-only",
            "--id",
            "birch-ro",
            "--manifest",
            str(path),
        ],
    )
    assert result.exit_code == 0, result.output
    assert shared_ids(load_manifest(path)) == frozenset()


def test_an_id_change_is_judged_by_the_id_it_will_answer_to_live(tmp_path: Path) -> None:
    make_project(tmp_path, "alder")
    make_project(tmp_path, "birch")
    path = _manifest(tmp_path, "cedar")
    refresh_all(load_manifest(path))
    runner = CliRunner()
    assert (
        runner.invoke(app, ["set", "cedar", "id", "chosen", "--manifest", str(path)]).exit_code == 0
    )
    path.write_text(path.read_text("utf-8").replace("id: cedar", "id: birch"), "utf-8")
    assert shared_ids(load_manifest(path)) == frozenset()
    before = snapshot(tmp_path)
    # `cedar` is the record's recorded default, so once written it reads as
    # derived and the live read gives the project `birch`, birch's own id.
    result = runner.invoke(app, ["set", "chosen", "id", "cedar", "--manifest", str(path)])
    assert result.exit_code == 1
    assert "birch" in result.output
    assert snapshot(tmp_path) == before
    assert runner.invoke(app, ["set", "birch", "hero", "x", "--manifest", str(path)]).exit_code == 0
