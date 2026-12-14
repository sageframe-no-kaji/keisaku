"""The families editor, `/families`.

Every family in the manifest with its name, closeness, lead, members and
attached projects, and every project in no family. Each control is one
judgment on one family; it writes through `manifest_edit` (round-trip,
validated, atomic, the file's comments kept) and the whole fragment
re-renders, because a move changes two families and the list of projects
with none at once. A refusal answers 422 with the same fragment and the
sentence on top; the file was not touched.

Membership is read from the manifest, never from compose-time stamps, and
ids match exactly. Adding a member and naming a lead are refused unless
exactly one registered project answers to the id; the manifest editor
checks that against the file it is about to replace. Taking an id out of a
family is allowed whatever answers to it, so an id that has come to name
two projects, or none, can be cleaned out of a roster. Names come from the cold read of the projects
(`status_projection.cold_members`): identity only, no state-summary parse,
so a write answers quickly. Which projects are attached to a lead stays a
text edit in the manifest.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse

from keisaku import clock, manifest_edit
from keisaku.manifest import FamilyEntry, KeisakuManifest
from keisaku.status_page import PageLevels
from keisaku.status_projection import cold_members
from keisaku.web.common import TEMPLATES, ManifestHolder


@dataclass
class Member:
    """A family roster entry: the id as written, and the project's name, or
    None when no manifest project carries the id (shown flagged, never
    guessed at)."""

    id: str
    name: str | None


@dataclass
class Card:
    """One family as the editor shows it."""

    family: FamilyEntry
    members: list[Member]
    attached: list[Member]
    free: list[Member]  # projects in no family: the first group in the add select
    moves: list[tuple[str, list[Member]]] = field(default_factory=list)  # (family name, projects)

    @property
    def empty(self) -> bool:
        return not self.members and not self.attached


def _by_name(members: list[Member]) -> list[Member]:
    return sorted(members, key=lambda m: ((m.name or m.id).casefold(), m.id))


def families_context(
    manifest: KeisakuManifest, *, saved: str | None = None, error: str | None = None
) -> dict[str, Any]:
    """The fragment's context: one card per family in manifest order, the
    projects in no family by name, the counts, and the note or the
    refusal."""
    names = {r.id: r.name for r in cold_members(manifest)}
    home = {project: f.id for f in manifest.families for project in f.all_members()}
    unfamilied = _by_name([Member(i, n) for i, n in names.items() if i not in home])

    def roster(ids: list[str]) -> list[Member]:
        return [Member(i, names.get(i)) for i in ids]

    cards = []
    for family in manifest.families:
        moves: list[tuple[str, list[Member]]] = []
        for other in manifest.families:
            # Another family's lead cannot move until that family names
            # another lead, so it is not offered.
            movable = [m for m in roster(other.all_members()) if m.name and m.id != other.lead]
            if other.id != family.id and movable:
                moves.append((other.name, _by_name(movable)))
        cards.append(
            Card(
                family=family,
                members=roster(family.members),
                attached=roster(family.attached),
                free=unfamilied,
                moves=moves,
            )
        )
    return {
        "cards": cards,
        "unfamilied": unfamilied,
        "projects_count": len(names),
        "levels": PageLevels.from_manifest(manifest),
        "saved": saved,
        "error": error,
        "generated_at": clock.stamp(),
    }


def register(app: FastAPI, holder: ManifestHolder) -> None:
    """Mount `/families` and its judgment routes."""

    def fragment(request: Request, context: dict[str, Any], status: int = 200) -> Any:
        return TEMPLATES.TemplateResponse(request, "_families.html", context, status_code=status)

    def judge(request: Request, act: Callable[[], KeisakuManifest], saved: str) -> Any:
        # The fragment is read from the file as it is after the edit, not
        # from the manifest the edit returned: another edit may have landed
        # since, and the file is the one source.
        try:
            act()
        except manifest_edit.ManifestEditError as exc:
            return fragment(request, families_context(holder.current(), error=str(exc)), 422)
        return fragment(request, families_context(holder.current(), saved=saved))

    def known(family_id: str) -> None:
        if all(f.id != family_id for f in holder.current().families):
            raise HTTPException(status_code=404, detail=f"unknown family: {family_id!r}")

    @app.get("/families", response_class=HTMLResponse)
    def families_page(request: Request) -> Any:
        return TEMPLATES.TemplateResponse(
            request, "families.html", families_context(holder.current())
        )

    @app.post("/families", response_class=HTMLResponse)
    def create(
        request: Request,
        family_id: str = Form("", alias="id"),
        name: str = Form(""),
        closeness: str = Form(""),
    ) -> Any:
        return judge(
            request,
            lambda: manifest_edit.create_family(holder.path, family_id, name, closeness or None),
            f"created {family_id.strip()}",
        )

    @app.post("/families/{family_id}/name", response_class=HTMLResponse)
    def rename(request: Request, family_id: str, name: str = Form("")) -> Any:
        known(family_id)
        return judge(
            request,
            lambda: manifest_edit.rename_family(holder.path, family_id, name),
            f"{family_id} is named {name.strip()}",
        )

    @app.post("/families/{family_id}/closeness", response_class=HTMLResponse)
    def closeness(request: Request, family_id: str, closeness: str = Form("")) -> Any:
        known(family_id)
        label = closeness.strip()
        return judge(
            request,
            lambda: manifest_edit.set_closeness(holder.path, family_id, label or None),
            f"{family_id} is {label}" if label else f"{family_id}: no closeness",
        )

    @app.post("/families/{family_id}/lead", response_class=HTMLResponse)
    def lead(request: Request, family_id: str, lead: str = Form("")) -> Any:
        known(family_id)
        chosen = lead.strip() or None
        word = holder.levels().lower("lead")
        return judge(
            request,
            lambda: manifest_edit.set_lead(holder.path, family_id, chosen),
            f"{family_id}: {word} {chosen}" if chosen else f"{family_id}: no {word}",
        )

    @app.post("/families/{family_id}/members", response_class=HTMLResponse)
    def add(request: Request, family_id: str, work_id: str = Form("")) -> Any:
        known(family_id)
        manifest = holder.current()
        if not work_id:
            return fragment(
                request, families_context(manifest, error="choose a project to add"), 422
            )
        old = next((f.id for f in manifest.families if work_id in f.all_members()), None)
        note = (
            f"moved {work_id} from {old} to {family_id}"
            if old
            else f"added {work_id} to {family_id}"
        )
        return judge(
            request,
            lambda: manifest_edit.add_member(holder.path, family_id, work_id),
            note,
        )

    @app.post("/families/{family_id}/remove", response_class=HTMLResponse)
    def remove(request: Request, family_id: str, work_id: str = Form("")) -> Any:
        known(family_id)
        return judge(
            request,
            lambda: manifest_edit.remove_member(holder.path, family_id, work_id),
            f"took {work_id} out of {family_id}",
        )

    @app.post("/families/{family_id}/delete", response_class=HTMLResponse)
    def delete(request: Request, family_id: str) -> Any:
        known(family_id)
        return judge(
            request,
            lambda: manifest_edit.delete_family(holder.path, family_id),
            f"deleted {family_id}",
        )
