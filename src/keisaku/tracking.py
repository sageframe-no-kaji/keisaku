"""Stop tracking: remove one project's registration from the manifest.

Removal is a judgment about the manifest, never about the project: the
project's folder and its state file stay exactly as they were. It is refused
while anything still depends on the project (a family that holds it, a
companion that points at it, a relationship that names it) and when the
registration is ambiguous (several entries answer to the id by any route,
`live.answering_entries`, or one entry carries several records or an
unreadable one). The person resolves those first. A project whose folder no
longer exists, or cannot be read, is found by the id it was registered under
(its declared `id`, else its folder's) and removed like any other.

`stop_target` explains a removal before it happens; `stop_tracking` performs
it, checking again under the manifest's lock against the revision the person
confirmed.
"""

from dataclasses import dataclass
from pathlib import Path

from ruamel.yaml.comments import CommentedMap

from keisaku import manifest_edit
from keisaku.aggregate import DriftReport
from keisaku.live import answering_entries
from keisaku.manifest import KeisakuManifest, ProjectEntry, parse_manifest
from keisaku.models import NarrativeEdge, WorkRecord
from keisaku.status_projection import entry_members


@dataclass(frozen=True)
class Registration:
    """The manifest entry a removal would take out: its declared path, as
    written, and its position in `projects`."""

    source: str
    index: int


def _cold_members(entry: ProjectEntry, drift: DriftReport) -> list[WorkRecord]:
    """One entry's records read cold (identity and judgments, no hot layer),
    or the pending row carrying its registered id when its folder holds no
    readable record yet, so a project registered but never refreshed can
    still be found and removed."""
    return [record for record, _ in entry_members(entry, drift, live=False)]


def stop_target(manifest: KeisakuManifest, work_id: str) -> Registration:
    """The one registration a removal of `work_id` would take out. Raises
    ManifestEditError naming what must be resolved first when the
    registration is ambiguous or something depends on the project."""
    matches: list[Registration] = []
    records: list[WorkRecord] = []
    answering = answering_entries(manifest, work_id)
    for index, entry in enumerate(manifest.projects):
        answers = any(entry is other for other in answering)
        if entry.root_problem() is not None:
            # A folder that is gone, or cannot be read, has no records to
            # read; its registration answers to the id it was registered
            # under, so it can still be removed.
            if answers:
                matches.append(Registration(str(entry.path), index))
            continue
        drift = DriftReport()
        members = _cold_members(entry, drift)
        records.extend(members)
        if not answers:
            continue
        if len(members) != 1 or any("unreadable-state-file" in issue for issue in drift.missing):
            raise manifest_edit.ManifestEditError(
                f"{entry.path} contains multiple or unreadable projects. "
                "Resolve the registration before removing a single project."
            )
        matches.append(Registration(str(entry.path), index))

    if not matches:
        raise manifest_edit.ManifestEditError(f"No registered project matches {work_id!r}.")
    if len(matches) != 1:
        raise manifest_edit.ManifestEditError(
            f"Several entries register {work_id!r}. Resolve the duplicate registrations first."
        )
    for family in manifest.families:
        if work_id in family.all_members():
            raise manifest_edit.ManifestEditError(
                f"Remove {work_id} from the {family.name} family first."
            )
    for entry in manifest.projects:
        if entry.companion_of == work_id:
            raise manifest_edit.ManifestEditError(
                f"{entry.path} is a companion of {work_id}. Reassign or detach the companion first."
            )
    for record in records:
        if record.id == work_id:
            continue
        for edge in record.relationships:
            if edge.target == work_id or (
                isinstance(edge, NarrativeEdge) and edge.articulated_in == work_id
            ):
                raise manifest_edit.ManifestEditError(
                    f"{record.id} refers to {work_id} in its relationships. "
                    "Update that relationship first."
                )
    return matches[0]


def stop_tracking(path: Path, work_id: str, revision: str, source: str) -> KeisakuManifest:
    """Remove `work_id`'s registration from the manifest at `path`.

    `revision` is the SHA-256 of the manifest as the person saw it when they
    confirmed, and `source` the registration's declared path as shown then:
    if either has changed, nothing is removed. Every dependency is checked
    again under the lock. The project's own folder is never touched.
    """

    def change(doc: CommentedMap) -> None:
        current = parse_manifest(manifest_edit.dump_document(doc), path)
        target = stop_target(current, work_id)
        if target.source != source:
            raise manifest_edit.ManifestEditError(
                "The project's registration changed. Review it again."
            )
        manifest_edit._remove_item(doc, "projects", target.index)

    return manifest_edit.apply_edit(
        path, change, sections=("projects",), expected_revision=revision
    )
