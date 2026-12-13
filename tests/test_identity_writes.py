"""A write that names a project by id takes effect only when exactly one
registered project answers to the id, judged against the manifest as it is
on disk when the write happens.

The check lives inside the writers, under their locks: the manifest editor
(family membership, a family's lead, a companion's target, a new
registration's id) judges it against the document it is about to replace,
and the state-file writer reloads the manifest under the manifest's lock
before it resolves the id. A caller holding an older manifest, or passing
its own list of ids, cannot skip it. Taking an id out of a family's roster
is the one cleanup allowed whatever answers to the id: it names the roster
entry as written, never a project, and attributes nothing.
"""

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from conftest import make_project, snapshot
from dashboard_kit import client
from keisaku import manifest_edit as me
from keisaku.cli import app
from keisaku.editorial import write_editorial
from keisaku.manifest import load_manifest
from keisaku.refresh import refresh_all

FAMILY = "families:\n  - id: grove\n    name: Grove\n    members: [{members}]\n"


def _manifest(base: Path, projects: str, members: str = "") -> Path:
    path = base / "keisaku.yaml"
    path.write_text("version: 1\nprojects:\n" + projects + FAMILY.format(members=members), "utf-8")
    return path


@pytest.fixture
def shared(tmp_path: Path) -> Path:
    """Two invented projects that both declare the id `shared`, never
    refreshed, beside a third, `solo`, that is refreshed."""
    for name in ("one", "two", "solo"):
        make_project(tmp_path, name)
    path = _manifest(
        tmp_path,
        "  - path: one\n    id: shared\n  - path: two\n    id: shared\n  - path: solo\n",
    )
    refresh_all(load_manifest(path), [load_manifest(path).projects[2]])
    return path


def test_the_families_screen_refuses_an_ambiguous_member(shared: Path) -> None:
    before = shared.read_bytes()
    with client(shared) as browser:
        response = browser.post("/families/grove/members", data={"work_id": "shared"})
    assert response.status_code == 422
    assert "more than one project" in response.text
    assert shared.read_bytes() == before

    with client(shared) as browser:
        response = browser.post("/families/grove/members", data={"work_id": "solo"})
    assert response.status_code == 200
    assert load_manifest(shared).families[0].members == ["solo"]


def test_the_families_screen_refuses_an_ambiguous_lead(tmp_path: Path) -> None:
    for name in ("one", "two"):
        make_project(tmp_path, name)
    path = _manifest(
        tmp_path, "  - path: one\n    id: shared\n  - path: two\n    id: shared\n", "shared"
    )
    before = path.read_bytes()
    with client(path) as browser:
        response = browser.post("/families/grove/lead", data={"lead": "shared"})
    assert response.status_code == 422
    assert "more than one project" in response.text
    assert path.read_bytes() == before


def test_an_ambiguous_id_already_in_a_roster_can_be_taken_out(tmp_path: Path) -> None:
    for name in ("one", "two"):
        make_project(tmp_path, name)
    path = _manifest(
        tmp_path, "  - path: one\n    id: shared\n  - path: two\n    id: shared\n", "shared, gone"
    )
    with client(path) as browser:
        assert browser.post("/families/grove/remove", data={"work_id": "shared"}).status_code == 200
        assert browser.post("/families/grove/remove", data={"work_id": "gone"}).status_code == 200
    assert load_manifest(path).families[0].members == []


@pytest.mark.parametrize(
    ("edit", "message"),
    [
        (lambda p: me.add_member(p, "grove", "shared"), "more than one project"),
        (lambda p: me.add_member(p, "grove", "nobody"), "not a project"),
        (lambda p: me.set_companion(p, "solo", "shared", "demo"), "more than one project"),
        (lambda p: me.set_companion(p, "solo", "nobody", "demo"), "not a project"),
        (lambda p: me.add_project(p, "elsewhere", project_id="shared"), "already registers"),
        (lambda p: me.add_project(p, "elsewhere", project_id="solo"), "already registers"),
        (lambda p: me.add_project(p, "copy/solo"), "already answers"),
    ],
    ids=[
        "member-ambiguous",
        "member-unknown",
        "companion-target-ambiguous",
        "companion-target-unknown",
        "registration-declares-a-shared-id",
        "registration-declares-a-taken-id",
        "registration-folder-name-taken",
    ],
)
def test_every_manifest_editor_judges_the_id_itself(shared: Path, edit, message: str) -> None:  # type: ignore[no-untyped-def]  # parametrized callables
    make_project(shared.parent, "elsewhere")
    make_project(shared.parent / "copy", "solo")
    before = snapshot(shared.parent)
    with pytest.raises(me.ManifestEditError, match=message):
        edit(shared)
    assert snapshot(shared.parent) == before


def test_a_lead_is_judged_against_the_file_it_edits(tmp_path: Path) -> None:
    """The roster names `solo` when only one project answers; a second
    registration of the id is then written into the file by hand. Naming
    the lead from a manifest read before that edit is still refused."""
    for name in ("solo", "twin"):
        make_project(tmp_path, name)
    path = _manifest(tmp_path, "  - path: solo\n", "solo")
    stale = load_manifest(path)
    assert stale.families[0].members == ["solo"]
    path.write_text(
        path.read_text("utf-8").replace(
            "  - path: solo\n", "  - path: solo\n  - path: twin\n    id: solo\n"
        ),
        "utf-8",
    )
    before = path.read_bytes()
    with pytest.raises(me.ManifestEditError, match="more than one project"):
        me.set_lead(path, "grove", "solo")
    assert path.read_bytes() == before


def test_a_judgment_is_judged_against_the_manifest_on_disk(tmp_path: Path) -> None:
    """A writer handed a manifest read before a second registration of the
    id was added still refuses: it reads the manifest again under its lock."""
    for name in ("solo", "twin"):
        make_project(tmp_path, name)
    path = _manifest(tmp_path, "  - path: solo\n")
    refresh_all(load_manifest(path))
    stale = load_manifest(path)
    path.write_text(
        path.read_text("utf-8").replace(
            "  - path: solo\n", "  - path: solo\n  - path: twin\n    id: solo\n"
        ),
        "utf-8",
    )
    before = snapshot(tmp_path)
    with pytest.raises(ValueError, match="more than one project"):
        write_editorial(stale, "solo", "importance", 7)
    assert snapshot(tmp_path) == before


def test_an_id_judgment_that_another_project_answers_to_is_refused(tmp_path: Path) -> None:
    for name in ("first", "second"):
        make_project(tmp_path, name)
    path = _manifest(tmp_path, "  - path: first\n  - path: second\n")
    refresh_all(load_manifest(path))
    before = snapshot(tmp_path)
    result = CliRunner().invoke(app, ["set", "first", "id", "second", "--manifest", str(path)])
    assert result.exit_code == 1
    assert "already answers" in result.output
    assert snapshot(tmp_path) == before
    result = CliRunner().invoke(app, ["set", "first", "id", "third", "--manifest", str(path)])
    assert result.exit_code == 0, result.output
    assert json.loads((tmp_path / "first" / ".keisaku.json").read_text())["works"][0]["id"] == (
        "third"
    )


def test_the_command_line_refuses_a_registration_that_would_share_an_id(tmp_path: Path) -> None:
    make_project(tmp_path, "solo")
    make_project(tmp_path / "copy", "solo")
    path = _manifest(tmp_path, "  - path: solo\n")
    before = path.read_bytes()
    result = CliRunner().invoke(
        app, ["add", str(tmp_path / "copy" / "solo"), "--manifest", str(path)]
    )
    assert result.exit_code == 1
    assert "--id" in result.output
    assert path.read_bytes() == before
    result = CliRunner().invoke(
        app, ["add", str(tmp_path / "copy" / "solo"), "--id", "solo-copy", "--manifest", str(path)]
    )
    assert result.exit_code == 0, result.output


def test_a_collision_an_id_judgment_made_is_undone_by_naming_the_folder(tmp_path: Path) -> None:
    """`first`'s state file was given `second`'s id by hand. Naming the id
    alone is refused; naming the folder as well withdraws the judgment, and
    every other judgment in the file stays."""
    for name in ("first", "second"):
        make_project(tmp_path, name)
    path = _manifest(tmp_path, "  - path: first\n  - path: second\n")
    refresh_all(load_manifest(path))
    state = tmp_path / "first" / ".keisaku.json"
    envelope = json.loads(state.read_text("utf-8"))
    envelope["works"][0].update(id="second", importance=3)
    state.write_text(json.dumps(envelope, indent=2) + "\n", "utf-8")
    runner = CliRunner()

    result = runner.invoke(app, ["set", "second", "hero", "A line.", "--manifest", str(path)])
    assert result.exit_code == 1
    assert "keisaku set second id null --path" in " ".join(result.output.split())

    result = runner.invoke(
        app,
        ["set", "second", "id", "null", "--path", str(tmp_path / "first"), "--manifest", str(path)],
    )
    assert result.exit_code == 0, result.output
    assert "id is now first" in result.output
    work = json.loads(state.read_text("utf-8"))["works"][0]
    assert (work["id"], work["importance"]) == ("first", 3)
    result = runner.invoke(app, ["set", "second", "hero", "A line.", "--manifest", str(path)])
    assert result.exit_code == 0, result.output

    result = runner.invoke(
        app, ["set", "second", "hero", "x", "--path", str(tmp_path), "--manifest", str(path)]
    )
    assert result.exit_code == 1
    assert "no state file in" in result.output
