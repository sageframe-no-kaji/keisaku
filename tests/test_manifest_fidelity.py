"""Every manifest edit keeps what it does not name.

The manifest is written by hand, so an edit either leaves every comment and
every value outside the node it changes exactly as written, or refuses
before writing and says which construct it cannot edit safely. Each test
here runs every editor entry point, through the real editor writing the
real file, and compares the bytes: outside the edited section the written
file is the original, line for line.
"""

import hashlib
from collections.abc import Callable
from pathlib import Path

import pytest
from ruamel.yaml.comments import CommentedMap

from dashboard_kit import project
from keisaku import manifest_edit as me
from keisaku.manifest import load_manifest
from keisaku.tracking import stop_tracking

Edit = Callable[[Path], object]

PROJECTS = {"lantern", "shop", "kiln", "forge"}

# Each entry point, with a change it accepts on the manifests below, and the
# one top-level section it is allowed to change.
EDITS: dict[str, tuple[str, Edit]] = {
    "add_project": ("projects", lambda p: me.add_project(p, "anvil")),
    "set_companion": ("projects", lambda p: me.set_companion(p, "kiln", "lantern", "demo")),
    "set_companion_role": ("projects", lambda p: me.set_companion_role(p, "shop", "demo")),
    "clear_companion": ("projects", lambda p: me.clear_companion(p, "shop")),
    "stop_tracking": (
        "projects",
        lambda p: stop_tracking(p, "forge", hashlib.sha256(p.read_bytes()).hexdigest(), "forge"),
    ),
    "create_family": ("families", lambda p: me.create_family(p, "kilns", "Kilns", "loose")),
    "rename_family": ("families", lambda p: me.rename_family(p, "lamps", "The Lamps")),
    "set_closeness": ("families", lambda p: me.set_closeness(p, "lamps", "far")),
    "remove_closeness": ("families", lambda p: me.set_closeness(p, "lamps", None)),
    "set_lead": ("families", lambda p: me.set_lead(p, "lamps", None)),
    "add_member": ("families", lambda p: me.add_member(p, "spare", "kiln", PROJECTS)),
    "remove_member": ("families", lambda p: me.remove_member(p, "lamps", "kiln")),
    "delete_family": ("families", lambda p: me.delete_family(p, "spare")),
    "set_types": ("types", lambda p: me.set_vocabularies(p, types={"tool": "Tool", "web": "Web"})),
    "set_themes": (
        "themes",
        lambda p: me.set_vocabularies(
            p, themes={"memory": {"label": "Memory", "description": "Keeping things."}}
        ),
    ),
}


def _manifest(base: Path, text: str) -> Path:
    for name in sorted(PROJECTS):
        project(base, name)
    path = base / "keisaku.yaml"
    path.write_text(text, "utf-8")
    load_manifest(path)  # a valid manifest to start from
    return path


def _region(lines: list[str], section: str) -> tuple[int, int]:
    """The lines of a top-level section: its key's line through the last
    line before the next one that starts at the margin."""
    start = next(i for i, line in enumerate(lines) if line.startswith(f"{section}:"))
    end = start + 1
    while end < len(lines) and (not lines[end].strip() or lines[end][0] in " \t"):
        end += 1
    while end > start + 1 and not lines[end - 1].strip():
        end -= 1  # trailing blank lines belong to the margin
    return start, end


def _outside_is_unchanged(before: str, after: str, section: str) -> None:
    old, new = before.splitlines(keepends=True), after.splitlines(keepends=True)
    start, end = _region(old, section)
    assert new[:start] == old[:start]
    assert new[len(new) - (len(old) - end) :] == old[end:]


# ── values shared through an anchor ──────────────────────────────────────────

SHARED = """\
version: 1
projects:
  - path: lantern
  - path: shop
    companion_of: lantern
    role: sales
  - path: kiln
  - path: forge
labels: &shared
  type: Kind
types: *shared
themes:
  memory:
    label: Memory
families:
  - id: lamps
    name: Lamps
    closeness: close
    lead: lantern
    members: [lantern, kiln]
  - id: spare
    name: Spare
    members: []
"""


TYPES_HOLD_THE_ANCHOR = SHARED.replace(
    "labels: &shared\n  type: Kind\ntypes: *shared\n",
    "types: &shared\n  type: Kind\nlabels: *shared  # the same words\n",
)


@pytest.mark.parametrize(
    "text", [SHARED, TYPES_HOLD_THE_ANCHOR], ids=["types-is-the-alias", "types-holds-the-anchor"]
)
def test_editing_a_shared_vocabulary_is_refused_and_writes_nothing(
    tmp_path: Path, text: str
) -> None:
    path = _manifest(tmp_path, text)
    before = path.read_bytes()
    with pytest.raises(me.ManifestEditError, match=r"types shares .* anchor &shared"):
        me.set_vocabularies(path, types={"type": "Updated"})
    assert path.read_bytes() == before
    assert load_manifest(path).labels == {"type": "Kind"}


@pytest.mark.parametrize(
    "themes",
    [
        "themes:\n  memory: &m\n    label: Memory\n  recall: *m\n",
        "themes:\n  memory: &m\n    label: Memory\n  recall:\n    <<: *m\n    description: D\n",
    ],
    ids=["one-theme-aliases-another", "a-merge-key"],
)
def test_a_vocabulary_sharing_inside_itself_is_refused(tmp_path: Path, themes: str) -> None:
    path = _manifest(tmp_path, "version: 1\nprojects: []\n" + themes)
    before = path.read_bytes()
    with pytest.raises(me.ManifestEditError, match="themes"):
        me.set_vocabularies(
            path,
            themes={"memory": {"label": "Mem"}, "recall": {"label": "Memory", "description": "D"}},
        )
    assert path.read_bytes() == before


@pytest.mark.parametrize("name", list(EDITS))
def test_every_other_edit_keeps_the_shared_sections_as_written(tmp_path: Path, name: str) -> None:
    section, edit = EDITS[name]
    path = _manifest(tmp_path, SHARED)
    before = path.read_text("utf-8")
    if section == "types":
        with pytest.raises(me.ManifestEditError, match="anchor &shared"):
            edit(path)
        assert path.read_text("utf-8") == before
        return
    edit(path)
    after = path.read_text("utf-8")
    assert after != before
    _outside_is_unchanged(before, after, section)
    assert "labels: &shared\n  type: Kind\ntypes: *shared\n" in after


def test_an_edit_that_would_change_another_section_is_refused(tmp_path: Path) -> None:
    path = _manifest(tmp_path, SHARED)
    before = path.read_bytes()

    def reach_over(doc: CommentedMap) -> None:
        doc["labels"]["type"] = "Changed"

    with pytest.raises(me.ManifestEditError, match="also change labels"):
        me.apply_edit(path, reach_over, sections=("families",))
    assert path.read_bytes() == before


# ── comments ─────────────────────────────────────────────────────────────────

COMMENTED = """\
# keisaku.yaml for the fidelity tests.
version: 1

# The projects.
projects:
  - path: lantern  # the lamp
  # the shop sells it
  - path: shop
    companion_of: lantern  # whose shop
    role: sales
  - path: kiln
  - path: forge  # to stop tracking
# After the projects.

labels:  # words
  door: Section
types:  # kinds
  tool: Tool  # a tool
# Between types and themes.
themes:
  memory:  # remembering
    label: Memory  # its word
    description: Keeping things.
doors: []
# The families.
families:
  - id: lamps  # the lamps
    name: Lamps
    closeness: close  # how close
    lead: lantern
    members: [lantern, kiln]  # two so far
  - id: spare
    name: Spare
    members: []  # none yet
# The end.
"""

# The end-of-line comments an edit takes away with the line it removes.
GOES_WITH_ITS_LINE = {
    "clear_companion": ["# whose shop"],
    "stop_tracking": ["# to stop tracking"],
    "remove_closeness": ["# how close"],
    "delete_family": ["# none yet"],
}


def _comments(text: str) -> list[str]:
    return [line[line.index("#") :].strip() for line in text.splitlines() if "#" in line]


@pytest.mark.parametrize("name", list(EDITS))
def test_every_edit_keeps_every_comment_outside_the_line_it_removes(
    tmp_path: Path, name: str
) -> None:
    section, edit = EDITS[name]
    path = _manifest(tmp_path, COMMENTED)
    edit(path)
    after = path.read_text("utf-8")
    _outside_is_unchanged(COMMENTED, after, section)
    expected = [c for c in _comments(COMMENTED) if c not in GOES_WITH_ITS_LINE.get(name, [])]
    assert _comments(after) == expected


def test_a_surviving_vocabulary_entry_keeps_its_comment_on_the_written_bytes(
    tmp_path: Path,
) -> None:
    path = _manifest(tmp_path, COMMENTED)
    me.set_vocabularies(path, types={"tool": "Tool", "web": "Web"})
    assert "types:  # kinds\n  tool: Tool  # a tool\n  web: Web\n# Between types and themes.\n" in (
        path.read_text("utf-8")
    )


def test_a_one_line_flow_vocabulary_keeps_its_comment(tmp_path: Path) -> None:
    text = "version: 1\nprojects: []\ntypes: {tool: Tool}  # kinds\n# next\nthemes: {}\n"
    path = _manifest(tmp_path, text)
    me.set_vocabularies(path, types={"tool": "Tool", "web": "Web"})
    assert path.read_text("utf-8") == (
        "version: 1\nprojects: []\ntypes: {tool: Tool, web: Web} # kinds\n# next\nthemes: {}\n"
    )


# A flow-style collection written over several lines with a comment inside
# it: the YAML library keeps the collection and drops that comment, so no
# edit can keep it. The reviewer's manifest first, then the same in other
# sections.
FLOW_WITH_COMMENTS = {
    "types": (
        "types: {tool: Tool,  # surviving tool\n  app: App}  # after the brace\n",
        "# surviving tool",
    ),
    "themes": (
        "themes: {memory: {label: Memory,  # its word\n    description: D}}\n",
        "# its word",
    ),
    "a-member-list": (
        "families:\n  - id: lamps\n    name: Lamps\n    members: [lantern,  # first\n      kiln]\n",
        "# first",
    ),
    "a-project-entry": (
        "projects:\n  - {path: forge,  # the forge\n     id: forge}\n",
        "# the forge",
    ),
}


def _flow_manifest(section: str) -> str:
    text, _ = FLOW_WITH_COMMENTS[section]
    parts = {
        "projects": "projects:\n  - path: lantern\n  - path: shop\n    companion_of: lantern\n"
        "    role: sales\n  - path: kiln\n  - path: forge\n",
        "types": "types:\n  tool: Tool\n",
        "themes": "themes: {}\n",
        "families": "families:\n  - id: spare\n    name: Spare\n    members: []\n",
    }
    if section == "a-member-list":
        parts["families"] = text + "  - id: spare\n    name: Spare\n    members: []\n"
    elif section == "a-project-entry":
        parts["projects"] = parts["projects"].replace("  - path: forge\n", "") + text.removeprefix(
            "projects:\n"
        )
    else:
        parts[section] = text
    return (
        "version: 1\n"
        + parts["projects"]
        + "# Before the vocabularies.\n"
        + parts["types"]
        + parts["themes"]
        + parts["families"]
    )


@pytest.mark.parametrize("name", list(EDITS))
def test_every_edit_refuses_a_manifest_whose_comment_it_cannot_keep(
    tmp_path: Path, name: str
) -> None:
    _, edit = EDITS[name]
    path = _manifest(tmp_path, _flow_manifest("types"))
    before = path.read_bytes()
    with pytest.raises(me.ManifestEditError, match=r"line \d+ .*# surviving tool.*flow"):
        edit(path)
    assert path.read_bytes() == before


@pytest.mark.parametrize("section", list(FLOW_WITH_COMMENTS))
def test_a_comment_inside_a_flow_collection_anywhere_is_named(tmp_path: Path, section: str) -> None:
    path = _manifest(tmp_path, _flow_manifest(section))
    before = path.read_bytes()
    comment = FLOW_WITH_COMMENTS[section][1]
    line = 1 + next(i for i, text in enumerate(before.decode().splitlines()) if comment in text)
    with pytest.raises(me.ManifestEditError, match=rf"line {line} .*{comment}"):
        me.set_vocabularies(path, types={"tool": "Tool", "web": "Web"})
    assert path.read_bytes() == before
