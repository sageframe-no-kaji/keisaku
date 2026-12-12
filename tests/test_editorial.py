"""The editorial write path: one way a judgment reaches a state file, with the
ownership map as the permission model and the manifest's rules on top."""

from pathlib import Path
from typing import Any

import pytest

from conftest import make_project, snapshot, write_state
from keisaku.aggregate import DriftReport, load_overlaid_records
from keisaku.editorial import write_editorial, write_tags
from keisaku.live import live_records
from keisaku.manifest import KeisakuManifest, load_manifest
from keisaku.refresh import refresh_all, run_refresh
from keisaku.statefile import read_state_file


def _manifest(tmp_path: Path, entry_keys: str = "", extra: str = "") -> KeisakuManifest:
    """A manifest over one project, `alpha`, with a state file."""
    root = make_project(tmp_path, "alpha")
    write_state(root, {"id": "alpha", "name": "Alpha"})
    path = tmp_path / "keisaku.yaml"
    path.write_text(f"version: 1\nprojects:\n  - path: alpha\n{entry_keys}{extra}", "utf-8")
    return load_manifest(path)


def _work(tmp_path: Path, name: str = "alpha") -> dict[str, Any]:
    work: dict[str, Any] = (read_state_file(tmp_path / name / ".keisaku.json") or {})["works"][0]
    return work


def _bytes(tmp_path: Path) -> bytes:
    return (tmp_path / "alpha" / ".keisaku.json").read_bytes()


# ── the ownership map ────────────────────────────────────────────────────────


def test_an_editorial_write_persists(tmp_path: Path) -> None:
    manifest = _manifest(tmp_path)
    write_editorial(manifest, "alpha", "importance", 7)
    assert _work(tmp_path)["importance"] == 7


@pytest.mark.parametrize("field", ["repo", "blocked", "state", "family", "status_bucket"])
def test_a_derived_field_is_refused(tmp_path: Path, field: str) -> None:
    manifest = _manifest(tmp_path)
    before = _bytes(tmp_path)
    with pytest.raises(ValueError, match=f"'{field}' is derived"):
        write_editorial(manifest, "alpha", field, "x")
    assert _bytes(tmp_path) == before


def test_override_fields_take_judgments(tmp_path: Path) -> None:
    manifest = _manifest(tmp_path)
    write_editorial(manifest, "alpha", "in_production", False)
    write_editorial(manifest, "alpha", "headline", "ship the lamp")
    work = _work(tmp_path)
    assert work["in_production"] is False and work["headline"] == "ship the lamp"


def test_a_withdrawal_removes_the_key(tmp_path: Path) -> None:
    manifest = _manifest(tmp_path)
    write_editorial(manifest, "alpha", "importance", 7)
    write_editorial(manifest, "alpha", "extra", {"accent": "amber"})
    assert _work(tmp_path)["extra"] == {"accent": "amber"}
    write_editorial(manifest, "alpha", "importance", None)
    write_editorial(manifest, "alpha", "extra", {})
    assert "importance" not in _work(tmp_path) and "extra" not in _work(tmp_path)


def test_an_invalid_value_is_refused_and_nothing_lands(tmp_path: Path) -> None:
    manifest = _manifest(tmp_path)
    before = _bytes(tmp_path)
    with pytest.raises(ValueError, match="invalid value for 'importance'"):
        write_editorial(manifest, "alpha", "importance", 99)  # 1 to 10
    with pytest.raises(ValueError, match="invalid value for 'visibility'"):
        write_editorial(manifest, "alpha", "visibility", "listed")
    assert _bytes(tmp_path) == before


def test_an_unknown_field_lists_the_writable_surface(tmp_path: Path) -> None:
    manifest = _manifest(tmp_path)
    with pytest.raises(ValueError, match=r"unknown field 'vibes'.*availability.*visibility"):
        write_editorial(manifest, "alpha", "vibes", 1)


def test_a_project_with_no_state_file_has_no_home(tmp_path: Path) -> None:
    manifest = _manifest(tmp_path)
    with pytest.raises(ValueError, match="no state file carries 'ghost'"):
        write_editorial(manifest, "ghost", "importance", 1)


def test_only_the_named_record_changes_in_a_shared_file(tmp_path: Path) -> None:
    manifest = _manifest(tmp_path)
    write_state(
        tmp_path / "alpha",
        {"id": "alpha", "name": "Alpha"},
        {"id": "alpha-docs", "name": "Docs", "hero": "kept"},
    )
    write_editorial(manifest, "alpha-docs", "importance", 3)
    works = (read_state_file(tmp_path / "alpha" / ".keisaku.json") or {})["works"]
    assert works[0] == {"id": "alpha", "name": "Alpha"}
    assert works[1] == {"id": "alpha-docs", "name": "Docs", "hero": "kept", "importance": 3}


def test_an_ambiguous_record_is_refused(tmp_path: Path) -> None:
    manifest = _manifest(tmp_path)
    write_state(tmp_path / "alpha", {"id": "alpha", "name": "A"}, {"id": "alpha", "name": "B"})
    with pytest.raises(ValueError, match="expected one record for 'alpha'; found 2"):
        write_editorial(manifest, "alpha", "importance", 3)


# ── visibility ───────────────────────────────────────────────────────────────


def test_visibility_is_a_plain_judgment(tmp_path: Path) -> None:
    manifest = _manifest(tmp_path)
    write_editorial(manifest, "alpha", "visibility", "public")
    write_editorial(manifest, "alpha", "prominent", False)
    work = _work(tmp_path)
    assert (work["visibility"], work["prominent"]) == ("public", False)


def test_a_companion_refuses_a_visibility_judgment(tmp_path: Path) -> None:
    manifest = _manifest(tmp_path, "    companion_of: app\n    role: sales\n")
    before = _bytes(tmp_path)
    for value in ("public", "private"):
        with pytest.raises(ValueError, match="alpha is a companion of app — companions never"):
            write_editorial(manifest, "alpha", "visibility", value)
    assert _bytes(tmp_path) == before
    write_editorial(manifest, "alpha", "visibility", None)  # a withdrawal is always fine


# ── doors ────────────────────────────────────────────────────────────────────

_DOORS = "doors:\n  - {id: tools, number: 1, name: Tools}\n  - {id: places, number: 2, name: P}\n"


def test_a_door_must_be_in_the_declared_vocabulary(tmp_path: Path) -> None:
    manifest = _manifest(tmp_path, extra=_DOORS)
    before = _bytes(tmp_path)
    with pytest.raises(
        ValueError, match=r"door elsewhere is not in the manifest's doors: tools, p"
    ):
        write_editorial(manifest, "alpha", "door", "elsewhere")
    assert _bytes(tmp_path) == before
    write_editorial(manifest, "alpha", "door", "tools")
    assert _work(tmp_path)["door"] == "tools"
    write_editorial(manifest, "alpha", "door", None)  # withdrawn
    assert "door" not in _work(tmp_path)


def test_with_no_doors_declared_any_door_is_accepted(tmp_path: Path) -> None:
    manifest = _manifest(tmp_path)
    write_editorial(manifest, "alpha", "door", "anything")
    assert _work(tmp_path)["door"] == "anything"


def test_featured_must_be_a_boolean(tmp_path: Path) -> None:
    manifest = _manifest(tmp_path, extra=_DOORS)
    with pytest.raises(ValueError, match="featured must be true or false"):
        write_editorial(manifest, "alpha", "featured", "yes")
    write_editorial(manifest, "alpha", "featured", True)
    assert _work(tmp_path)["featured"] is True


def test_a_companion_of_a_project_inherits_its_door(tmp_path: Path) -> None:
    manifest = _manifest(tmp_path, "    companion_of: app\n    role: sales\n", _DOORS)
    with pytest.raises(ValueError, match="alpha inherits its door from app"):
        write_editorial(manifest, "alpha", "door", "tools")
    write_editorial(manifest, "alpha", "door", None)


def test_a_companion_of_a_family_takes_its_own_door(tmp_path: Path) -> None:
    families = "families:\n  - {id: fam, name: Fam}\n"
    manifest = _manifest(
        tmp_path, "    companion_of: family:fam\n    role: informational\n", _DOORS + families
    )
    write_editorial(manifest, "alpha", "door", "places")
    assert _work(tmp_path)["door"] == "places"


# ── types and themes ─────────────────────────────────────────────────────────

_VOCABULARY = (
    "types:\n  instrument: Instrument\n  site: Site\n  tool: Tool\n  game: Game\n"
    "themes:\n  light: {label: Light}\n  time: {label: Time}\n"
)


def test_types_and_themes_are_checked_against_the_vocabulary(tmp_path: Path) -> None:
    manifest = _manifest(tmp_path, extra=_VOCABULARY)
    before = _bytes(tmp_path)
    with pytest.raises(ValueError, match="unknown types id 'gadget'"):
        write_editorial(manifest, "alpha", "types", ["tool", "gadget"])
    with pytest.raises(ValueError, match="unknown themes id 'dark'"):
        write_editorial(manifest, "alpha", "themes", ["dark"])
    with pytest.raises(ValueError, match="types accepts at most 3 distinct ids"):
        write_editorial(manifest, "alpha", "types", ["tool", "site", "game", "instrument"])
    with pytest.raises(ValueError, match="themes accepts at most 3 distinct ids"):
        write_editorial(manifest, "alpha", "themes", ["light", "light"])
    with pytest.raises(ValueError, match="types must be a list of ids"):
        write_editorial(manifest, "alpha", "types", "tool")
    assert _bytes(tmp_path) == before
    write_editorial(manifest, "alpha", "types", ["tool", "site"])
    write_editorial(manifest, "alpha", "themes", ["time"])
    work = _work(tmp_path)
    assert (work["types"], work["themes"]) == (["tool", "site"], ["time"])


def test_with_no_vocabulary_any_ids_pass_but_three_is_still_the_limit(tmp_path: Path) -> None:
    manifest = _manifest(tmp_path)
    write_editorial(manifest, "alpha", "types", ["whatever"])
    assert _work(tmp_path)["types"] == ["whatever"]
    with pytest.raises(ValueError, match="at most 3"):
        write_editorial(manifest, "alpha", "themes", ["a", "b", "c", "d"])


def test_write_tags_judges_both_levels_at_once_and_withdraws(tmp_path: Path) -> None:
    manifest = _manifest(tmp_path, extra=_VOCABULARY)
    write_tags(manifest, "alpha", types=["tool"], themes=["light", "time"])
    work = _work(tmp_path)
    assert (work["types"], work["themes"]) == (["tool"], ["light", "time"])
    write_tags(manifest, "alpha", types=[], themes=None)
    assert "types" not in _work(tmp_path) and "themes" not in _work(tmp_path)
    with pytest.raises(ValueError, match="supply a types or themes judgment"):
        write_tags(manifest, "alpha")


def test_a_companion_of_a_project_takes_its_parents_classification(tmp_path: Path) -> None:
    manifest = _manifest(tmp_path, "    companion_of: app\n    role: sales\n", _VOCABULARY)
    with pytest.raises(ValueError, match="judge its parent's types and themes instead"):
        write_tags(manifest, "alpha", themes=["light"])
    write_tags(manifest, "alpha", types=None, themes=[])  # a withdrawal is always fine


# ── read-only projects ───────────────────────────────────────────────────────


def test_a_read_only_project_refuses_every_write(tmp_path: Path) -> None:
    root = make_project(tmp_path, "vendored")
    write_state(root, {"id": "vendored", "name": "Vendored"})  # someone else's file
    path = tmp_path / "keisaku.yaml"
    path.write_text("projects:\n  - path: vendored\n    read_only: true\n", "utf-8")
    manifest = load_manifest(path)
    before = snapshot(root)
    with pytest.raises(ValueError, match="vendored is read-only"):
        write_editorial(manifest, "vendored", "importance", 5)
    with pytest.raises(ValueError, match="vendored is read-only"):
        write_tags(manifest, "vendored", types=["tool"])
    assert snapshot(root) == before


def test_a_project_nested_in_a_read_only_folder_is_guarded_too(tmp_path: Path) -> None:
    root = make_project(tmp_path, "vendored")
    inner = root / "inner"
    inner.mkdir()
    write_state(inner, {"id": "inner", "name": "Inner"})
    path = tmp_path / "keisaku.yaml"
    path.write_text(
        "projects:\n  - path: vendored\n    read_only: true\n  - path: vendored/inner\n", "utf-8"
    )
    before = snapshot(root)
    with pytest.raises(ValueError, match="vendored is read-only"):
        write_editorial(load_manifest(path), "inner", "importance", 5)
    assert snapshot(root) == before


# ── a judgment survives, and nothing overlaid is ever persisted ──────────────


def test_a_judgment_survives_the_next_refresh(tmp_path: Path) -> None:
    manifest = _manifest(tmp_path, extra=_VOCABULARY)
    refresh_all(manifest)
    write_editorial(manifest, "alpha", "importance", 8)
    write_editorial(manifest, "alpha", "visibility", "public")
    write_editorial(manifest, "alpha", "types", ["instrument"])
    refresh_all(manifest)
    run_refresh(tmp_path / "alpha")
    work = _work(tmp_path)
    assert (work["importance"], work["visibility"], work["types"]) == (8, "public", ["instrument"])


def test_a_read_through_the_overlay_never_reaches_the_file(tmp_path: Path) -> None:
    # The live overlay derives a headline from the Kamae 6's NEXT. A writer
    # that persisted an overlaid record would save that headline as if it
    # were authored; the writer reads from the file, so the file never
    # carries one.
    manifest = _manifest(tmp_path)
    refresh_all(manifest)
    ((overlaid, _),) = live_records(manifest, DriftReport())
    ((persisted, _),) = load_overlaid_records(manifest.projects[0], DriftReport())
    assert overlaid.headline == persisted.headline == "more fixture work."

    write_editorial(manifest, "alpha", "importance", 4)
    assert "headline" not in _work(tmp_path)
    refresh_all(manifest)
    assert "headline" not in _work(tmp_path)
    assert "headline" not in _work(tmp_path)["_keisaku"]["derived_defaults"]

    # The Kamae 6 moves on; with no headline persisted, the read follows it.
    k6 = tmp_path / "alpha" / "ho-process" / "kamae-6-alpha-state-memory.md"
    k6.write_text(k6.read_text("utf-8").replace("more fixture work.", "the next step."), "utf-8")
    ((fresh, _),) = live_records(manifest, DriftReport())
    assert fresh.headline == "the next step."
