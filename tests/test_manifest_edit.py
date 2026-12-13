"""Round-trip writes to the manifest.

The file is kept by hand and its comments are part of it, so every test here
checks two things: the edit landed, and every comment line that should
survive did, in the same order.
"""

import hashlib
import re
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest

from conftest import write_state
from keisaku import manifest_edit as me
from keisaku.manifest import (
    LABEL_KEYS,
    FamilyEntry,
    KeisakuManifest,
    load_manifest,
    parse_manifest,
)

# Comments in every place ruamel parks them: file head, before a key, between
# block items, end-of-line on scalars and on flow sequences, full lines between
# a family's keys, between families, after the last family, at the file's end.
FIXTURE = """\
# The manifest, a commented fixture.
# projects: kept by hand
projects:
  # ── group one ──
  - path: /r/alpha   # alpha note
  - path: /r/beta
  # ── group two ──
  - path: /r/gamma
  - path: /r/d
    id: delta
  - path: /r/e
    id: eps
families:
  # the families block
  - id: first
    name: First
    closeness: bonded
    lead: alpha   # alpha leads
    # between lead and members
    members: [alpha]   # first's members
    attached: [beta]
    # between first and second
  - id: second
    name: Second
    closeness: suite
    members:
      - gamma   # gamma note
      - delta
    # after delta
  - id: empty
    name: Empty
    closeness: kindred
    members: []   # nobody yet
# after families
version: 1   # the format
# tail comment
"""

# A registration answering to `a`, for the hand-written families that name it.
A_PROJECT = "projects:\n  - path: /r/a\n"

# The example from the system design, verbatim.
DESIGN_EXAMPLE = """\
version: 1
projects:
  - path: ~/code/my-project
  - path: ~/code/my-site
    companion_of: my-project
    role: informational
  - path: ~/code/vendored-thing
    read_only: true
labels:
  door: Section
families: []
doors: []
types: {}
themes: {}
"""


def comments(text: str) -> list[str]:
    """Every comment in the text, in order, without its indentation."""
    return [m.group(0).strip() for m in re.finditer(r"#[^\n]*", text)]


def without(items: list[str], *dropped: str) -> list[str]:
    out = list(items)
    for item in dropped:
        out.remove(item)
    return out


@pytest.fixture
def manifest(tmp_path: Path) -> Path:
    path = tmp_path / "keisaku.yaml"
    path.write_text(FIXTURE, encoding="utf-8")
    return path


def family(path: Path, family_id: str) -> FamilyEntry:
    return next(f for f in load_manifest(path).families if f.id == family_id)


# ── the round trip ───────────────────────────────────────────────────────────


@pytest.mark.parametrize("text", [FIXTURE, DESIGN_EXAMPLE, me.FRESH_MANIFEST])
def test_round_trip_is_identity(text: str) -> None:
    assert me.round_trip(text) == text


# ── a fresh manifest, and registering a project ──────────────────────────────


def test_new_manifest_writes_the_commented_starter(tmp_path: Path) -> None:
    path = tmp_path / "nested" / "config" / "keisaku.yaml"
    manifest = me.new_manifest(path)
    assert manifest.projects == [] and manifest.version == 1
    assert path.read_text(encoding="utf-8") == me.FRESH_MANIFEST
    assert load_manifest(path) == manifest
    assert path.stat().st_mode & 0o777 == 0o644


def test_new_manifest_refuses_to_overwrite(manifest: Path) -> None:
    with pytest.raises(me.ManifestEditError, match="already exists"):
        me.new_manifest(manifest)
    assert manifest.read_text(encoding="utf-8") == FIXTURE


_OPTIONAL_LEVELS = ("labels", "types", "themes", "doors", "families")


def _comment_above(text: str, key: str) -> list[str]:
    """The run of comment lines directly above the top-level `key:` line."""
    lines = text.splitlines()
    at = next(i for i, line in enumerate(lines) if line.startswith(f"{key}:"))
    above: list[str] = []
    for line in reversed(lines[:at]):
        if not line.startswith("#"):
            break
        above.insert(0, line)
    return above


@pytest.mark.parametrize("key", ["projects", *_OPTIONAL_LEVELS])
def test_the_starter_explains_each_block_above_it(key: str) -> None:
    above = _comment_above(me.FRESH_MANIFEST, key)
    assert above and above[0].startswith(f"# {key}: "), key


def test_the_starter_names_every_label_key() -> None:
    comment = " ".join(_comment_above(me.FRESH_MANIFEST, "labels"))
    named = re.search(r"keys\s+#\s+are (.+?); any other", comment)
    assert named is not None
    words = re.findall(r"[a-z]+", named[1].replace(" and ", " "))
    assert tuple(words) == LABEL_KEYS


def test_the_starters_examples_are_valid_when_uncommented(tmp_path: Path) -> None:
    body = ["version: 1"]
    for key in _OPTIONAL_LEVELS:
        body.append(f"{key}:")
        examples = [line for line in _comment_above(me.FRESH_MANIFEST, key) if line[:4] == "#   "]
        assert examples, key
        body.extend("  " + line[4:] for line in examples)
    manifest = parse_manifest("\n".join(body) + "\n", tmp_path / "keisaku.yaml")
    assert manifest.labels == {"door": "Section", "family": "Group"}
    assert list(manifest.types) == ["tool", "library"] and list(manifest.themes) == ["memory"]
    assert manifest.door_ids() == ["tools"]
    assert manifest.families[0].role_of("lantern-docs") == "attached"


def test_the_starter_loads_as_an_empty_manifest(tmp_path: Path) -> None:
    manifest = parse_manifest(me.FRESH_MANIFEST, tmp_path / "keisaku.yaml")
    assert manifest.model_dump() == KeisakuManifest().model_dump()


def test_add_project_to_a_fresh_manifest(tmp_path: Path) -> None:
    path = tmp_path / "keisaku.yaml"
    me.new_manifest(path)
    me.add_project(path, "lantern")
    manifest = me.add_project(
        path, "/abs/orchard", project_id="orchard", contract_path="docs/state.md", read_only=True
    )
    text = path.read_text(encoding="utf-8")
    assert (
        "projects:\n  - path: lantern\n  - path: /abs/orchard\n    id: orchard\n"
        "    contract_path: docs/state.md\n    read_only: true\n\n# Everything below"
    ) in text
    assert comments(text) == comments(me.FRESH_MANIFEST)
    lantern, orchard = manifest.projects
    assert lantern.root() == tmp_path / "lantern"  # relative to the manifest's folder
    assert (orchard.id, orchard.read_only) == ("orchard", True)


def test_add_project_keeps_every_comment_and_lands_after_the_last_entry(manifest: Path) -> None:
    me.add_project(manifest, "~/code/zeta")
    text = manifest.read_text(encoding="utf-8")
    assert comments(text) == comments(FIXTURE)
    assert "  - path: /r/e\n    id: eps\n  - path: ~/code/zeta\nfamilies:\n" in text


def test_add_project_seats_a_missing_projects_key(tmp_path: Path) -> None:
    path = tmp_path / "keisaku.yaml"
    path.write_text("version: 1   # v\n# then nothing\ntypes: {}\n", encoding="utf-8")
    me.add_project(path, "/a")
    assert path.read_text(encoding="utf-8") == (
        "version: 1   # v\n# then nothing\nprojects:\n  - path: /a\ntypes: {}\n"
    )
    empty = tmp_path / "empty.yaml"
    empty.write_text("", encoding="utf-8")
    me.add_project(empty, "/a")
    assert empty.read_text(encoding="utf-8") == "projects:\n  - path: /a\n"


def test_add_project_refuses_a_registered_folder_or_id(manifest: Path, tmp_path: Path) -> None:
    with pytest.raises(me.ManifestEditError, match="/r/alpha is already in the manifest"):
        me.add_project(manifest, "/r/alpha/")
    with pytest.raises(me.ManifestEditError, match="/r/beta already registers the id 'beta'"):
        me.add_project(manifest, "/elsewhere/b", project_id="beta")
    with pytest.raises(me.ManifestEditError, match="a project needs a path"):
        me.add_project(manifest, "  ")
    assert manifest.read_text(encoding="utf-8") == FIXTURE
    (tmp_path / "lantern").mkdir()
    relative = tmp_path / "keisaku.yaml"
    relative.write_text(f"projects:\n  - path: {tmp_path}/lantern\n", encoding="utf-8")
    with pytest.raises(me.ManifestEditError, match="already in the manifest"):
        me.add_project(relative, "lantern")  # the same folder, written relative


def test_add_project_validates_what_it_writes(manifest: Path) -> None:
    with pytest.raises(me.ManifestEditError, match="already in the manifest"):
        me.add_project(manifest, "/r/gamma")
    me.add_project(manifest, "/r/zeta", read_only=True)
    assert load_manifest(manifest).projects[-1].read_only is True


# ── each family judgment, and the comments around it ────────────────────────


def test_create_appends_a_family_and_the_lines_after_it_stay_last(manifest: Path) -> None:
    result = me.create_family(manifest, "new-one", "New One", "kindred")
    assert [f.id for f in result.families] == ["first", "second", "empty", "new-one"]
    text = manifest.read_text(encoding="utf-8")
    assert comments(text) == comments(FIXTURE)
    assert "  - id: new-one\n    name: New One\n    closeness: kindred\n    members: []\n" in text
    assert text.index("id: new-one") < text.index("# after families")


def test_create_without_closeness_writes_no_closeness_line(manifest: Path) -> None:
    me.create_family(manifest, "plain", "Plain")
    me.create_family(manifest, "blank", "Blank", "   ")
    text = manifest.read_text(encoding="utf-8")
    assert "  - id: plain\n    name: Plain\n    members: []\n" in text
    assert "  - id: blank\n    name: Blank\n    members: []\n" in text
    assert family(manifest, "plain").closeness is None


def test_create_validates_id_name_and_uniqueness(manifest: Path) -> None:
    for bad in ("New", "new_one", "-new", "new--one", ""):
        with pytest.raises(me.ManifestEditError, match="kebab-case"):
            me.create_family(manifest, bad, "N", "suite")
    with pytest.raises(me.ManifestEditError, match="needs a name"):
        me.create_family(manifest, "n", "   ", "suite")
    with pytest.raises(me.ManifestEditError, match="already exists"):
        me.create_family(manifest, "first", "Again", "suite")
    assert manifest.read_text(encoding="utf-8") == FIXTURE


def test_create_in_a_manifest_with_no_families_seats_the_key(tmp_path: Path) -> None:
    path = tmp_path / "keisaku.yaml"
    path.write_text("version: 1\nprojects:\n  - path: /a\n# end\n", encoding="utf-8")
    me.create_family(path, "x", "X", "suite")
    text = path.read_text(encoding="utf-8")
    assert text.endswith(
        "families:\n  - id: x\n    name: X\n    closeness: suite\n    members: []\n# end\n"
    )


def test_create_in_an_empty_file_and_in_an_empty_families_list(tmp_path: Path) -> None:
    path = tmp_path / "keisaku.yaml"
    path.write_text("", encoding="utf-8")
    assert [f.id for f in me.create_family(path, "x", "X", "suite").families] == ["x"]
    path.write_text("families: []   # none yet\n# after\nprojects: []\n", encoding="utf-8")
    me.create_family(path, "x", "X", "suite")
    text = path.read_text(encoding="utf-8")
    assert comments(text) == ["# none yet", "# after"]
    assert text.index("id: x") < text.index("# after") < text.index("projects:")


def test_rename_and_closeness_keep_every_comment(manifest: Path) -> None:
    me.rename_family(manifest, "first", "  The First  ")
    me.set_closeness(manifest, "first", "kindred")
    assert family(manifest, "first").name == "The First"
    assert family(manifest, "first").closeness == "kindred"
    assert comments(manifest.read_text(encoding="utf-8")) == comments(FIXTURE)


def test_closeness_is_a_free_label_and_none_removes_it(manifest: Path) -> None:
    me.set_closeness(manifest, "second", "  close as kin ")
    assert family(manifest, "second").closeness == "close as kin"
    me.set_closeness(manifest, "second", None)
    assert family(manifest, "second").closeness is None
    assert "    name: Second\n    members:\n" in manifest.read_text(encoding="utf-8")
    me.set_closeness(manifest, "second", "")  # nothing to remove: unchanged
    me.set_closeness(manifest, "second", "suite")  # seated after the name
    assert manifest.read_text(encoding="utf-8") == FIXTURE


def test_rename_refuses_bad_input(manifest: Path) -> None:
    with pytest.raises(me.ManifestEditError, match="needs a name"):
        me.rename_family(manifest, "first", "")
    with pytest.raises(me.ManifestEditError, match="no family 'ghost'"):
        me.rename_family(manifest, "ghost", "G")
    assert manifest.read_text(encoding="utf-8") == FIXTURE


def test_lead_is_set_inserted_after_closeness_and_must_be_a_member(manifest: Path) -> None:
    me.set_lead(manifest, "second", "delta")
    text = manifest.read_text(encoding="utf-8")
    assert "    closeness: suite\n    lead: delta\n    members:\n" in text
    assert comments(text) == comments(FIXTURE)
    me.set_lead(manifest, "second", "gamma")  # an existing lead line is replaced in place
    assert family(manifest, "second").lead == "gamma"
    with pytest.raises(me.ManifestEditError, match="'eps' is not a member of second"):
        me.set_lead(manifest, "second", "eps")


def test_a_lead_lands_after_the_name_when_there_is_no_closeness(tmp_path: Path) -> None:
    path = tmp_path / "keisaku.yaml"
    path.write_text(
        A_PROJECT + "families:\n  - id: f\n    name: F\n    members: [a]\n", encoding="utf-8"
    )
    me.set_lead(path, "f", "a")
    assert path.read_text(encoding="utf-8") == (
        A_PROJECT + "families:\n  - id: f\n    name: F\n    lead: a\n    members: [a]\n"
    )


def test_clearing_a_lead_drops_its_line_and_keeps_the_lines_after_it(manifest: Path) -> None:
    me.set_lead(manifest, "second", "gamma")
    me.set_lead(manifest, "second", None)
    assert family(manifest, "second").lead is None
    assert manifest.read_text(encoding="utf-8") == FIXTURE  # back exactly as it was
    me.set_lead(manifest, "empty", None)  # no lead to clear: the file is unchanged
    assert manifest.read_text(encoding="utf-8") == FIXTURE


def test_clearing_a_lead_with_comment_lines_after_it(tmp_path: Path) -> None:
    path = tmp_path / "keisaku.yaml"
    path.write_text(
        "families:\n  - id: f\n    name: F\n    closeness: suite\n    lead: a   # a leads\n"
        "    # under the lead\n    members: [a]\n",
        encoding="utf-8",
    )
    me.set_lead(path, "f", None)
    assert path.read_text(encoding="utf-8") == (
        "families:\n  - id: f\n    name: F\n    closeness: suite\n"
        "    # under the lead\n    members: [a]\n"
    )


def test_a_lead_cannot_be_cleared_while_projects_are_attached(manifest: Path) -> None:
    # The model's own rule, surfaced as one sentence; the file is untouched.
    with pytest.raises(me.ManifestEditError, match=r"^family first: attached projects need a lead"):
        me.set_lead(manifest, "first", None)
    assert manifest.read_text(encoding="utf-8") == FIXTURE


def test_add_member_to_a_flow_list(manifest: Path) -> None:
    me.add_member(manifest, "first", "eps")
    assert family(manifest, "first").members == ["alpha", "eps"]
    text = manifest.read_text(encoding="utf-8")
    assert "members: [alpha, eps]" in text
    assert comments(text) == comments(FIXTURE)


def test_add_member_to_a_block_list_and_to_an_empty_one(manifest: Path) -> None:
    me.add_member(manifest, "second", "eps")
    text = manifest.read_text(encoding="utf-8")
    assert "      - delta\n      - eps\n    # after delta\n" in text
    me.create_family(manifest, "fresh", "Fresh", "suite")
    me.add_member(manifest, "fresh", "eps")  # moves it out of second
    assert family(manifest, "second").members == ["gamma", "delta"]
    assert family(manifest, "fresh").members == ["eps"]
    assert comments(manifest.read_text(encoding="utf-8")) == comments(FIXTURE)


def test_a_member_added_to_an_empty_flow_list_keeps_the_line_comment(manifest: Path) -> None:
    me.add_member(manifest, "empty", "eps")
    text = manifest.read_text(encoding="utf-8")
    assert re.search(r"members: \[eps\] +# nobody yet\n# after families\n", text)


def test_moving_a_project_takes_it_out_of_its_old_family(manifest: Path) -> None:
    # beta is attached in first; moving it leaves first with an empty attached.
    me.add_member(manifest, "empty", "beta")
    assert family(manifest, "first").attached == []
    assert family(manifest, "empty").members == ["beta"]
    me.add_member(manifest, "empty", "gamma")
    assert family(manifest, "second").members == ["delta"]
    text = manifest.read_text(encoding="utf-8")
    assert comments(text) == without(comments(FIXTURE), "# gamma note")  # its line went


def test_add_member_refusals(manifest: Path) -> None:
    with pytest.raises(me.ManifestEditError, match="'alpah' is not a project"):
        me.add_member(manifest, "first", "alpah")  # exact ids only, never fuzzy
    with pytest.raises(me.ManifestEditError, match="alpha is already in first"):
        me.add_member(manifest, "first", "alpha")
    with pytest.raises(me.ManifestEditError, match="alpha is the lead of first"):
        me.add_member(manifest, "second", "alpha")
    with pytest.raises(me.ManifestEditError, match="no family 'ghost'"):
        me.add_member(manifest, "ghost", "eps")
    assert manifest.read_text(encoding="utf-8") == FIXTURE


def test_add_member_seats_a_missing_members_key(tmp_path: Path) -> None:
    path = tmp_path / "keisaku.yaml"
    path.write_text(
        A_PROJECT + "families:\n  - id: f\n    name: F\n    closeness: suite\n    # trailing f\n",
        encoding="utf-8",
    )
    me.add_member(path, "f", "a")
    assert path.read_text(encoding="utf-8") == (
        A_PROJECT + "families:\n  - id: f\n    name: F\n    closeness: suite\n    members: [a]\n"
        "    # trailing f\n"
    )
    me.set_lead(path, "f", "a")  # no lead key yet: lands after closeness
    assert "    closeness: suite\n    lead: a\n    members: [a]\n" in path.read_text("utf-8")


def test_a_lead_lands_at_the_end_when_closeness_is_last(tmp_path: Path) -> None:
    # A hand-written family whose members line sits above closeness.
    path = tmp_path / "keisaku.yaml"
    path.write_text(
        A_PROJECT
        + "families:\n  - id: f\n    name: F\n    members: [a]\n    closeness: suite\n# after\n",
        encoding="utf-8",
    )
    me.set_lead(path, "f", "a")
    assert path.read_text(encoding="utf-8") == (
        A_PROJECT + "families:\n  - id: f\n    name: F\n    members: [a]\n    closeness: suite\n"
        "    lead: a\n# after\n"
    )


def test_remove_member_from_block_lists_first_last_and_only(manifest: Path) -> None:
    me.remove_member(manifest, "second", "delta")  # last: the lines after it stay
    text = manifest.read_text(encoding="utf-8")
    assert "      - gamma   # gamma note\n    # after delta\n" in text
    me.remove_member(manifest, "second", "gamma")  # only: the list prints []
    text = manifest.read_text(encoding="utf-8")
    assert "    members: []\n    # after delta\n" in text
    assert comments(text) == without(comments(FIXTURE), "# gamma note")


def test_remove_the_first_of_a_block_list_with_lines_after_it(tmp_path: Path) -> None:
    path = tmp_path / "keisaku.yaml"
    path.write_text(
        "families:\n  - id: f\n    name: F\n    closeness: suite\n    members:\n"
        "      - a   # a note\n      # after a\n      - b\n",
        encoding="utf-8",
    )
    me.remove_member(path, "f", "a")
    assert path.read_text(encoding="utf-8") == (
        "families:\n  - id: f\n    name: F\n    closeness: suite\n    members:\n"
        "      # after a\n      - b\n"
    )


def test_remove_an_attached_project_from_a_flow_list(manifest: Path) -> None:
    me.remove_member(manifest, "first", "beta")  # an attached project leaves too
    assert family(manifest, "first").attached == []
    assert comments(manifest.read_text(encoding="utf-8")) == comments(FIXTURE)


def test_remove_member_refusals(manifest: Path) -> None:
    with pytest.raises(me.ManifestEditError, match="eps is not in first"):
        me.remove_member(manifest, "first", "eps")
    with pytest.raises(me.ManifestEditError, match="gamma is not in first"):
        me.remove_member(manifest, "first", "gamma")  # in a family, just not this one
    with pytest.raises(me.ManifestEditError, match="alpha is the lead of first"):
        me.remove_member(manifest, "first", "alpha")
    assert manifest.read_text(encoding="utf-8") == FIXTURE


def test_delete_the_last_family_keeps_the_lines_after_it(manifest: Path) -> None:
    me.delete_family(manifest, "empty")
    text = manifest.read_text(encoding="utf-8")
    assert [f.id for f in load_manifest(manifest).families] == ["first", "second"]
    assert comments(text) == without(comments(FIXTURE), "# nobody yet")
    assert "    # after delta\n# after families\nversion" in text


def test_delete_refuses_a_family_with_members(manifest: Path) -> None:
    with pytest.raises(me.ManifestEditError, match="second still has members"):
        me.delete_family(manifest, "second")
    with pytest.raises(me.ManifestEditError, match="first still has members"):
        me.delete_family(manifest, "first")
    assert manifest.read_text(encoding="utf-8") == FIXTURE


def test_delete_a_middle_family(manifest: Path) -> None:
    me.remove_member(manifest, "second", "gamma")
    me.remove_member(manifest, "second", "delta")
    me.delete_family(manifest, "second")
    text = manifest.read_text(encoding="utf-8")
    assert [f.id for f in load_manifest(manifest).families] == ["first", "empty"]
    assert comments(text) == without(comments(FIXTURE), "# gamma note")
    assert text.index("# between first and second") < text.index("# after delta")
    assert text.index("# after delta") < text.index("id: empty")


def test_delete_the_first_family_hands_its_lines_to_the_list_head(tmp_path: Path) -> None:
    path = tmp_path / "keisaku.yaml"
    path.write_text(
        "families:\n  - id: a\n    name: A\n    closeness: suite\n    members: []\n"
        "  # between\n  - id: b\n    name: B\n    closeness: suite\n    members: []\n",
        encoding="utf-8",
    )
    me.delete_family(path, "a")
    assert path.read_text(encoding="utf-8") == (
        "families:\n  # between\n  - id: b\n    name: B\n    closeness: suite\n    members: []\n"
    )


def test_delete_the_only_family_keeps_every_line_after_it(tmp_path: Path) -> None:
    # ruamel parks lines after a flow list with no line comment at the END of
    # the enclosing block list; an emptied list prints [] and must keep them.
    path = tmp_path / "keisaku.yaml"
    path.write_text(
        "families:\n  - id: only\n    name: Only\n    closeness: suite\n    members: []\n"
        "    # trailing only\n# after all\n",
        encoding="utf-8",
    )
    me.delete_family(path, "only")
    text = path.read_text(encoding="utf-8")
    assert load_manifest(path).families == []
    assert comments(text) == ["# trailing only", "# after all"]


def test_delete_the_last_family_whose_lines_sit_at_the_list_end(tmp_path: Path) -> None:
    path = tmp_path / "keisaku.yaml"
    path.write_text(
        "families:\n  - id: a\n    name: A\n    closeness: suite\n    members: [x]\n"
        "  - id: b\n    name: B\n    closeness: suite\n    members: []\n"
        "    # trailing b\n# after all\nversion: 1\n",
        encoding="utf-8",
    )
    me.delete_family(path, "b")
    assert path.read_text(encoding="utf-8") == (
        "families:\n  - id: a\n    name: A\n    closeness: suite\n    members: [x]\n"
        "    # trailing b\n# after all\nversion: 1\n"
    )


# ── the vocabularies ─────────────────────────────────────────────────────────


def test_set_vocabularies_replaces_the_levels_named(manifest: Path) -> None:
    result = me.set_vocabularies(manifest, types={"tool": "Tool", "site": "Site"})
    assert result.types == {"tool": "Tool", "site": "Site"} and result.themes == {}
    result = me.set_vocabularies(
        manifest, themes={"light": {"label": "Light", "description": "On seeing."}}
    )
    assert result.types == {"tool": "Tool", "site": "Site"}  # left as it was
    assert result.themes["light"].description == "On seeing."
    assert comments(manifest.read_text(encoding="utf-8")) == comments(FIXTURE)


VOCABULARY_EDITS = [
    pytest.param(
        # A surviving entry keeps its end-of-line comment; the full-line
        # comment before the next section stays before it.
        "version: 1\ntypes:\n  tool: Tool  # the everyday kind\n# the next section\nthemes: {}\n",
        {"types": {"tool": "Tool", "app": "App"}},
        "version: 1\ntypes:\n  tool: Tool  # the everyday kind\n  app: App\n"
        "# the next section\nthemes: {}\n",
        id="add-beside-a-commented-entry",
    ),
    pytest.param(
        "version: 1\ntypes:\n  tool: Tool  # the everyday kind\n# between\n"
        "  lib: Library  # shared code\n# the next section\nthemes: {}\n",
        {"types": {"lib": "Library"}},
        "version: 1\ntypes:\n# between\n  lib: Library  # shared code\n"
        "# the next section\nthemes: {}\n",
        id="remove-the-first-entry",
    ),
    pytest.param(
        "version: 1\ntypes:\n  tool: Tool  # the everyday kind\n  lib: Library\n"
        "# the next section\nthemes: {}\n",
        {"types": {}},
        "version: 1\ntypes: {}\n# the next section\nthemes: {}\n",
        id="empty-a-level",
    ),
    pytest.param(
        "version: 1\n# themes say what a project is about\nthemes:\n"
        "  light:  # seeing\n    label: Light\n"
        "    description: Making things visible.  # the old wording\n"
        "  craft:\n    label: Craft\n# after themes\ndoors: []\n",
        {
            "themes": {
                "light": {"label": "Light", "description": "Making things visible."},
                "craft": {"label": "Craft", "description": "By hand."},
                "sound": {"label": "Sound"},
            }
        },
        "version: 1\n# themes say what a project is about\nthemes:\n"
        "  light:  # seeing\n    label: Light\n"
        "    description: Making things visible.  # the old wording\n"
        "  craft:\n    label: Craft\n    description: By hand.\n"
        "  sound:\n    label: Sound\n# after themes\ndoors: []\n",
        id="themes-keep-their-comments",
    ),
    pytest.param(
        "version: 1\nthemes:\n  light:\n    label: Light\n"
        "    description: Seeing.  # to go\n# after themes\ndoors: []\n",
        {"themes": {"light": {"label": "Light"}}},
        "version: 1\nthemes:\n  light:\n    label: Light\n# after themes\ndoors: []\n",
        id="a-theme-loses-its-description",
    ),
]


def test_set_vocabularies_fills_an_empty_level_and_keeps_its_comments(tmp_path: Path) -> None:
    path = tmp_path / "keisaku.yaml"
    before = "version: 1\ntypes: {}  # none yet\n# the next section\nthemes: {}\n"
    path.write_text(before, encoding="utf-8")
    me.set_vocabularies(path, types={"tool": "Tool"})
    text = path.read_text(encoding="utf-8")
    assert load_manifest(path).types == {"tool": "Tool"}
    assert comments(text) == comments(before)
    assert text.index("tool: Tool") < text.index("# the next section")


@pytest.mark.parametrize(("before", "edit", "after"), VOCABULARY_EDITS)
def test_set_vocabularies_keeps_comments_in_place_on_the_written_bytes(
    tmp_path: Path, before: str, edit: dict[str, Any], after: str
) -> None:
    path = tmp_path / "keisaku.yaml"
    path.write_text(before, encoding="utf-8")
    me.set_vocabularies(path, **edit)
    assert path.read_text(encoding="utf-8") == after


def test_set_vocabularies_refuses_a_bad_id(manifest: Path) -> None:
    with pytest.raises(me.ManifestEditError, match="type 'Bad': id must be kebab-case"):
        me.set_vocabularies(manifest, types={"Bad": "B"})
    assert manifest.read_text(encoding="utf-8") == FIXTURE


# ── the gate: validate, then replace; else untouched ─────────────────────────


def test_a_failed_validation_leaves_the_file_and_the_directory_untouched(manifest: Path) -> None:
    before = sorted(p.name for p in manifest.parent.iterdir())
    with pytest.raises(me.ManifestEditError):
        me.apply_edit(manifest, lambda doc: doc.__setitem__("version", "one"))
    assert manifest.read_text(encoding="utf-8") == FIXTURE
    assert sorted(p.name for p in manifest.parent.iterdir()) == before  # no temp left behind


def test_a_validation_error_without_a_value_error_line_reports_its_first_line(
    manifest: Path,
) -> None:
    with pytest.raises(me.ManifestEditError, match=r"^manifest invalid: .*keisaku\.yaml$"):
        me.apply_edit(manifest, lambda doc: doc.__setitem__("shiny", True))


def test_unreadable_manifests_are_refused(tmp_path: Path) -> None:
    path = tmp_path / "keisaku.yaml"
    path.write_text("families: [unclosed\n  - [", encoding="utf-8")
    with pytest.raises(me.ManifestEditError, match="not valid YAML"):
        me.create_family(path, "x", "X", "suite")
    path.write_text("- just\n- a list\n", encoding="utf-8")
    with pytest.raises(me.ManifestEditError, match="not a mapping"):
        me.create_family(path, "x", "X", "suite")


def test_the_written_file_is_world_readable(manifest: Path) -> None:
    manifest.chmod(0o600)
    me.rename_family(manifest, "first", "F")
    assert manifest.stat().st_mode & 0o777 == 0o644  # statefile.write_atomically's mode


def test_an_edit_against_a_stale_revision_is_refused(manifest: Path) -> None:
    seen = hashlib.sha256(manifest.read_bytes()).hexdigest()
    me.rename_family(manifest, "first", "Changed")
    after = manifest.read_bytes()
    with pytest.raises(me.ManifestEditError, match="The manifest changed"):
        me.apply_edit(manifest, lambda doc: None, expected_revision=seen)
    assert manifest.read_bytes() == after
    current = hashlib.sha256(after).hexdigest()
    me.apply_edit(manifest, lambda doc: None, expected_revision=current)


def test_writers_keep_concurrent_and_external_changes(manifest: Path) -> None:
    names = [f"family-{i}" for i in range(8)]
    with ThreadPoolExecutor(max_workers=4) as workers:
        list(workers.map(lambda n: me.create_family(manifest, n, n, "suite"), names))
    assert {f.id for f in load_manifest(manifest).families} >= set(names)

    def external_write(_: object) -> None:
        with manifest.open("a", encoding="utf-8") as fh:
            fh.write("# saved from a text editor\n")

    with pytest.raises(me.ManifestEditError, match="while editing"):
        me.apply_edit(manifest, external_write)
    assert manifest.read_text(encoding="utf-8").endswith("# saved from a text editor\n")


# ── the other places ruamel parks a line: before a node ──────────────────────


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        (  # lines above a lead that follows a flow list
            "families:\n  - id: f\n    name: F\n    closeness: suite\n    members: [a]\n"
            "    # above lead\n    lead: a\n    attached: []\n",
            "families:\n  - id: f\n    name: F\n    closeness: suite\n    members: [a]\n"
            "    # above lead\n    attached: []\n",
        ),
        (  # a hand-written family whose first key is its lead
            "families:\n  - lead: a\n    # under lead\n    id: f\n    name: F\n"
            "    closeness: suite\n    members: [a]\n",
            "families:\n  -\n    # under lead\n    id: f\n    name: F\n    closeness: suite\n"
            "    members: [a]\n",
        ),
    ],
)
def test_clearing_a_lead_keeps_the_lines_parked_around_it(
    tmp_path: Path, source: str, expected: str
) -> None:
    path = tmp_path / "keisaku.yaml"
    path.write_text(source, encoding="utf-8")
    me.set_lead(path, "f", None)
    text = path.read_text(encoding="utf-8")
    assert comments(text) == comments(source)
    assert load_manifest(path).families[0].lead is None
    assert text == expected


def test_delete_keeps_the_lines_parked_before_families(tmp_path: Path) -> None:
    # After a flow list with no line comment, ruamel parks the lines BEFORE the
    # next family instead of after the last one: both kinds stay in order.
    source = (
        "families:\n  # head\n  - id: a\n    name: A\n    closeness: suite\n    members: [x]\n"
        "  # pre b\n  - id: b\n    name: B\n    closeness: suite\n    members: []\n"
        "  # pre c\n  - id: c\n    name: C\n    closeness: suite\n    members: []\n"
    )
    path = tmp_path / "keisaku.yaml"
    path.write_text(source, encoding="utf-8")
    me.delete_family(path, "b")
    assert comments(path.read_text(encoding="utf-8")) == ["# head", "# pre b", "# pre c"]
    me.delete_family(path, "c")
    assert comments(path.read_text(encoding="utf-8")) == ["# head", "# pre b", "# pre c"]
    path.write_text(source.replace("members: [x]", "members: []"), encoding="utf-8")
    me.delete_family(path, "a")
    text = path.read_text(encoding="utf-8")
    assert comments(text) == ["# head", "# pre b", "# pre c"]
    assert text.startswith("families:\n  # head\n  # pre b\n  - id: b\n")


def test_delete_a_hand_written_family_with_no_members_key(tmp_path: Path) -> None:
    path = tmp_path / "keisaku.yaml"
    path.write_text(
        "families:\n  - id: a\n    name: A\n    closeness: suite\n    members: [x]\n"
        "  - id: b\n    name: B\n    closeness: suite   # no roster yet\n# after all\n",
        encoding="utf-8",
    )
    me.delete_family(path, "b")
    assert path.read_text(encoding="utf-8") == (
        "families:\n  - id: a\n    name: A\n    closeness: suite\n    members: [x]\n# after all\n"
    )


# ── the companion keys on a project entry ────────────────────────────────────


def _companion_manifest(tmp_path: Path) -> Path:
    """A commented manifest over three projects with state files: `site`
    will sell `app`; `about` explains the family `fam`."""
    for name in ("app", "site", "about"):
        root = tmp_path / name
        root.mkdir()
        write_state(root, {"id": name, "name": name.title()})
    path = tmp_path / "keisaku.yaml"
    path.write_text(
        """\
version: 1
projects:
  # ── apps ──
  - path: app   # the app
  - path: site   # its site
    id: site
    # a line under site
  - path: about
    companion_of: family:fam   # explains the family
    role: informational
    companion_url: https://about.example
# families follow
families:
  - id: fam
    name: Fam
    members: [app]
""",
        encoding="utf-8",
    )
    return path


def test_set_companion_adds_the_two_keys_and_keeps_every_comment(tmp_path: Path) -> None:
    path = _companion_manifest(tmp_path)
    before = comments(path.read_text(encoding="utf-8"))
    result = me.set_companion(path, "site", "app", "sales")
    entry = next(e for e in result.projects if e.path.name == "site")
    assert (entry.companion_of, entry.role, entry.id) == ("app", "sales", "site")
    text = path.read_text(encoding="utf-8")
    assert comments(text) == before
    assert text.index("id: site") < text.index("companion_of: app") < text.index("# a line")
    assert "  - path: site   # its site\n" in text  # the path is never touched


def test_set_companion_on_an_entry_with_no_id_appends(tmp_path: Path) -> None:
    path = _companion_manifest(tmp_path)
    me.set_companion(path, "app", "family:fam", "demo")
    text = path.read_text(encoding="utf-8")
    assert "  - path: app   # the app\n    companion_of: family:fam\n    role: demo\n" in text


def test_set_companion_role_and_clear_companion(tmp_path: Path) -> None:
    path = _companion_manifest(tmp_path)
    before = comments(path.read_text(encoding="utf-8"))
    result = me.set_companion_role(path, "about", "sales")
    assert next(e for e in result.projects if e.path.name == "about").role == "sales"
    assert comments(path.read_text(encoding="utf-8")) == before
    result = me.clear_companion(path, "about")
    about = next(e for e in result.projects if e.path.name == "about")
    assert (about.companion_of, about.role, about.companion_url) == (None, None, None)
    # The end-of-line comment rides its line; every other comment stays.
    assert comments(path.read_text(encoding="utf-8")) == without(before, "# explains the family")


def test_companion_edits_refuse_and_leave_the_file_byte_identical(tmp_path: Path) -> None:
    path = _companion_manifest(tmp_path)
    original = path.read_bytes()
    refusals: list[tuple[Callable[[], object], str]] = [
        (lambda: me.set_companion(path, "ghost", "app", "sales"), "not a project"),
        (lambda: me.set_companion(path, "site", "app", "production"), "role must be one of"),
        (lambda: me.set_companion_role(path, "site", "live"), "not a companion"),
        (lambda: me.set_companion_role(path, "about", "marketing"), "role must be one of"),
        (lambda: me.clear_companion(path, "app"), "not a companion"),
        (lambda: me.set_companion(path, "site", "family:nope", "sales"), "does not declare"),
        (lambda: me.set_companion(path, "site", "Not Kebab", "sales"), "must be a project id"),
    ]
    for call, message in refusals:
        with pytest.raises(me.ManifestEditError, match=message):
            call()
        assert path.read_bytes() == original
