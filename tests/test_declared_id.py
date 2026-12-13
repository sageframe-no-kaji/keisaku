"""A manifest-declared id is the id's derived default, not a judgment.

A refresh records the id a manifest entry declares as the id's derived
default, so a changed declaration reaches the record at the next refresh,
the way a moved folder does, while an id a person judged in the state file
still beats it. State files written before declarations were recorded this
way carry an earlier declaration that reads like a judgment: a refresh
leaves such an id in place, the reads say so, and the refusal for the id
names the command that gives the project its declared id. The witnesses
run that whole path through the command line, and check that every other
judgment survives it.
"""

import json
from pathlib import Path
from typing import Any

from typer.testing import CliRunner

from conftest import make_project
from keisaku.cli import app
from keisaku.manifest import load_manifest
from keisaku.merge import merge_record
from keisaku.refresh import derive_record, refresh_all
from keisaku.statefile import write_state_file


def _manifest(base: Path, one: str, two: str) -> Path:
    path = base / "keisaku.yaml"
    path.write_text(
        f"version: 1\nprojects:\n  - path: one\n    id: {one}\n  - path: two\n    id: {two}\n",
        "utf-8",
    )
    return path


def _record(root: Path) -> dict[str, Any]:
    work: dict[str, Any] = json.loads((root / ".keisaku.json").read_text("utf-8"))["works"][0]
    return work


def _cli(path: Path, *args: str) -> tuple[int, str]:
    result = CliRunner().invoke(app, [*args, "--manifest", str(path)])
    return result.exit_code, result.output


def _set(path: Path, *args: str) -> tuple[int, str]:
    return _cli(path, "set", *args)


def test_a_changed_declaration_reaches_the_record_at_the_next_refresh(tmp_path: Path) -> None:
    """Both projects declare `shared` and are refreshed; then one is given
    another declared id: the documented way out of the collision."""
    for name in ("one", "two"):
        make_project(tmp_path, name)
    path = _manifest(tmp_path, "shared", "shared")
    assert _cli(path, "refresh")[0] == 0
    assert _set(path, "shared", "hero", "A line.")[0] == 1

    _manifest(tmp_path, "shared", "two-tool")
    assert _cli(path, "refresh")[0] == 0
    assert _record(tmp_path / "two")["id"] == "two-tool"
    assert _record(tmp_path / "two")["_keisaku"]["derived_defaults"]["id"] == "two-tool"
    assert _set(path, "shared", "hero", "One's line.")[0] == 0
    assert _set(path, "two-tool", "hero", "Two's line.")[0] == 0
    assert _record(tmp_path / "one")["hero"] == "One's line."
    assert _record(tmp_path / "two")["hero"] == "Two's line."

    _manifest(tmp_path, "shared", "two-next")
    assert _cli(path, "refresh")[0] == 0
    assert (_record(tmp_path / "two")["id"], _record(tmp_path / "two")["hero"]) == (
        "two-next",
        "Two's line.",
    )


def test_an_id_judgment_still_beats_the_declaration(tmp_path: Path) -> None:
    for name in ("one", "two"):
        make_project(tmp_path, name)
    path = _manifest(tmp_path, "first", "second")
    refresh_all(load_manifest(path))
    assert _set(path, "second", "id", "chosen")[0] == 0
    _manifest(tmp_path, "first", "declared")
    refresh_all(load_manifest(path))
    assert _record(tmp_path / "two")["id"] == "chosen"
    code, output = _set(path, "chosen", "id", "null")
    assert code == 0, output
    assert "id is now declared" in output
    refresh_all(load_manifest(path))
    assert _record(tmp_path / "two")["id"] == "declared"


def _written_before(root: Path, declared: str, **judgments: Any) -> None:
    """A state file as keisaku wrote one before it recorded declarations:
    the declared id seated as if judged, the folder's id recorded as the
    default."""
    record = merge_record({"id": declared}, derive_record(root))
    write_state_file(root / ".keisaku.json", [record.model_copy(update=judgments)])


def test_a_state_file_written_before_has_a_supported_way_out(tmp_path: Path) -> None:
    for name in ("one", "two"):
        make_project(tmp_path, name)
    _written_before(tmp_path / "one", "shared", importance=3, visibility="public")
    _written_before(tmp_path / "two", "shared", hero="Two's line.", visibility="public")
    path = _manifest(tmp_path, "shared", "shared")
    code, output = _set(path, "shared", "importance", "5")
    assert code == 1
    assert "more than one project" in output

    # The documented step: give one registration another declared id.
    _manifest(tmp_path, "shared", "two-tool")
    assert _cli(path, "refresh")[0] == 0
    # The older file keeps the id, which might be someone's judgment; the
    # reads say so, and both ids say what to run.
    assert _record(tmp_path / "two")["id"] == "shared"
    code, output = _cli(path, "status")
    assert "declared-id-not-carried" in output
    remedy = f"keisaku set shared id null --path {tmp_path / 'two'}"
    code, output = _set(path, "shared", "importance", "5")
    assert code == 1
    assert "--path" in output
    code, output = _set(path, "two-tool", "importance", "5")
    assert code == 1
    assert "keisaku set shared id null --path" in " ".join(output.split())

    # Run it.
    code, output = _cli(path, *remedy.removeprefix("keisaku ").split())
    assert code == 0, output
    assert "id is now two-tool" in output
    assert _set(path, "shared", "importance", "5")[0] == 0
    assert _set(path, "two-tool", "importance", "6")[0] == 0
    one, two = _record(tmp_path / "one"), _record(tmp_path / "two")
    assert (one["id"], one["importance"], one["visibility"]) == ("shared", 5, "public")
    assert (two["id"], two["importance"], two["hero"], two["visibility"]) == (
        "two-tool",
        6,
        "Two's line.",
        "public",
    )

    # Uniqueness is restored for good: the feed carries both, the reads
    # flag nothing, and the next declaration change follows.
    code, output = _cli(path, "aggregate")
    assert code == 0, output
    feed = json.loads((tmp_path / "aggregate" / "public.json").read_text("utf-8"))
    assert sorted(work["id"] for work in feed["works"]) == ["shared", "two-tool"]
    assert "declared-id-not-carried" not in _cli(path, "status")[1]
    _manifest(tmp_path, "shared", "two-next")
    assert _cli(path, "refresh")[0] == 0
    assert _record(tmp_path / "two")["id"] == "two-next"


def test_a_state_file_written_before_with_its_declaration_unchanged_heals(tmp_path: Path) -> None:
    make_project(tmp_path, "one")
    make_project(tmp_path, "two")
    _written_before(tmp_path / "two", "two-tool", hero="Two's line.")
    path = _manifest(tmp_path, "first", "two-tool")
    assert _cli(path, "refresh")[0] == 0
    two = _record(tmp_path / "two")
    assert (two["id"], two["_keisaku"]["derived_defaults"]["id"], two["hero"]) == (
        "two-tool",
        "two-tool",
        "Two's line.",
    )
    _manifest(tmp_path, "first", "two-next")
    assert _cli(path, "refresh")[0] == 0
    assert _record(tmp_path / "two")["id"] == "two-next"
