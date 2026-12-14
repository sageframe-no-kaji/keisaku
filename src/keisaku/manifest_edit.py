"""Round-trip writes to the manifest that keep its comments and layout.

The manifest is kept by hand, and its comments are part of it: they say why a
folder is a project, why a family has no lead, where a private state file
lives. So no writer here re-serializes the file from the model. Each loads the
YAML in ruamel's round-trip mode, changes the one node a judgment names, dumps
it back with the original layout, validates the result as a manifest, and only
then replaces the file atomically. On any failure the file is untouched.

The writers cover registering a project, starting a fresh manifest, the
families, the companion keys on a project entry, and the type and theme
vocabularies. Changing a project's path stays a text edit.

A comment the YAML library itself cannot write back (one inside a
flow-style collection written over several lines) cannot survive any
edit, so every writer refuses a manifest holding one, naming its line,
before anything is written (`_require_faithful`).

Values. Each writer names the top-level section it changes, and nothing
outside it may change: a section that shares a mapping or list with
another place through a YAML anchor and alias, or takes values through a
merge key, is refused before anything is written, since changing it in
place would change the other place too.

Comments. ruamel parks the full-line comments that follow a node on that
node's last comment token, until the next sibling starts. So a node that is
removed, or a node appended after it, would take those lines with it or land
below them. The helpers here split such a token into the line's own
end-of-line comment and the lines after it, and hand the lines after it to
whatever now precedes them. The rule: no comment line is dropped or
reordered; an end-of-line comment rides its line, so it goes when its line
goes (only a deleted family's own lines, or a removed `lead:` line, can go).
"""

import difflib
import hashlib
import io
from collections.abc import Callable, Collection
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.error import CommentMark, YAMLError
from ruamel.yaml.tokens import CommentToken

from keisaku.live import answering_entries, home_entry, identity, one_project
from keisaku.manifest import (
    FAMILY_TARGET,
    KEBAB,
    MANIFEST_VERSION,
    KeisakuManifest,
    ProjectEntry,
    parse_manifest,
)
from keisaku.models import ROLES
from keisaku.statefile import state_edit, write_atomically

# The file's own layout: two-space maps, `  - ` sequences, and no re-wrapping
# of long comment and path lines.
_WIDTH = 4096

# What `new_manifest` (and so `keisaku init`) writes: a valid manifest with
# no projects and every optional level empty, each part explained by the
# comment above it. Every editor here keeps these comments in place.
FRESH_MANIFEST = f"""\
# keisaku.yaml: the projects keisaku reads, and how to group them.
#
# This is the one file you keep by hand. keisaku derives everything else
# from the projects themselves: the README, the git history, and the
# state-summary block in each project's Kamae 6. keisaku keeps these
# comments when it edits the file, so write down here why a project is in
# the list or why a group is shaped the way it is.

version: {MANIFEST_VERSION}

# projects: the Ho projects keisaku reads, in the order you want them shown.
# Add one with `keisaku add PATH`, or write an entry here by hand. A path
# may start with ~ or be relative to this file's folder. An entry may also
# carry these keys:
#
#   id: lantern              the project's id, when its folder name is not it
#   contract_path: notes/state.md
#                            where the state-summary block lives, when it is
#                            not in the Kamae 6 under ho-process/
#   read_only: true          keisaku never writes into this project's folder
#   companion_of: lantern    this project is a site that sells, demos, or
#   role: sales              explains lantern; the role is live, demo, sales,
#                            or informational
projects: []

# Everything below is optional. Left empty, keisaku works as it is; fill in
# only the levels you want.

# labels: the word to show for a level, when you want your own. The keys
# are type, theme, door, family, lead, attached, and companion; any other
# key is refused. The dashboard uses these words for its headings and
# controls, and public.json carries them for a site that reads the feed.
#
#   door: Section
#   family: Group
labels: {{}}

# types: what kind of thing a project is, as id: label. A project takes up
# to three, for example with `keisaku set lantern types '["tool"]'`.
#
#   tool: Tool
#   library: Library
types: {{}}

# themes: what a project is about. A project takes up to three, the same way.
#
#   memory:
#     label: Memory
#     description: Projects about keeping and recalling things.
themes: {{}}

# doors: the top-level sections a project sits in, ordered by number. A
# project sits in one, for example with `keisaku set lantern door tools`.
#
#   - id: tools
#     number: 1
#     name: Tools
#     intro: Things I use every day.
doors: []

# families: named sets of projects that belong together. A project is in
# one family at most. The lead, when named, is one of the members; attached
# projects hang on the lead.
#
#   - id: lantern-family
#     name: Lantern
#     closeness: close
#     lead: lantern
#     members: [lantern, lantern-cli]
#     attached: [lantern-docs]
families: []
"""


class ManifestEditError(ValueError):
    """A judgment the editor refused. The message is shown to the person as
    written; the file was not touched."""


def _yaml() -> YAML:
    yaml = YAML()  # round-trip mode: comments, key order, flow style survive
    yaml.preserve_quotes = True
    yaml.width = _WIDTH
    yaml.indent(mapping=2, sequence=4, offset=2)
    return yaml


def load_document(text: str) -> CommentedMap:
    """Parse manifest text in round-trip mode. An empty file is an empty map."""
    try:
        doc = _yaml().load(text)
    except YAMLError as exc:
        raise ManifestEditError(f"manifest is not valid YAML ({exc})") from exc
    if doc is None:
        return CommentedMap()
    if not isinstance(doc, CommentedMap):
        raise ManifestEditError("manifest is not a mapping at the top level")
    return doc


def dump_document(doc: CommentedMap) -> str:
    """Serialize a round-trip document back to text in the file's layout."""
    out = io.StringIO()
    _yaml().dump(doc, out)
    return out.getvalue()


def round_trip(text: str) -> str:
    """Load and dump with no change: the proof that the editor's reader and
    writer leave a file as they found it."""
    return dump_document(load_document(text))


def apply_edit(
    path: Path,
    change: Callable[[CommentedMap], None],
    *,
    sections: Collection[str] | None = None,
    expected_revision: str | None = None,
) -> KeisakuManifest:
    """Read `path`, apply `change` to its round-trip document, validate the
    result as a manifest, and replace the file atomically. Returns the
    validated manifest. Raises ManifestEditError, leaving the file untouched,
    when `change` refuses or the result does not validate.

    `sections` names the top-level keys the edit changes (every editor here
    names its own). Every other section's values must come through the
    edit unchanged, so an edited section that shares a mapping or list with
    any other part of the file through a YAML anchor and alias, or takes
    values through a merge key (`<<`), is refused before anything changes
    (`_require_unshared`), and the result is checked against the original
    outside `sections` before the file is replaced (`_require_untouched`).

    `expected_revision`, when given, is the SHA-256 of the file as the caller
    last saw it: a confirmation shown against one version of the file is
    refused once the file has changed.

    A manifest inside a folder that it registers as read-only is never
    replaced: not by an edit while the registration stands, including the
    edit that would remove it, and not by an edit that would add it.
    """
    # Lock the directory: the manifest's inode changes at each atomic
    # replacement, and every writer, in any process, shares this lock.
    with state_edit(path):
        original = path.read_bytes()
        if expected_revision and hashlib.sha256(original).hexdigest() != expected_revision:
            raise ManifestEditError("The manifest changed. Open the confirmation again.")
        before = original.decode("utf-8")
        _require_writable(_protection(before, path), path)
        doc = load_document(before)
        _require_faithful(before)
        if sections is not None:
            _require_unshared(doc, sections)
        change(doc)
        text = dump_document(doc)
        manifest = _validate(text, path)
        _require_writable(manifest, path)
        if sections is not None:
            _require_untouched(before, text, sections)
        if path.read_bytes() != original:
            raise ManifestEditError("The manifest changed while editing. Reload and try again.")
        write_atomically(path, text)
        return manifest


_FLOW_START = ("FlowMappingStartToken", "FlowSequenceStartToken")
_FLOW_END = ("FlowMappingEndToken", "FlowSequenceEndToken")


def _comments(text: str) -> list[tuple[str, bool]]:
    """Every comment in `text`, in order, as the YAML scanner reads it:
    the comment, and whether it sits inside a flow-style `{ }` or `[ ]`
    collection."""
    found: list[tuple[str, bool]] = []

    def take(item: Any, inside: bool) -> None:
        if isinstance(item, CommentToken):
            found.extend((line.strip(), inside) for line in item.value.split("\n") if line.strip())
        elif isinstance(item, list):
            for part in item:
                take(part, inside)

    depth = 0
    for token in _yaml().scan(text):
        kind = type(token).__name__
        comment = getattr(token, "_comment", None) or []
        take(comment[1:], depth > 0)  # the comments before the token
        depth += (kind in _FLOW_START) - (kind in _FLOW_END)
        take(comment[:1], depth > 0)  # the comment after it
    return found


def _require_faithful(text: str) -> None:
    """Refuse to rewrite a manifest holding a comment the YAML library
    cannot write back: one it drops, or moves out of order, when it reads
    and writes the file with no change at all. Any edit would lose it too.
    The library drops a comment written inside a flow-style collection that
    spans lines (`{tool: Tool,  # a tool` then `app: App}`)."""
    original = _comments(text)
    kept = [comment for comment, _ in _comments(round_trip(text))]
    if [comment for comment, _ in original] == kept:
        return
    matcher = difflib.SequenceMatcher(None, [c for c, _ in original], kept, autojunk=False)
    index = next(i1 for tag, i1, _, _, _ in matcher.get_opcodes() if tag != "equal")
    comment, inside = original[index]
    # Its line: the same comment's earlier occurrences come first.
    seen = sum(1 for c, _ in original[:index] if c == comment)
    lines = [n for n, content in enumerate(text.splitlines(), 1) if comment in content]
    line = lines[min(seen, len(lines) - 1)]
    where = " inside a flow-style { } or [ ] collection" if inside else ""
    raise ManifestEditError(
        f"line {line} holds a comment keisaku cannot keep when it rewrites the manifest "
        f"({comment!r}{where}). Move the comment out, write the collection one entry per "
        "line, or make this edit by hand."
    )


def _containers(node: Any, counts: dict[int, int]) -> None:
    """Count every mapping and list reachable from `node`, once per place
    it appears: a node an alias repeats is counted at each place. Its
    contents are walked once, at its first place."""
    if not isinstance(node, CommentedMap | CommentedSeq):
        return
    counts[id(node)] = counts.get(id(node), 0) + 1
    if counts[id(node)] > 1:
        return
    children = node.values() if isinstance(node, CommentedMap) else node
    for child in children:
        _containers(child, counts)


def _nodes(node: Any) -> list[CommentedMap | CommentedSeq]:
    """`node` and every mapping and list inside it, each once."""
    found: dict[int, CommentedMap | CommentedSeq] = {}
    stack = [node]
    while stack:
        current = stack.pop()
        if isinstance(current, CommentedMap | CommentedSeq) and id(current) not in found:
            found[id(current)] = current
            stack.extend(current.values() if isinstance(current, CommentedMap) else current)
    return list(found.values())


def _anchor(node: Any) -> str:
    name = getattr(getattr(node, "anchor", None), "value", None)
    return f" &{name}" if name else ""


def _require_unshared(doc: CommentedMap, sections: Collection[str]) -> None:
    """Refuse an edit to a section that shares a mapping or list with any
    other place in the file, or takes values through a merge key. Editing
    in place would change every place that shares it, and replacing it
    would move the anchor's comments; either changes what the person wrote
    somewhere the edit does not name."""
    counts: dict[int, int] = {}
    _containers(doc, counts)
    for section in sections:
        if section not in doc:
            continue
        for node in _nodes(doc[section]):
            if counts.get(id(node), 0) > 1:
                raise ManifestEditError(
                    f"{section} shares part of itself with another place in the manifest "
                    f"through a YAML anchor{_anchor(node)} and alias, so keisaku cannot change "
                    "it without changing the other: write the shared part out in full, or "
                    "make this edit by hand"
                )
            merged = getattr(node, "merge", None) if isinstance(node, CommentedMap) else None
            if merged:
                source = merged[0][1] if isinstance(merged[0], tuple) else merged[0]
                raise ManifestEditError(
                    f"{section} takes values from a YAML anchor{_anchor(source)} through "
                    "a merge key (<<), so keisaku cannot change it without changing the "
                    "anchor: write the values out in full, or make this edit by hand"
                )


_ABSENT = object()


def _require_untouched(before: str, after: str, sections: Collection[str]) -> None:
    """Refuse a result whose values differ from the original's anywhere
    outside `sections`, aliases and merge keys resolved."""
    plain = YAML(typ="safe", pure=True)
    old, new = plain.load(before) or {}, plain.load(after) or {}
    for key in sorted(set(old) | set(new), key=str):
        if key not in sections and old.get(key, _ABSENT) != new.get(key, _ABSENT):
            raise ManifestEditError(
                f"this edit would also change {key}, which it does not name; the manifest "
                "was left as it was, so make this edit by hand"
            )


def _protection(text: str, path: Path) -> KeisakuManifest | None:
    """The manifest as it stands, for its read-only registrations; None when
    it does not parse, in which case the edited result is checked alone."""
    try:
        return parse_manifest(text, path)
    except ValueError:
        return None


def _require_writable(manifest: KeisakuManifest | None, path: Path) -> None:
    """Refuse to replace a manifest that lies inside a folder `manifest`
    registers as read-only."""
    protected = manifest.read_only_source(path) if manifest is not None else None
    if protected is not None:
        raise ManifestEditError(
            f"{protected.registered_id()} is read-only and this manifest is inside it: "
            "keisaku never writes into its folder, so edit the manifest by hand"
        )


def _validate(text: str, path: Path) -> KeisakuManifest:
    try:
        return parse_manifest(text, path)
    except ValueError as exc:
        raise ManifestEditError(_first_error(str(exc))) from exc


def _first_error(message: str) -> str:
    """pydantic's report carries a docs URL and a type tag; the person needs
    the sentence. Keep the 'Value error, ...' line when there is one."""
    for line in message.splitlines():
        line = line.strip()
        if line.startswith("Value error, "):
            return line.removeprefix("Value error, ").split(" [type=")[0]
    return message.splitlines()[0]


def _require_one_project(manifest: KeisakuManifest, project_id: str) -> None:
    """Refuse a project id that no registered project, or more than one,
    answers to (`live.one_project`), judged against `manifest`: the
    document the edit is about to replace, read under the manifest's lock,
    so the check and the write see one revision of the file."""
    try:
        found = one_project(manifest, project_id)
    except ValueError as exc:
        raise ManifestEditError(str(exc)) from exc
    if found is None:
        raise ManifestEditError(f"{project_id!r} is not a project in the manifest")


def _in_document(path: Path, doc: CommentedMap) -> KeisakuManifest:
    """The manifest the round-trip document holds, as it stands mid-edit."""
    return _validate(dump_document(doc), path)


# ── comment carrying ─────────────────────────────────────────────────────────


def _is_block(node: Any) -> bool:
    """A non-empty block-style collection: one whose last child owns the tail
    comment, rather than the line it sits on."""
    return (
        isinstance(node, CommentedMap | CommentedSeq) and len(node) > 0 and not node.fa.flow_style()
    )


def _slot(ca_items: dict[Any, Any], key: Any, index: int) -> tuple[list[Any], int]:
    return ca_items.setdefault(key, [None, None, None, None]), index


def _key_tail(mapping: CommentedMap, key: Any) -> tuple[list[Any], int]:
    """Where the comment that ends `mapping[key]` lives."""
    value = mapping[key]
    return _tail(value) if _is_block(value) else _slot(mapping.ca.items, key, 2)


def _item_tail(seq: CommentedSeq, index: int) -> tuple[list[Any], int]:
    """Where the comment that ends `seq[index]` lives."""
    value = seq[index]
    return _tail(value) if _is_block(value) else _slot(seq.ca.items, index, 0)


def _tail(node: CommentedMap | CommentedSeq) -> tuple[list[Any], int]:
    if isinstance(node, CommentedMap):
        return _key_tail(node, list(node.keys())[-1])
    return _item_tail(node, len(node) - 1)


def _take_trailing(slot: tuple[list[Any], int]) -> str:
    """Split the full-line comments off a tail token and return them; the
    token keeps only its own line's end-of-line comment."""
    holder, index = slot
    token = holder[index]
    if token is None:
        return ""
    head, newline, rest = token.value.partition("\n")
    if not rest:
        return ""
    token.value = head + newline  # in place: a flow sequence shares this token object
    return str(rest)


def _drain_end(node: CommentedMap | CommentedSeq) -> str:
    """Take the comment lines ruamel parked at the END of a block collection
    (and of its last descendants), which is where it puts the lines after a
    flow sequence with no end-of-line comment. Cleared from the node, and
    returned as text with each line's indentation."""
    text = "".join(" " * token.column + token.value for token in node.ca.end or [])
    node.ca.end = []
    if len(node):
        last = node[list(node.keys())[-1]] if isinstance(node, CommentedMap) else node[-1]
        if isinstance(last, CommentedMap | CommentedSeq):
            text = _drain_end(last) + text  # the deeper node's lines print first
    return text


def _give_trailing(slot: tuple[list[Any], int], text: str) -> None:
    """Append full-line comments after the node that owns `slot`."""
    if not text:
        return
    holder, index = slot
    token = holder[index]
    if token is None:
        holder[index] = CommentToken("\n" + text, CommentMark(0), None)
    else:
        token.value = token.value + text


def _take_pre(ca_items: dict[Any, Any], key: Any) -> str:
    """Take the comment lines ruamel parked BEFORE `key` (it does so when the
    node above ends in a flow sequence with no end-of-line comment)."""
    holder = ca_items.get(key)
    if not holder or not holder[1]:
        return ""
    text = "".join(" " * token.column + token.value for token in holder[1])
    holder[1] = None
    return text


def _give_pre(ca_items: dict[Any, Any], key: Any, text: str) -> None:
    """Comment lines that now print just before `key` (ahead of any it had)."""
    if not text:
        return
    holder = ca_items.setdefault(key, [None, None, None, None])
    holder[1] = [CommentToken(text, CommentMark(0), None), *(holder[1] or [])]


def _append_item(parent: CommentedMap, key: Any, value: Any) -> None:
    """Append to `parent[key]`; the comment lines that followed the old last
    item follow the new one. An empty sequence takes the file's convention:
    flow for ids (`members: [a, b]`), block for entries (`families:`)."""
    seq: CommentedSeq = parent[key]
    trailing = _take_trailing(_key_tail(parent, key))
    if not len(seq):
        if isinstance(value, CommentedMap):
            seq.fa.set_block_style()
        else:
            seq.fa.set_flow_style()
    seq.append(value)
    _give_trailing(_key_tail(parent, key), trailing)


def _remove_item(parent: CommentedMap, key: Any, index: int) -> None:
    """Remove `parent[key][index]`; the comment lines that followed it stay in
    place, carried by whatever now precedes them."""
    seq: CommentedSeq = parent[key]
    if seq.fa.flow_style():
        del seq[index]  # a flow sequence's comments sit on its parent's line
        return
    trailing = _take_pre(seq.ca.items, index) + _take_trailing(_item_tail(seq, index))
    del seq[index]
    _close_gap(parent, key, index, trailing)


def _close_gap(parent: CommentedMap, key: Any, index: int, trailing: str) -> None:
    """After `parent[key][index]` was removed from a block sequence, hand the
    comment lines around it to whatever now precedes them: the item before,
    else the new first item (just ahead of it), else (the sequence now
    empty, printed `[]`) the `key:` line's own slot, together with any lines
    parked at the sequence's end."""
    seq: CommentedSeq = parent[key]
    if index > 0:
        _give_trailing(_item_tail(seq, index - 1), trailing)
    elif len(seq):
        _give_pre(seq.ca.items, 0, trailing)
    else:
        seq.fa.set_flow_style()  # an empty block sequence prints as []
        _give_trailing(_key_tail(parent, key), trailing + _drain_end(seq))


def _set_key(mapping: CommentedMap, key: str, value: Any, after: str) -> None:
    """Set `key`, placing a new key right after `after` (or at the end); a key
    appended at the end takes over the trailing comment lines."""
    if key in mapping:
        mapping[key] = value
        return
    keys = list(mapping.keys())
    position = keys.index(after) + 1 if after in keys else len(keys)
    if position < len(keys):
        mapping.insert(position, key, value)
        return
    trailing = _take_trailing(_tail(mapping)) if keys else ""
    mapping[key] = value
    _give_trailing(_tail(mapping), trailing)


def _remove_key(mapping: CommentedMap, key: str) -> None:
    """Remove `key`; its end-of-line comment goes with its line, and the
    comment lines after it stay, carried by the key before it."""
    keys = list(mapping.keys())
    position = keys.index(key)
    lines = _take_pre(mapping.ca.items, key) + _take_trailing(_key_tail(mapping, key))
    del mapping[key]
    mapping.ca.items.pop(key, None)  # ruamel keeps it; a re-added key would revive it
    if position > 0:
        _give_trailing(_key_tail(mapping, keys[position - 1]), lines)
    elif len(keys) > 1:
        _give_pre(mapping.ca.items, keys[1], lines)


def _seq(doc: CommentedMap, key: str, after: str) -> CommentedSeq:
    """`doc[key]`, seated as an empty list after `after` when absent."""
    seq = doc.get(key)
    if seq is None:
        seq = CommentedSeq()
        _set_key(doc, key, seq, after=after)
    return seq  # type: ignore[no-any-return]  # ruamel's map values are Any


# ── a fresh manifest, and registering a project ──────────────────────────────


def new_manifest(path: Path) -> KeisakuManifest:
    """Write the commented starter manifest at `path`, creating its folder.
    Refuses when a file is already there: an existing manifest is someone's
    curation. The folder is created by its resolved path."""
    path = path.expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    with state_edit(path):  # locks the folder the manifest goes into
        if path.exists():
            raise ManifestEditError(f"a manifest already exists at {path}")
        manifest = _validate(FRESH_MANIFEST, path)
        write_atomically(path, FRESH_MANIFEST)
        return manifest


def add_project(
    path: Path,
    project_path: str,
    *,
    project_id: str | None = None,
    contract_path: str | None = None,
    read_only: bool = False,
) -> KeisakuManifest:
    """Append a project entry to the manifest's `projects`, written as given:
    the caller chooses whether the path is relative, absolute, or under `~`.
    Refuses a folder that is already registered, compared after both paths
    are resolved, and a declared id that another entry already registers.
    """
    project_path = project_path.strip()
    if not project_path:
        raise ManifestEditError("a project needs a path")
    item = CommentedMap([("path", project_path)])
    if project_id is not None:
        item["id"] = project_id
    if contract_path is not None:
        item["contract_path"] = contract_path
    if read_only:
        item["read_only"] = True

    def change(doc: CommentedMap) -> None:
        current = _validate(dump_document(doc), path)
        # Judged exactly as it will be saved: a read-only registration
        # ignores its folder's state file, so its ids are its registered id.
        candidate = ProjectEntry(
            path=Path(project_path),
            id=project_id,
            contract_path=Path(contract_path) if contract_path is not None else None,
            read_only=read_only,
        )
        candidate._base = path.expanduser().absolute().parent
        root = candidate.root().resolve()
        for entry in current.projects:
            if entry.root().resolve() == root:
                raise ManifestEditError(f"{entry.path} is already in the manifest")
            if project_id is not None and entry.registered_id() == project_id:
                raise ManifestEditError(f"{entry.path} already registers the id {project_id!r}")
        # A registration that answers to an id another project answers to
        # would make that id address no project at all.
        for work_id in sorted(identity(candidate).answers):
            taken = answering_entries(current, work_id)
            if taken:
                raise ManifestEditError(
                    f"{taken[0].path} already answers to the id {work_id!r}; register this "
                    "project under another id (--id ID)"
                )
        _seq(doc, "projects", after="version")
        _append_item(doc, "projects", item)

    return apply_edit(path, change, sections=("projects",))


# ── the families ─────────────────────────────────────────────────────────────


def _families(doc: CommentedMap) -> CommentedSeq:
    return _seq(doc, "families", after="projects")


def _family(doc: CommentedMap, family_id: str) -> CommentedMap:
    for family in _families(doc):
        if family.get("id") == family_id:
            return family  # type: ignore[no-any-return]  # ruamel's map values are Any
    raise ManifestEditError(f"no family {family_id!r} in the manifest")


def _flow_seq(items: list[str]) -> CommentedSeq:
    seq = CommentedSeq(items)
    seq.fa.set_flow_style()  # the file's convention: members: [a, b]
    return seq


def _roster(family: CommentedMap, key: str) -> CommentedSeq:
    if key not in family:
        _set_key(family, key, _flow_seq([]), after="members" if key == "attached" else "lead")
    return family[key]  # type: ignore[no-any-return]  # ruamel's map values are Any


def _check_name(name: str) -> str:
    name = name.strip()
    if not name:
        raise ManifestEditError("a family needs a name")
    return name


def create_family(
    path: Path, family_id: str, name: str, closeness: str | None = None
) -> KeisakuManifest:
    """Add a family with no members (members join it one judgment at a time)."""
    family_id = family_id.strip()
    if not KEBAB.match(family_id):
        raise ManifestEditError(
            f"family id {family_id!r} must be kebab-case: lowercase letters and digits, "
            "joined by single hyphens"
        )
    name = _check_name(name)
    closeness = closeness.strip() if closeness else None

    def change(doc: CommentedMap) -> None:
        if any(f.get("id") == family_id for f in _families(doc)):
            raise ManifestEditError(f"a family {family_id!r} already exists")
        keys: list[tuple[str, Any]] = [("id", family_id), ("name", name)]
        if closeness:
            keys.append(("closeness", closeness))
        keys.append(("members", _flow_seq([])))
        _append_item(doc, "families", CommentedMap(keys))

    return apply_edit(path, change, sections=("families",))


def rename_family(path: Path, family_id: str, name: str) -> KeisakuManifest:
    """Change a family's display name; its id stays."""
    name = _check_name(name)

    def change(doc: CommentedMap) -> None:
        _family(doc, family_id)["name"] = name

    return apply_edit(path, change, sections=("families",))


def set_closeness(path: Path, family_id: str, closeness: str | None) -> KeisakuManifest:
    """Change the free label for how tightly a family is bound. None or a
    blank label removes the `closeness:` line."""
    closeness = closeness.strip() if closeness else None

    def change(doc: CommentedMap) -> None:
        family = _family(doc, family_id)
        if closeness:
            _set_key(family, "closeness", closeness, after="name")
        elif "closeness" in family:
            _remove_key(family, "closeness")

    return apply_edit(path, change, sections=("families",))


def set_lead(path: Path, family_id: str, lead: str | None) -> KeisakuManifest:
    """Name the family's lead (one of its members), or None for a family of
    peers, which removes the `lead:` line."""

    def change(doc: CommentedMap) -> None:
        family = _family(doc, family_id)
        if lead is None:
            if "lead" in family:
                _remove_key(family, "lead")
            return
        if lead not in family.get("members", []):
            raise ManifestEditError(f"lead {lead!r} is not a member of {family_id}")
        _require_one_project(_in_document(path, doc), lead)
        _set_key(family, "lead", lead, after="closeness" if "closeness" in family else "name")

    return apply_edit(path, change, sections=("families",))


def _home_of(doc: CommentedMap, project_id: str) -> CommentedMap | None:
    for family in _families(doc):
        if project_id in family.get("members", []) or project_id in family.get("attached", []):
            return family  # type: ignore[no-any-return]  # ruamel's map values are Any
    return None


def _take_out(family: CommentedMap, project_id: str) -> None:
    """Remove a project from a family's members or attached. The lead never
    leaves by side effect: name another lead, or none, first."""
    if family.get("lead") == project_id:
        raise ManifestEditError(
            f"{project_id} is the lead of {family['id']} — name another lead (or none) there first"
        )
    for key in ("members", "attached"):
        roster = family.get(key, [])
        if project_id in roster:
            _remove_item(family, key, list(roster).index(project_id))


def add_member(path: Path, family_id: str, project_id: str) -> KeisakuManifest:
    """Put a project in a family. Exactly one registered project must
    answer to the id, matched exactly, never fuzzily, judged against the
    file being edited. A project is in one family at most, so a project
    that is elsewhere moves: it leaves its old family."""

    def change(doc: CommentedMap) -> None:
        _require_one_project(_in_document(path, doc), project_id)
        family = _family(doc, family_id)
        home = _home_of(doc, project_id)
        if home is family:
            raise ManifestEditError(f"{project_id} is already in {family_id}")
        if home is not None:
            _take_out(home, project_id)
        _roster(family, "members")
        _append_item(family, "members", project_id)

    return apply_edit(path, change, sections=("families",))


def remove_member(path: Path, family_id: str, project_id: str) -> KeisakuManifest:
    """Take a project out of a family (a member or an attached project); it
    belongs to no family afterwards. The lead cannot leave until another
    lead, or none, is named.

    This is the one family edit that does not ask which project answers to
    the id: it removes the roster entry as written, so an id that no
    project, or more than one, answers to can still be cleaned out of a
    roster, and nothing is attributed to any project."""

    def change(doc: CommentedMap) -> None:
        family = _family(doc, family_id)
        if _home_of(doc, project_id) is not family:
            raise ManifestEditError(f"{project_id} is not in {family_id}")
        _take_out(family, project_id)

    return apply_edit(path, change, sections=("families",))


def delete_family(path: Path, family_id: str) -> KeisakuManifest:
    """Delete a family with no members and nothing attached. The family's own
    lines go; the comment lines that followed it stay where they were."""

    def change(doc: CommentedMap) -> None:
        family = _family(doc, family_id)
        if family.get("members") or family.get("attached"):
            raise ManifestEditError(f"{family_id} still has members — remove them first")
        families = _families(doc)
        index = next(i for i, f in enumerate(families) if f is family)
        trailing = (
            _take_pre(families.ca.items, index)
            + _take_trailing(_item_tail(families, index))
            + _drain_end(family)
        )
        del families[index]
        _close_gap(doc, "families", index, trailing)

    return apply_edit(path, change, sections=("families",))


# ── the companion keys on a project entry ────────────────────────────────────


def _project_item(doc: CommentedMap, manifest: KeisakuManifest, work_id: str) -> CommentedMap:
    """The `projects:` item whose record carries `work_id`, found by the
    project's id the way every write finds its home (`live.home_entry`), and
    matched to the YAML by its declared path."""
    try:
        entry = home_entry(manifest, work_id)
    except ValueError as exc:
        raise ManifestEditError(str(exc)) from exc
    if entry is None:
        raise ManifestEditError(f"{work_id!r} is not a project in the manifest")
    # The entry came from this very document, so its item is there.
    return next(  # type: ignore[no-any-return]  # ruamel's map values are Any
        item for item in doc["projects"] if Path(str(item.get("path"))) == entry.path
    )


def _check_role(role: str) -> str:
    if role not in ROLES:
        raise ManifestEditError(f"role must be one of {', '.join(ROLES)}")
    return role


def _edit_project(
    path: Path,
    work_id: str,
    change: Callable[[CommentedMap], None],
    check: Callable[[CommentedMap], None] | None = None,
) -> KeisakuManifest:
    def apply(doc: CommentedMap) -> None:
        item = _project_item(doc, _in_document(path, doc), work_id)
        if check is not None:
            check(doc)
        change(item)

    return apply_edit(path, apply, sections=("projects",))


def set_companion(path: Path, work_id: str, target: str, role: str) -> KeisakuManifest:
    """Make a project a companion of `target` (a project id or
    `family:<id>`) with `role`. Changes those two keys on that one project
    entry and nothing else."""
    _check_role(role)
    target = target.strip()

    def change(item: CommentedMap) -> None:
        _set_key(item, "companion_of", target, after="id")
        _set_key(item, "role", role, after="companion_of")

    def check(doc: CommentedMap) -> None:
        # A family target is checked by the manifest's own validation.
        if not target.startswith(FAMILY_TARGET) and KEBAB.match(target):
            _require_one_project(_in_document(path, doc), target)

    return _edit_project(path, work_id, change, check)


def clear_companion(path: Path, work_id: str) -> KeisakuManifest:
    """The project is no longer a companion: its companion keys go."""

    def change(item: CommentedMap) -> None:
        if "companion_of" not in item:
            raise ManifestEditError(f"{work_id} is not a companion")
        if "companion_url" in item:
            _remove_key(item, "companion_url")
        for key in ("companion_of", "role"):  # the manifest holds both or neither
            _remove_key(item, key)

    return _edit_project(path, work_id, change)


def set_companion_role(path: Path, work_id: str, role: str) -> KeisakuManifest:
    """Change a companion's role: what the link it puts on its parent says
    it is."""
    _check_role(role)

    def change(item: CommentedMap) -> None:
        if "companion_of" not in item:
            raise ManifestEditError(f"{work_id} is not a companion — set companion_of first")
        item["role"] = role

    return _edit_project(path, work_id, change)


# ── the vocabularies ─────────────────────────────────────────────────────────


def set_vocabularies(
    path: Path,
    *,
    types: dict[str, str] | None = None,
    themes: dict[str, dict[str, str]] | None = None,
) -> KeisakuManifest:
    """Replace the type vocabulary, the theme vocabulary, or both, in one
    validated edit. A level left as None is untouched. A theme is
    `{"label": ..., "description": ...}`, the description optional. The
    file's comments stay where they were (`_replace_mapping`): entries that
    survive keep their place, and new ones follow the last."""

    def change(doc: CommentedMap) -> None:
        if types is not None:
            _replace_mapping(doc, "types", types)
        if themes is not None:
            _replace_mapping(doc, "themes", themes)

    edited = [name for name, value in (("types", types), ("themes", themes)) if value is not None]
    return apply_edit(path, change, sections=edited)


def _block_map(value: dict[str, Any]) -> CommentedMap:
    return CommentedMap(
        (key, _block_map(item) if isinstance(item, dict) else item) for key, item in value.items()
    )


def _replace_mapping(parent: CommentedMap, key: str, value: dict[str, Any]) -> None:
    """Make `parent[key]` hold exactly `value`, editing the mapping in place
    so that its comments stay where they were: an entry that survives keeps
    its line, its end-of-line comment, and its place; a new entry lands
    after the last one, ahead of the comment lines that followed it; a
    removed entry's following lines pass to the entry before it. A nested
    mapping (a theme's label and description) is edited the same way. A
    mapping emptied prints `{}`, its following lines kept after it. An
    absent `key` is added at the end of `parent`."""
    current = parent.get(key)
    if key not in parent:
        _set_key(parent, key, _block_map(value), after="")
        return
    if not isinstance(current, CommentedMap) or not len(current) or not value:
        # The node changes shape (to or from `{}`): the comment lines after
        # it move from its last line to its new last line.
        trailing = _take_trailing(_key_tail(parent, key))
        if isinstance(current, CommentedMap) and len(current):
            trailing += _drain_end(current)
        parent[key] = _block_map(value)
        if not value:
            parent[key].fa.set_flow_style()
        _give_trailing(_key_tail(parent, key), trailing)
        return
    for name, item in value.items():
        if isinstance(item, dict) and name in current:
            _replace_mapping(current, name, item)
        elif name in current:
            current[name] = item
        else:
            last = list(current.keys())[-1]
            _set_key(current, name, _block_map(item) if isinstance(item, dict) else item, last)
    for name in [name for name in current if name not in value]:
        _remove_key(current, name)
