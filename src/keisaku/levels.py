"""The tag levels at compose: each project's types, themes, and door checked
against the manifest's vocabularies, and a companion of a project given its
parent's.

A level the manifest does not declare accepts any id. Once the manifest
declares a vocabulary, an id outside it is drift: flagged in the ledger's
`levels` list and left out of the composed record, so no projection carries
an id its vocabulary cannot name. The state file keeps what was written. The
editorial write path refuses unknown ids, so what this catches is a hand edit
or a value written before the vocabulary existed.

A companion of a project is never a row of its own in the feed and has no
classification of its own: it takes its parent's types, themes, and door. A
companion of a family keeps its own. A companion whose parent cannot be
resolved carries none; the graph ledger says why.

Families need no check here: the manifest validates them when it loads, and
the aggregate flags a declared member that has no record.
"""

from collections.abc import Iterable, Mapping
from typing import Any

from keisaku.manifest import FAMILY_TARGET, KeisakuManifest
from keisaku.models import WorkRecord


def records_by_id(records: Iterable[WorkRecord]) -> dict[str, list[WorkRecord]]:
    """Every record under its id, in union order."""
    found: dict[str, list[WorkRecord]] = {}
    for record in records:
        found.setdefault(record.id, []).append(record)
    return found


def companion_parent(
    record: WorkRecord, parents: Mapping[str, list[WorkRecord]]
) -> WorkRecord | None:
    """The one project a companion of a project belongs to: exactly one
    record carries the target id, it is not the companion itself, and it is
    not a companion in turn. None for a family target or an unresolved one.
    """
    target = record.companion_of
    if target is None or target.startswith(FAMILY_TARGET):
        return None
    candidates = parents.get(target, [])
    if len(candidates) != 1:
        return None
    parent = candidates[0]
    if parent is record or parent.companion_of is not None:
        return None
    return parent


def _known(
    values: list[str], vocabulary: Mapping[str, Any], axis: str, work_id: str, issues: list[str]
) -> list[str]:
    """The ids of `values` the vocabulary declares, in order, each once.
    Every other id is flagged."""
    kept: list[str] = []
    for value in values:
        if value not in vocabulary:
            issues.append(f"unknown-{axis}: {work_id} ({value})")
        elif value not in kept:
            kept.append(value)
    return kept


def _inherits(record: WorkRecord) -> bool:
    """A companion of a project, which takes its classification from it."""
    target = record.companion_of
    return target is not None and not target.startswith(FAMILY_TARGET)


def classify(manifest: KeisakuManifest, records: list[WorkRecord], issues: list[str]) -> None:
    """Stamp the in-memory records once for every projection: unknown ids
    flagged into `issues` and dropped, then each companion of a project
    given its parent's types, themes, and door."""
    door_ids = set(manifest.door_ids())
    for record in records:
        if _inherits(record):
            continue  # its own ids are replaced by its parent's below
        if manifest.types:
            record.types = _known(record.types, manifest.types, "type", record.id, issues)
        if manifest.themes:
            record.themes = _known(record.themes, manifest.themes, "theme", record.id, issues)
        if door_ids and record.door is not None and record.door not in door_ids:
            issues.append(f"unknown-door: {record.id} ({record.door})")
            record.door = None

    parents = records_by_id(records)
    for record in records:
        if not _inherits(record):
            continue
        parent = companion_parent(record, parents)
        record.types = list(parent.types) if parent else []
        record.themes = list(parent.themes) if parent else []
        record.door = parent.door if parent else None
