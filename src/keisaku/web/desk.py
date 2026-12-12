"""The desk, `/desk`: every project in one table, for judgments made across
the whole body of work.

The rows are the status projection's membership. Each row carries the
judgments made in bulk: visibility and prominent, importance, door and
whether the project introduces it (when doors are declared), availability,
and in production. Each control posts on change to `/desk/{id}/edit`, which
writes through the editorial write path and returns the row; the count line
refreshes on the `desk-changed` event the response raises. One judgment on
one project per request: there is no "set all".

Sorting is on the server (`?sort=<key>`, `-<key>` for descending); the search
box is a few lines of script over the rows' `data-q`. Below the table, any
registered project whose folder no longer exists is listed with a way to
stop tracking it.
"""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse

from keisaku.aggregate import DriftReport, assemble
from keisaku.live import answering_entries
from keisaku.manifest import KeisakuManifest
from keisaku.models import WorkRecord
from keisaku.status_page import STAGE_ORDER, EditHome, PageLevels
from keisaku.status_projection import (
    PendingRecord,
    cold_members,
    compose_status,
    entry_members,
    pending_registration,
)
from keisaku.web.common import (
    AVAILABILITY,
    TEMPLATES,
    ManifestHolder,
    edit_home,
    parse_value,
    short_error,
)
from keisaku.web.judge import JUDGE_FIELDS, ambiguous_ids

# The desk's judgments: the Projects page's judge form, one row at a time.
DESK_FIELDS = JUDGE_FIELDS

NO_STATE_FILE = (
    "This project has no readable state file yet, so there is nowhere to write a judgment. "
    "Run keisaku refresh to write it."
)


@dataclass
class DeskRow:
    """One project as the desk shows it. `type_rank` and `door_rank` are the
    places of its first type and its door in the declared vocabularies (None
    when unset or undeclared)."""

    id: str
    name: str
    stage: str
    family: str | None
    visibility: str
    importance: int | None
    availability: str | None
    in_production: bool | None
    prominent: bool | None = None
    type_label: str = ""
    type_rank: int | None = None
    door: str | None = None
    door_rank: int | None = None
    door_label: str = ""
    featured: bool = False
    companion_of: str | None = None
    edit_home: EditHome = "source"
    awaiting_state: bool = False
    ambiguous: bool = False

    @property
    def search(self) -> str:
        """The search keys, lower-cased: name, id, type, stage, family, door."""
        keys = [
            self.name,
            self.id,
            self.type_label,
            self.stage,
            self.family or "",
            self.door or "",
            self.door_label,
        ]
        return " ".join(keys).lower()


def desk_row(
    record: WorkRecord,
    manifest: KeisakuManifest,
    levels: PageLevels,
    root: Path | None = None,
    *,
    ambiguous: bool = False,
) -> DeskRow:
    door_ids = [key for key, _ in levels.doors]
    first_type = record.types[0] if record.types else None
    pending = isinstance(record, PendingRecord)
    return DeskRow(
        id=record.id,
        name=record.name,
        stage=record.state.stage.value if record.state and record.state.stage else "unset",
        family=record.family,
        visibility=record.visibility or "private",
        prominent=record.prominent,
        importance=record.importance,
        availability=record.availability.value if record.availability else None,
        in_production=record.in_production,
        type_label=levels.types.get(first_type, first_type) if first_type else "",
        type_rank=list(levels.types).index(first_type) if first_type in levels.types else None,
        door=record.door,
        door_rank=door_ids.index(record.door) if record.door in door_ids else None,
        door_label=dict(levels.doors).get(record.door or "", ""),
        featured=bool(record.featured),
        companion_of=record.companion_of,
        edit_home="source" if pending else edit_home(manifest, record, root),
        awaiting_state=pending,
        ambiguous=ambiguous,
    )


def _visibility_rank(row: DeskRow) -> int | None:
    if row.awaiting_state:
        return None
    if row.visibility != "public":
        return 0
    return 1 if row.prominent is False else 2


# The sort keys. A key returning None is a blank: blanks sort last in both
# directions, and every tie falls back to the name.
SORTS: dict[str, Callable[[DeskRow], Any]] = {
    "name": lambda r: r.name.casefold(),
    "type": lambda r: r.type_rank,
    "stage": lambda r: None if r.stage == "unset" else STAGE_ORDER.index(r.stage),
    "visibility": _visibility_rank,
    "importance": lambda r: r.importance,
    "door": lambda r: r.door_rank,
    "featured": lambda r: 0 if r.featured else 1,
    "availability": lambda r: AVAILABILITY.index(r.availability) if r.availability else None,
    "in_production": lambda r: None if r.in_production is None else (0 if r.in_production else 1),
}


def sort_rows(rows: list[DeskRow], sort: str | None) -> tuple[list[DeskRow], str | None]:
    """The rows in the asked order, and the sort applied (None: the
    manifest's order, also for an unknown key)."""
    sort = sort or ""
    key = sort.removeprefix("-")
    if key not in SORTS:
        return rows, None
    by_name = sorted(rows, key=lambda r: (r.name.casefold(), r.id))
    present = [r for r in by_name if SORTS[key](r) is not None]
    blank = [r for r in by_name if SORTS[key](r) is None]
    present.sort(key=SORTS[key], reverse=sort.startswith("-"))  # stable: ties keep name order
    return present + blank, sort


def counts(manifest: KeisakuManifest) -> dict[str, int]:
    """How many projects are private, public, public but not prominent,
    companions (which are shown through their parent), and awaiting a state
    file, and how many there are in all."""
    members = cold_members(manifest)
    totals = dict.fromkeys(("private", "public", "quiet", "companions", "pending"), 0)
    totals["projects"] = len(members)
    for member in members:
        if isinstance(member, PendingRecord):
            totals["pending"] += 1
        elif member.companion_of:
            totals["companions"] += 1
        elif member.visibility == "public":
            totals["public"] += 1
            totals["quiet"] += member.prominent is False
        else:
            totals["private"] += 1
    return totals


def missing_folders(manifest: KeisakuManifest) -> list[tuple[str, str]]:
    """Every registered project whose folder no longer exists, or cannot be
    read: its path as written and its registered id."""
    return [
        (str(entry.path), entry.registered_id())
        for entry in manifest.projects
        if entry.root_problem() is not None
    ]


def one_row(manifest: KeisakuManifest, work_id: str) -> WorkRecord | None:
    """One project's record as the table shows it: its entry read live and
    composed with its parent (so `in_production` carries its default and a
    companion its parent's door), without composing every other project."""
    pending = pending_registration(manifest, work_id)
    if pending is not None:
        return pending
    drift = DriftReport()
    for entry in answering_entries(manifest, work_id):
        origins = entry_members(entry, drift)
        if entry.companion_of and entry.companion_family() is None:
            parents = answering_entries(manifest, entry.companion_of)
            if len(parents) == 1 and parents[0] is not entry:
                origins.extend(entry_members(parents[0], drift))
        agg = assemble(manifest, origins, drift)
        return next(r for r in agg.records if r.id == work_id)
    return None


def register(app: FastAPI, holder: ManifestHolder) -> None:
    """Mount `/desk`, its row edit and its count line."""

    @app.get("/desk", response_class=HTMLResponse)
    def desk(request: Request, sort: str | None = None) -> Any:
        manifest = holder.current()
        levels = PageLevels.from_manifest(manifest)
        status = compose_status(manifest)
        ambiguous = ambiguous_ids(manifest, status.members)
        rows, applied = sort_rows(
            [
                desk_row(
                    r,
                    manifest,
                    levels,
                    status.chain_roots.get(r.id),
                    ambiguous=r.id in ambiguous,
                )
                for r in status.members
            ],
            sort,
        )
        return TEMPLATES.TemplateResponse(
            request,
            "desk.html",
            {
                "rows": rows,
                "sort": applied,
                "counts": counts(manifest),
                "missing": missing_folders(manifest),
                "availability_options": AVAILABILITY,
                "door_options": levels.doors,
                "levels": levels,
                "generated_at": status.generated_at,
            },
        )

    @app.get("/desk/count", response_class=HTMLResponse)
    def count(request: Request) -> Any:
        manifest = holder.current()
        return TEMPLATES.TemplateResponse(
            request,
            "_desk_count.html",
            {"counts": counts(manifest), "levels": PageLevels.from_manifest(manifest)},
        )

    @app.post("/desk/{work_id}/edit", response_class=HTMLResponse)
    def edit(request: Request, work_id: str, field: str = Form(...), value: str = Form("")) -> Any:
        if field not in DESK_FIELDS:
            raise HTTPException(status_code=422, detail=f"{field!r} is not a desk field")
        manifest = holder.current()
        target = one_row(manifest, work_id)
        if target is None:
            raise HTTPException(status_code=404, detail=f"unknown project: {work_id!r}")
        error = None
        try:
            if isinstance(target, PendingRecord):
                raise ValueError(NO_STATE_FILE)
            holder.write_judgment(work_id, field, parse_value(field, value))
            manifest = holder.current()
        except ValueError as exc:  # the write path's refusal, or a non-number importance
            error = short_error(exc)
        record = one_row(manifest, work_id) or target
        levels = PageLevels.from_manifest(manifest)
        response = TEMPLATES.TemplateResponse(
            request,
            "_desk_row.html",
            {
                "r": desk_row(
                    record,
                    manifest,
                    levels,
                    ambiguous=len(answering_entries(manifest, work_id)) > 1,
                ),
                "availability_options": AVAILABILITY,
                "door_options": levels.doors,
                "levels": levels,
                "saved": error is None,
                "error": error,
            },
            status_code=422 if error else 200,
        )
        if error is None:
            response.headers["HX-Trigger"] = "desk-changed"  # the count line reads again
            if field in ("door", "featured"):
                # Apply the active sort again, and refresh the companions'
                # inherited doors in their own rows.
                response.headers["HX-Trigger-After-Swap"] = "desk-doors-changed"
        return response
