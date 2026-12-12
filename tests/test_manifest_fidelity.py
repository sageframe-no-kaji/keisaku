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
