"""The editorial write path: the one way a judgment reaches a state file.

Every face that writes a judgment (the dashboard, the command line, the agent
tool) writes through here. The introspected ownership map is the permission
model: derived fields refuse writes; editorial and override fields accept
them. A None or empty value withdraws the judgment, which is then absent
until judged again; `id` and `name`, which every record carries, fall back
to the identity the derivation gives the project instead. The record is
validated through the model before anything persists.

What the model cannot know, this enforces against the manifest. Type,
theme, and door ids must be in the manifest's vocabularies when it declares
any, and a project holds at most three types and three themes. A read-only
project is never written. A companion is never a row of its own, so it takes
no visibility judgment, and a companion of a project takes its door and
classification from its parent; a withdrawal is always allowed.

The writer reads the records it persists from the state file itself, never
from a feed. A feed's records carry the live overlay's derived headline, and
persisting one would save that headline as if it were authored.
"""

from collections.abc import Callable
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from keisaku import clock
from keisaku.live import answering_entries, home_entry, identity, identity_of, one_project
from keisaku.manifest import KeisakuManifest, ProjectEntry, check_tag_ids, load_manifest
from keisaku.models import (
    SPEC_VERSION,
    Ownership,
    WorkRecord,
    field_key,
    is_empty_declaration,
    ownership_map,
)
from keisaku.refresh import derive_entry_record
from keisaku.statefile import (
    StateFileError,
    lost_in_rewrite,
    read_state_file,
    read_state_for_rewrite,
    read_works,
    state_edit,
    state_file_path,
    write_state_file,
)

# The tag levels whose ids are checked against a manifest vocabulary.
TAG_FIELDS = ("types", "themes")

_UNSET: Any = object()

# What `write_tags` takes for an axis to leave as it is.
UNCHANGED: Any = _UNSET


def _withdrawn(value: Any) -> bool:
    return value is None or is_empty_declaration(value)


def _home(manifest: KeisakuManifest, work_id: str, root: Path | None) -> ProjectEntry:
    """The writable manifest entry whose state file carries `work_id`
    (`live.home_entry`), narrowed to the registration at `root` when the
    caller names the folder too."""
    entry = home_entry(manifest, work_id, root)
    if entry is None:
        for answering in answering_entries(manifest, work_id):
            # A state file that cannot be read carries no id at all; say so
            # rather than suggest a refresh, which leaves it as it is too.
            try:
                read_state_file(state_file_path(answering.root()))
            except StateFileError as exc:
                raise ValueError(f"{exc}; it is left as it is, for you to repair") from exc
        for awaiting in answering_entries(manifest, work_id):
            known = identity(awaiting)
            if work_id in known.live and work_id not in known.persisted and known.persisted:
                raise ValueError(
                    f"{awaiting.path} answers to {work_id!r}, but its state file still carries "
                    f"{', '.join(map(repr, sorted(known.persisted)))}. Run `keisaku refresh` "
                    "first; then write by the new id"
                )
        for declaring in manifest.projects:
            kept = sorted(identity(declaring).persisted - {work_id})
            if declaring.id == work_id and kept and declaring.root_problem() is None:
                raise ValueError(
                    f"{work_id!r} is the id {declaring.path} declares, but its state file "
                    f"still carries {kept[0]!r}: an id judgment, or an id declared before "
                    "keisaku recorded declarations as such. Run "
                    f"`keisaku set {kept[0]} id null --path {declaring.root()}` to give it "
                    "its declared id"
                )
        where = f" in {root}" if root is not None else ""
        raise ValueError(
            f"no state file{where} carries {work_id!r} — if it is a manifest project, "
            "refresh it first; the overview lists every project"
        )
    if entry.read_only:
        raise ValueError(f"{work_id} is read-only: keisaku never writes into its folder")
    return entry


def _check_door_field(manifest: KeisakuManifest, field: str, value: Any) -> None:
    if field == "featured":
        if value is not None and not isinstance(value, bool):
            raise ValueError("featured must be true or false")
    elif value is not None and manifest.doors and value not in manifest.door_ids():
        raise ValueError(
            f"door {value} is not in the manifest's doors: {', '.join(manifest.door_ids())}"
        )


def _check_edge_ids(manifest: KeisakuManifest, edges: list[Any]) -> None:
    """Refuse an edge that names, as its target or as `articulated_in`, an
    id more than one registered project answers to: the edge cannot say
    which project it means. An id no project answers to is left to the
    drift report's dangling-edge flag, as it always was."""
    for edge in edges:
        if not isinstance(edge, dict):
            continue  # the model refuses it
        for key in ("target", "articulated_in"):
            named = edge.get(key)
            if isinstance(named, str):
                try:
                    one_project(manifest, named)
                except ValueError as exc:
                    raise ValueError(f"relationships: the {key} {exc}") from exc


def _inherits_from_parent(entry: ProjectEntry) -> bool:
    """A companion of a project (not of a family) takes its door and its
    classification from that project."""
    return entry.companion_of is not None and entry.companion_family() is None


def write_editorial(
    manifest: KeisakuManifest,
    work_id: str,
    field: str,
    value: Any = None,
    *,
    root: Path | None = None,
) -> str:
    """Write one judgment into `work_id`'s state file, and return the id
    the record carries afterwards (another one after a write to `id`).

    Raises ValueError on an unknown field, a derived field, a project with no
    state file, a read-only project, an id more than one project answers to,
    a value the manifest's rules refuse, or a value the record model
    rejects. A None or empty value withdraws the judgment. `root`, a
    project folder, picks the registration at that folder among the ones
    that answer to the id.
    """
    if field in TAG_FIELDS:
        return write_tags(manifest, work_id, root=root, **{field: value})

    ownership = ownership_map()
    if field not in ownership:
        writable = sorted(n for n, o in ownership.items() if o is not Ownership.DERIVED)
        raise ValueError(f"unknown field {field!r} — writable fields: {', '.join(writable)}")
    if ownership[field] is Ownership.DERIVED:
        raise ValueError(
            f"{field!r} is derived — regeneration owns it, and hand values are "
            "overwritten by design; editorial and override fields accept writes"
        )

    def judged(current: KeisakuManifest, entry: ProjectEntry) -> dict[str, Any]:
        if not _withdrawn(value):
            if field == "visibility" and entry.companion_of is not None:
                raise ValueError(
                    f"{work_id} is a companion of {entry.companion_of} — companions never "
                    "appear in the feed by themselves, so visibility is not a judgment to make here"
                )
            if field == "door" and _inherits_from_parent(entry):
                raise ValueError(f"{work_id} inherits its door from {entry.companion_of}")
        if field in {"door", "featured"}:
            _check_door_field(current, field, value)
        if field == "relationships" and isinstance(value, list):
            _check_edge_ids(current, value)
        return {field: value}

    return _write(manifest, work_id, root, judged)


def write_tags(
    manifest: KeisakuManifest,
    work_id: str,
    *,
    types: Any = _UNSET,
    themes: Any = _UNSET,
    root: Path | None = None,
) -> str:
    """Judge a project's types, themes, or both, in one write, and return
    the id the record carries. Each list holds at most three distinct ids,
    checked against the manifest's vocabulary when it declares one. None or
    an empty list withdraws the judgment."""
    if types is _UNSET and themes is _UNSET:
        raise ValueError("supply a types or themes judgment")

    def judged(current: KeisakuManifest, entry: ProjectEntry) -> dict[str, Any]:
        updates: dict[str, Any] = {}
        for field, value, vocabulary in (
            ("types", types, current.types),
            ("themes", themes, current.themes),
        ):
            if value is not _UNSET:
                updates[field] = (
                    None if _withdrawn(value) else check_tag_ids(value, vocabulary, field)
                )
        if _inherits_from_parent(entry) and any(v is not None for v in updates.values()):
            raise ValueError(
                f"{work_id} is a companion of {entry.companion_of}; judge its parent's "
                "types and themes instead"
            )
        return updates

    return _write(manifest, work_id, root, judged)


def _write(
    manifest: KeisakuManifest,
    work_id: str,
    root: Path | None,
    judged: Callable[[KeisakuManifest, ProjectEntry], dict[str, Any]],
) -> str:
    """Resolve `work_id` to the one project that answers to it, check the
    judgment against the manifest, and write it, all under the manifest's
    lock and against the manifest as it stands on disk then: the one
    revision every manifest editor also judges ids against, so no edit can
    give the id a second home between the check and the write. A manifest
    built in memory, with no file, is used as given."""
    origin = manifest.origin()
    if origin is None:
        entry = _home(manifest, work_id, root)
        return _update_fields(manifest, entry, work_id, judged(manifest, entry))
    with state_edit(origin):
        current = load_manifest(origin)
        entry = _home(current, work_id, root)
        updates = judged(current, entry)
        return _update_fields(current, entry, work_id, updates)


def _derived_identity(entry: ProjectEntry, target: dict[str, Any], field: str) -> Any:
    """What a withdrawn `id` or `name` falls back to: the identity the
    derivation gives the project. Every record carries both, so withdrawing
    the judgment restores this rather than leaving the record without one.
    For the id that is the manifest entry's declared `id`, when it has one,
    since the refresh seats it; otherwise the default the last refresh
    recorded; and, for a record with no recorded default, a fresh
    derivation's value. The writer records the value as the field's
    default (`_record_default`), so every later refresh and live read takes
    the field from its source again.
    """
    if field == "id" and entry.id is not None:
        return entry.id
    provenance = target.get(field_key("provenance"))
    defaults = provenance.get("derived_defaults") if isinstance(provenance, dict) else None
    if isinstance(defaults, dict) and field in defaults:
        return defaults[field]
    return getattr(derive_entry_record(entry), field)


def _record_default(target: dict[str, Any], field: str, value: Any) -> None:
    """Record `value` as `field`'s derived default on a raw record, so the
    merge reads the field as derived, not judged: equal to its recorded
    default, it is replaced by every later derivation. A record with no
    provenance (one written by hand) gets one that records only this."""
    key = field_key("provenance")
    provenance = target.get(key)
    if not isinstance(provenance, dict):
        provenance = target[key] = {
            "generated_at": clock.stamp(),
            "generator_version": str(SPEC_VERSION),
        }
    defaults = provenance.get("derived_defaults")
    if not isinstance(defaults, dict):
        defaults = provenance["derived_defaults"] = {}
    defaults[field] = value


def _require_identity_after(
    manifest: KeisakuManifest, entry: ProjectEntry, works: list[Any], written: str
) -> None:
    """Refuse a change of id that would leave the project answering to an
    id another registered project answers to, judged by every id the
    project will answer to once the records are saved, the live read's
    included: an id equal to the recorded default reads as derived, so the
    live read gives the project its declared or folder id instead. And
    refuse one the project would not keep in a live read, since the next
    write by it would wait for a refresh."""
    after = identity_of(entry, [work for work in works if isinstance(work, dict)])
    mine = entry.root().resolve()
    for work_id in sorted(after.answers):
        taken = [
            other
            for other in answering_entries(manifest, work_id)
            if other.root().resolve() != mine
        ]
        if taken:
            raise ValueError(
                f"{taken[0].path} already answers to the id {work_id!r}, and this change would "
                f"give {entry.path} that id too; choose an id no other project answers to"
            )
    if written not in after.live:
        raise ValueError(
            f"{written!r} is the id {entry.path} would derive anyway, so it would answer to "
            f"{', '.join(map(repr, sorted(after.live)))} instead; withdraw the id judgment "
            "(null) to follow the manifest"
        )


def _update_fields(
    manifest: KeisakuManifest,
    entry: ProjectEntry,
    work_id: str,
    updates: dict[str, Any],
) -> str:
    """Apply `updates` to the one record in the entry's state file that
    carries `work_id`, validate every record in the file, and write it back.
    The records come from the file, under its lock; when the project and
    the manifest share a real folder, that is the manifest's lock, already
    held (`state_edit`). Returns the id the written record carries.

    A write that gives the record an id another registered project already
    answers to is refused: it would leave that id addressing no project."""
    path = state_file_path(entry.root())
    manifest.require_writable_source(path)
    with state_edit(path):
        works = read_works(read_state_for_rewrite(path))
        targets = [w for w in works if isinstance(w, dict) and w.get("id") == work_id]
        if len(targets) != 1:
            raise ValueError(f"expected one record for {work_id!r}; found {len(targets)}")
        target = targets[0]
        for field, value in updates.items():
            key = field_key(field)
            if not _withdrawn(value):
                target[key] = value
            elif WorkRecord.model_fields[field].is_required():
                target[key] = _derived_identity(entry, target, field)
                _record_default(target, field, target[key])
            else:
                target.pop(key, None)
        fields = ", ".join(map(repr, updates))
        try:
            records = [WorkRecord.model_validate(work) for work in works]
        except ValidationError as exc:
            raise ValueError(f"invalid value for {fields}: {exc}") from exc
        if "id" in updates:
            _require_identity_after(manifest, entry, works, str(target["id"]))
        # The model ignores a key it does not declare inside a link, an
        # image or an edge, so a value carrying one would be written
        # without it. The rest of the file passed the same check on reading.
        dropped, _ = lost_in_rewrite(target, records[works.index(target)])
        if dropped:
            raise ValueError(
                f"invalid value for {fields}: keisaku does not know the key "
                f"{', '.join(map(repr, dropped))}, so it would not keep it"
            )
        write_state_file(path, records)
        return str(target["id"])
