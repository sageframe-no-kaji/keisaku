"""The local dashboard: the Projects page in View and Edit, a project's
detail page, the desk, the families editor, stop-tracking, and the Kamae
chain pane.

`create_app` builds the FastAPI app over one manifest. Reads compose fresh
from the state files and the state-summary blocks on every request, so the
page is current truth and drift shows. Every judgment goes through the one
editorial write path (`editorial.write_editorial`, the one the command line
and the agent tool use); the manifest's own editors (`manifest_edit`) write
families and companion roles. Each screen registers its routes against one
`ManifestHolder`, which reads the manifest from its file at every request,
so a write on one screen, or by hand, is seen by all.

The app serves its one script library, htmx, from its own package, so no
page makes a request to another host. It answers only on the loopback names
and the host it was started for (`web.common`).
"""

import re
from pathlib import Path
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse

from keisaku.aggregate import Aggregate, compose
from keisaku.editorial import UNCHANGED, write_editorial, write_tags
from keisaku.manifest import KeisakuManifest
from keisaku.models import WorkRecord
from keisaku.status_page import ClassificationView, PageLevels, render_classification
from keisaku.status_projection import pending_registration
from keisaku.web import desk, families, judge, tracking
from keisaku.web.common import (
    AVAILABILITY,
    EDITABLE,
    TEMPLATES,
    USAGE,
    ManifestHolder,
    edit_home,
    editor_hosts,
    parse_value,
    require_trusted_request,
    short_error,
)

__all__ = ["HTMX", "create_app"]

# The vendored script library, served at /static/htmx.min.js.
HTMX = Path(__file__).parent / "static" / "htmx-2.0.4.min.js"


def mentions(item: str, work_id: str) -> bool:
    """Whether a drift line names this project: its id as a whole token, so
    `lamp` never matches `lamp-docs` and `x` never matches `xyz`."""
    return re.search(rf"(?<![\w-]){re.escape(work_id)}(?![\w-])", item) is not None


class AmbiguousIdError(Exception):
    """More than one project carries an id."""


AMBIGUOUS = (
    "More than one project carries the id {id}, so keisaku cannot tell which one is meant. "
    "Give one of them another id first: declare an id on its manifest entry and run "
    "keisaku refresh, or, where its state file keeps the shared id, run "
    "keisaku set {id} id null --path FOLDER for that project."
)


def _select(agg: Aggregate, work_id: str) -> WorkRecord:
    matches = [r for r in agg.records if r.id == work_id]
    if not matches:
        raise HTTPException(404, f"unknown project: {work_id!r}")
    if len(matches) != 1:
        raise AmbiguousIdError(work_id)
    return matches[0]


def _detail_context(
    manifest: KeisakuManifest,
    work_id: str,
    *,
    saved: bool = False,
    error: str | None = None,
) -> dict[str, Any]:
    agg = compose(manifest)
    pending = pending_registration(manifest, work_id)
    record = pending if pending is not None else _select(agg, work_id)
    bare = pending is not None
    levels = PageLevels.from_manifest(manifest)
    home = "source" if bare else edit_home(manifest, record)
    return {
        "work": record,
        "levels": levels,
        "c": ClassificationView.from_record(record),
        "edit_home": home,
        "edit_mode": True,
        "available": not bare,
        "can_edit": not bare,
        "error": None if bare else error,
        "saved": saved and not bare,
        "edges": [edge.dump() for edge in agg.edges if work_id in (edge.source, edge.target)],
        "drift": [item for item in agg.drift.items() if mentions(item, work_id)],
        "availability_options": AVAILABILITY,
        "usage_options": USAGE,
        "door_options": levels.doors,
        "generated_at": agg.generated_at,
        "oob": False,
    }


def create_app(manifest_path: Path, *, bind_host: str = "127.0.0.1") -> FastAPI:
    """The dashboard over the manifest at `manifest_path`. The manifest is
    held current with its file; everything else is composed per request.
    `bind_host` is the address the server listens on, and with the loopback
    names the only host the dashboard answers to."""
    holder = ManifestHolder(manifest_path)
    app = FastAPI(
        title="keisaku",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        dependencies=[Depends(require_trusted_request)],
    )
    app.state.editor_hosts = editor_hosts(bind_host)

    @app.get("/static/htmx.min.js")
    def htmx() -> FileResponse:
        return FileResponse(
            HTMX,
            media_type="text/javascript",
            headers={"Cache-Control": "public, max-age=86400"},
        )

    def ambiguous(request: Request, work_id: str, status: int) -> HTMLResponse:
        return TEMPLATES.TemplateResponse(
            request,
            "message.html",
            {
                "title": work_id,
                "message": AMBIGUOUS.format(id=work_id),
                "levels": holder.levels(),
            },
            status_code=status,
        )

    @app.get("/work/{work_id}", response_class=HTMLResponse)
    def work(request: Request, work_id: str) -> Any:
        try:
            context = _detail_context(holder.current(), work_id)
        except AmbiguousIdError:
            return ambiguous(request, work_id, 409)
        return TEMPLATES.TemplateResponse(request, "work.html", context)

    @app.post("/work/{work_id}/classification", response_class=HTMLResponse)
    async def classification(request: Request, work_id: str) -> HTMLResponse:
        manifest = holder.current()
        if pending_registration(manifest, work_id) is not None:
            return judge.refusal(desk.NO_STATE_FILE)
        form = await request.form()
        error = None
        try:
            axes = {
                name: [str(value) for value in form.getlist(name) if value != ""]
                for name in ("types", "themes")
                if name in form
            }
            if not axes:
                raise ValueError("Choose types or themes before saving.")
            write_tags(
                manifest,
                work_id,
                types=axes.get("types", UNCHANGED),
                themes=axes.get("themes", UNCHANGED),
            )
        except ValueError as exc:
            error = short_error(exc)
        agg = compose(manifest)
        try:
            record = _select(agg, work_id)
        except AmbiguousIdError:
            return judge.refusal(AMBIGUOUS.format(id=work_id))
        levels = PageLevels.from_manifest(manifest)
        html = render_classification(
            ClassificationView.from_record(record),
            levels,
            edit_home=edit_home(manifest, record),
            saved=error is None,
            error=error,
        )
        if error is None:
            # A companion of this project shows the types and themes it
            # takes from it: refresh those panels too.
            for child in agg.records:
                if child.companion_of == work_id:
                    html += render_classification(
                        ClassificationView.from_record(child),
                        levels,
                        edit_home=edit_home(manifest, child),
                        oob=True,
                    )
        return HTMLResponse(html, status_code=422 if error else 200)

    @app.post("/work/{work_id}/edit", response_class=HTMLResponse)
    def edit(
        request: Request,
        work_id: str,
        field: Annotated[str, Form()],
        value: Annotated[list[str] | None, Form()] = None,
    ) -> Any:
        if field not in EDITABLE:
            raise HTTPException(status_code=422, detail=f"{field!r} is not an editable field")
        manifest = holder.current()
        if pending_registration(manifest, work_id) is not None:
            return TEMPLATES.TemplateResponse(
                request, "_detail.html", _detail_context(manifest, work_id), status_code=422
            )
        error = None
        try:
            if field in ("types", "themes"):
                values = [
                    part.strip()
                    for choice in (value or [])
                    for part in choice.split(",")
                    if part.strip()
                ]
                write_editorial(manifest, work_id, field, values)
            else:
                holder.write_judgment(work_id, field, parse_value(field, (value or [""])[-1]))
        except ValueError as exc:
            error = short_error(exc)
        try:
            context = _detail_context(manifest, work_id, saved=error is None, error=error)
        except AmbiguousIdError:
            return judge.refusal(AMBIGUOUS.format(id=work_id))
        return TEMPLATES.TemplateResponse(
            request, "_detail.html", context, status_code=422 if error else 200
        )

    judge.register(app, holder)
    families.register(app, holder)
    desk.register(app, holder)
    tracking.register(app, holder)
    return app
