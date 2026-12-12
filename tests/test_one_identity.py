"""An id answers to the same projects for every read and every write.

A registered project answers to an id by any of these routes: a record in
its state file carries it; the live read, which merges a fresh derivation
over that file, gives it that id; or, with no readable record (never
refreshed, a state file that cannot be read, a read-only project, a folder
that is gone or cannot be read), its registration gives it that id. The
focused read, the dashboard's marks, stop-tracking, and every write by id
use one function to find the projects that answer, so they cannot
disagree: where two projects answer, the read shows both and every write
refuses, leaving every file byte-for-byte as it was.
"""

import json
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import anyio
import pytest
from mcp.shared.memory import create_connected_server_and_client_session
from typer.testing import CliRunner

from conftest import make_project, snapshot, write_state
from dashboard_kit import client
from keisaku import manifest_edit as me
from keisaku import mcp_server
from keisaku.cli import app
from keisaku.editorial import write_editorial, write_tags
from keisaku.live import answering_entries, compose_focused, compose_live, home_entry
from keisaku.manifest import load_manifest
from keisaku.refresh import refresh_all
from keisaku.tracking import stop_target

Setup = Callable[[Path], None]


def _manifest(base: Path, *entries: str) -> Path:
    path = base / "keisaku.yaml"
    path.write_text("version: 1\nprojects:\n" + "".join(entries), "utf-8")
    return path


def _declared_on_an_unrefreshed_project(base: Path) -> None:
    """`second` declares the id `first` and has never been refreshed."""
    make_project(base, "first")
    make_project(base, "second")
    path = _manifest(base, "  - path: first\n", "  - path: second\n    id: first\n")
    refresh_all(load_manifest(path), [load_manifest(path).projects[0]])


def _one_folder_name_twice(base: Path) -> None:
    """Two folders named `first` in different places; one refreshed."""
    make_project(base, "first")
    make_project(base / "elsewhere", "first")
    path = _manifest(base, "  - path: first\n", "  - path: elsewhere/first\n")
    refresh_all(load_manifest(path), [load_manifest(path).projects[0]])


def _live_id_differs_from_the_file(base: Path) -> None:
    """`second`'s file still carries the id it had before its manifest
    entry declared `first`; the live read gives it `first`."""
    make_project(base, "first")
    make_project(base, "second")
    path = _manifest(base, "  - path: first\n", "  - path: second\n")
    refresh_all(load_manifest(path))
    _manifest(base, "  - path: first\n", "  - path: second\n    id: first\n")


def _unreadable_state_file(base: Path) -> None:
    """`second` declares `first` and its state file cannot be read."""
    _declared_on_an_unrefreshed_project(base)
    (base / "second" / ".keisaku.json").write_text("[]\n", "utf-8")


def _a_folder_that_is_gone(base: Path) -> None:
    """`second` declares `first` and its folder is gone."""
    _declared_on_an_unrefreshed_project(base)
    shutil.rmtree(base / "second")


def _a_read_only_project(base: Path) -> None:
    make_project(base, "first")
    make_project(base, "second")
    path = _manifest(
        base, "  - path: first\n", "  - path: second\n    id: first\n    read_only: true\n"
    )
    refresh_all(load_manifest(path))


COLLISIONS: dict[str, Setup] = {
    "declared-on-an-unrefreshed-project": _declared_on_an_unrefreshed_project,
    "one-folder-name-twice": _one_folder_name_twice,
    "live-id-differs-from-the-file": _live_id_differs_from_the_file,
    "unreadable-state-file": _unreadable_state_file,
    "a-folder-that-is-gone": _a_folder_that_is_gone,
    "a-read-only-project": _a_read_only_project,
}


@pytest.fixture(params=list(COLLISIONS))
def collision(request: pytest.FixtureRequest, tmp_path: Path) -> Path:
    COLLISIONS[request.param](tmp_path)
    return tmp_path / "keisaku.yaml"


def _everything(path: Path) -> dict[str, bytes]:
    return snapshot(path.parent)


def test_both_projects_answer(collision: Path) -> None:
    manifest = load_manifest(collision)
    assert len(answering_entries(manifest, "first")) == 2
    with pytest.raises(ValueError, match="more than one project"):
        home_entry(manifest, "first")


def test_the_focused_read_and_the_full_read_agree(collision: Path) -> None:
    manifest = load_manifest(collision)
    live = sorted(r.id for r in compose_live(manifest).records if r.id == "first")
    focused = sorted(r.id for r in compose_focused(manifest, "first").records if r.id == "first")
    assert focused == live


def test_every_write_by_the_id_refuses_and_writes_nothing(collision: Path) -> None:
    before = _everything(collision)
    manifest = load_manifest(collision)
    writes: list[Callable[[], Any]] = [
        lambda: write_editorial(manifest, "first", "importance", 7),
        lambda: write_editorial(manifest, "first", "name", None),
        lambda: write_tags(manifest, "first", types=["tool"]),
        lambda: me.set_companion(collision, "first", "family:lamps", "sales"),
        lambda: stop_target(manifest, "first"),
    ]
    for write in writes:
        with pytest.raises(
            ValueError, match=r"more than one project|Several entries|multiple or unreadable"
        ):
            write()
        assert _everything(collision) == before


def test_the_faces_refuse_and_write_nothing(
    collision: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = _everything(collision)
    result = CliRunner().invoke(
        app, ["set", "first", "importance", "7", "--manifest", str(collision)]
    )
    assert result.exit_code != 0
    monkeypatch.setattr(mcp_server, "_manifest_override", collision)

    async def agent() -> bool:
        async with create_connected_server_and_client_session(mcp_server.server) as session:
            answer = await session.call_tool(
                "set_editorial", {"work_id": "first", "field": "importance", "value": 7}
            )
            return bool(answer.isError) or "more than one" in json.dumps(
                [getattr(c, "text", "") for c in answer.content]
            )

    assert anyio.run(agent)
    dashboard = client(collision)
    dashboard.post("/work/first/judge", data={"field": "importance", "importance": "7"})
    dashboard.post("/desk/first/edit", data={"field": "importance", "value": "7"})
    dashboard.post("/work/first/classification", data={"types": ["tool"]})
    assert _everything(collision) == before


# ── controls: one project answering is written as before ────────────────────


def test_an_unrefreshed_project_with_its_own_id_is_found_and_not_written(tmp_path: Path) -> None:
    make_project(tmp_path, "first")
    path = _manifest(tmp_path, "  - path: first\n")
    manifest = load_manifest(path)
    assert [e.path for e in answering_entries(manifest, "first")] == [Path("first")]
    assert home_entry(manifest, "first") is None  # a write needs a state file
    with pytest.raises(ValueError, match="refresh it first"):
        write_editorial(manifest, "first", "importance", 7)


def test_one_answering_project_is_written(tmp_path: Path) -> None:
    make_project(tmp_path, "first")
    make_project(tmp_path, "second")
    path = _manifest(tmp_path, "  - path: first\n", "  - path: second\n")
    refresh_all(load_manifest(path))
    write_editorial(load_manifest(path), "first", "importance", 7)
    on_disk = json.loads((tmp_path / "first" / ".keisaku.json").read_text())
    assert on_disk["works"][0]["importance"] == 7


def test_a_project_registered_as_its_own_folder_answers_to_the_folders_id(
    tmp_path: Path,
) -> None:
    """`path: .` names the manifest's own folder; the pending row, the live
    read and a write all call it by that folder's id."""
    root = make_project(tmp_path, "lamp")
    path = root / "keisaku.yaml"
    path.write_text("version: 1\nprojects:\n  - path: .\n", "utf-8")
    manifest = load_manifest(path)
    (entry,) = manifest.projects
    assert entry.registered_id() == "lamp"
    assert [r.id for r in compose_live(manifest).records] == ["lamp"]
    write_state(root, {"id": "lamp", "name": "Lamp"})
    write_editorial(load_manifest(path), "lamp", "importance", 3)
