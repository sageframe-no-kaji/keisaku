"""The Projects page, `/`, and the writes it makes in edit mode.

The page is `status_page.render_status_page` over the status envelope, so it
shows exactly what `status.json` would. In edit mode every open line carries a
judge form (visibility, prominent, importance, door, availability, in
production) and one role select per link. Each control posts on change; a
judgment writes through the editorial write path, the one the desk, the
command line and the agent tool use, and the form comes back read again,
with a saved note or with the refusal at 422. A role on a project's own link
writes its `links`; a role on a link a companion put there writes that
companion's `role:` in the manifest.

A response reads only the project's own manifest entry and the entries of its
companions and parent, cold, through the same stamping functions as the page,
so a write answers without composing every project.

Documents named on the chain pane open in their default application on this
computer (`/chain-doc/<key>`). Only the dashboard's own pages, on this
computer, through a loopback address, may ask; the key must be one the last
render handed out; and the file is checked again before it opens.
"""

import sys
from datetime import datetime
from html import escape
from ipaddress import ip_address
from subprocess import SubprocessError, run
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, Response

from keisaku import manifest_edit
from keisaku.aggregate import DriftReport, assemble
from keisaku.chain_documents import Document, document_links
from keisaku.editorial import write_editorial
from keisaku.live import answering_entries, home_entry, shared_ids
from keisaku.manifest import KeisakuManifest
from keisaku.models import WorkRecord
from keisaku.status_page import (
    ENVIRONMENT,
    Judgments,
    PageLevels,
    judgments_for,
    render_judge_fragment,
    render_status_page,
)
from keisaku.status_projection import (
    PendingRecord,
    StatusAggregate,
    chain_source_entries,
    cold_members,
    compose_status,
    entry_members,
    pending_registration,
    status_envelope,
)
from keisaku.web.common import ManifestHolder, edit_home, parse_value, short_error

# The judgments the page's form carries. Anything else is refused.
JUDGE_FIELDS = (
    "visibility",
    "prominent",
    "importance",
    "door",
    "featured",
    "availability",
    "in_production",
)

# The program that opens a file in its default application, by platform.
OPENERS = {"darwin": "/usr/bin/open", "linux": "/usr/bin/xdg-open"}

UNAVAILABLE = "This document is no longer available. Read the page again to refresh the chain."


def ambiguous_ids(manifest: KeisakuManifest, records: list[WorkRecord]) -> frozenset[str]:
    """The ids that cannot be edited by id: those more than one row
    carries, and those more than one project answers to by any route
    (`live.shared_ids`), which every write refuses."""
    seen: set[str] = set()
    repeated: set[str] = set()
    for record in records:
        (repeated if record.id in seen else seen).add(record.id)
    return frozenset(repeated) | shared_ids(manifest)


def page_judgments(
    manifest: KeisakuManifest, status: StatusAggregate
) -> tuple[dict[str, Judgments], frozenset[str]]:
    """Every editable member's Judgments, from the compose the envelope came
    from beside a cold read of the persisted records (the authored values
    before any compose stamp), and the ids that cannot be edited because
    more than one project carries them."""
    ambiguous = ambiguous_ids(manifest, status.members)
    persisted = {record.id: record for record in cold_members(manifest)}
    names = {record.id: record.name for record in status.members}
    judgments = {
        member.id: judgments_for(
            persisted.get(member.id, member),
            member,
            status.injected.get(member.id, {}),
            names,
            edit_home=edit_home(manifest, member, status.chain_roots.get(member.id)),
        )
        for member in status.members
        if not isinstance(member, PendingRecord) and member.id not in ambiguous
    }
    return judgments, ambiguous


def one_judgment(manifest: KeisakuManifest, work_id: str) -> Judgments | None:
    """One project's Judgments, read again: its own entry, the entries of
    the companions that point at it, and its parent's, composed alone. None
    for an unknown id; ValueError when more than one project carries it."""
    home = home_entry(manifest, work_id)
    if home is None:
        return None
    entries = [home, *(e for e in manifest.projects if e.companion_of == work_id and e is not home)]
    if home.companion_of and home.companion_family() is None:
        parents = answering_entries(manifest, home.companion_of)
        if len(parents) == 1 and parents[0] not in entries:
            entries.append(parents[0])
    drift = DriftReport()  # the fragment reports nothing; the page's drift report does
    persisted = next(
        (r for r, _ in entry_members(home, drift, live=False) if r.id == work_id), None
    )
    if persisted is None or isinstance(persisted, PendingRecord):
        return None
    origins = [pair for entry in entries for pair in entry_members(entry, drift)]
    agg = assemble(manifest, origins, drift)
    composed = next(r for r in agg.records if r.id == work_id)
    names = {record.id: record.name for record in agg.records}
    return judgments_for(
        persisted,
        composed,
        agg.injected.get(work_id, {}),
        names,
        edit_home=edit_home(manifest, composed, home.root()),
    )


def _own_links(record: WorkRecord, index: int, role: str) -> list[dict[str, Any]]:
    """The project's persisted links with one link's role set, or withdrawn
    when `role` is blank."""
    entries = [link.model_dump(mode="json", exclude_none=True) for link in record.links]
    if not 0 <= index < len(entries):
        raise ValueError(f"no link {index} on {record.id}")
    entries[index].pop("role", None)
    if role:
        entries[index]["role"] = role
    return entries


def local_opener(request: Request) -> str | None:
    """The program that opens a document, when the request comes from this
    computer straight to a loopback address with no proxy between; None
    otherwise, or on a platform without one."""
    opener = OPENERS.get(sys.platform)
    if opener is None or request.client is None:
        return None
    if request.url.hostname not in {"localhost", "127.0.0.1", "::1"}:
        return None
    if "forwarded" in request.headers or any(h.startswith("x-forwarded-") for h in request.headers):
        return None
    try:
        return opener if ip_address(request.client.host).is_loopback else None
    except ValueError:
        return None


def refusal(message: str) -> HTMLResponse:
    """A refusal that leaves nothing to re-render: the sentence alone."""
    return HTMLResponse(f'<p class="rowerr" role="alert">{escape(message)}</p>', status_code=422)


def register(app: FastAPI, holder: ManifestHolder) -> None:
    """Mount `/`, its judgment endpoints, and the document opener."""

    documents: dict[str, Document] = {}

    @app.post("/chain-doc/{key}", status_code=204)
    def open_document(request: Request, key: str) -> Response:
        opener = local_opener(request)
        if opener is None or not request.headers.get("origin"):
            raise HTTPException(
                403, "Documents open only from the dashboard's own page, on this computer."
            )
        doc = documents.get(key)
        if doc is None:
            raise HTTPException(404, UNAVAILABLE)
        entry = chain_source_entries(holder.current()).get(doc.work_id)
        path = doc.current_path()
        if entry is None or entry.root().resolve() != doc.root or path is None:
            raise HTTPException(404, UNAVAILABLE)
        try:
            run([opener, str(path)], check=True, timeout=5, capture_output=True)
        except (OSError, SubprocessError) as exc:
            raise HTTPException(503, "This computer could not open the document.") from exc
        return Response(status_code=204)

    @app.get("/", response_class=HTMLResponse)
    def index(request: Request, reread: bool = False) -> HTMLResponse:
        nonlocal documents
        manifest = holder.current()
        status = compose_status(manifest)
        envelope = status_envelope(status)
        links: dict[str, Any] = {}
        if local_opener(request):
            links, documents = document_links(envelope, status.chain_roots)
        judgments, ambiguous = page_judgments(manifest, status)
        return HTMLResponse(
            render_status_page(
                envelope,
                levels=PageLevels.from_manifest(manifest),
                edit_mode=request.query_params.get("mode") == "edit",
                chain_links=links,
                judgments=judgments,
                ambiguous=ambiguous,
                reread_at=datetime.now().astimezone().isoformat(timespec="seconds")
                if reread
                else None,
            ),
            headers={"Cache-Control": "no-store"},
        )

    def pending_response() -> HTMLResponse:
        return HTMLResponse(
            ENVIRONMENT.get_template("_awaiting_state.html").render(), status_code=422
        )

    def fragment(manifest: KeisakuManifest, work_id: str, error: str | None) -> HTMLResponse:
        if pending_registration(manifest, work_id) is not None:
            return pending_response()
        try:
            judgments = one_judgment(manifest, work_id)
        except ValueError as exc:  # more than one project carries the id
            return refusal(short_error(exc))
        if judgments is None:
            raise HTTPException(status_code=404, detail=f"unknown project: {work_id!r}")
        html = render_judge_fragment(
            judgments, PageLevels.from_manifest(manifest), saved=error is None, error=error
        )
        return HTMLResponse(html, status_code=422 if error else 200)

    @app.post("/work/{work_id}/judge", response_class=HTMLResponse)
    async def judge(request: Request, work_id: str) -> Any:
        form = await request.form()
        field = str(form.get("field", ""))
        if field not in JUDGE_FIELDS:
            raise HTTPException(status_code=422, detail=f"{field!r} is not a judgment here")
        manifest = holder.current()
        if pending_registration(manifest, work_id) is not None:
            return pending_response()
        if not answering_entries(manifest, work_id):
            raise HTTPException(status_code=404, detail=f"unknown project: {work_id!r}")
        error = None
        try:
            holder.write_judgment(work_id, field, parse_value(field, str(form.get(field, ""))))
            manifest = holder.current()
        except ValueError as exc:  # the write path's refusal, or a non-number importance
            error = short_error(exc)
        response = fragment(manifest, work_id, error)
        if not error and field in ("door", "featured"):
            # A door changes the grouping, the classification panel and the
            # companions' lines: the page reloads.
            response.headers["HX-Refresh"] = "true"
        return response

    @app.post("/work/{work_id}/links/role", response_class=HTMLResponse)
    async def role(request: Request, work_id: str) -> Any:
        form = await request.form()
        value = str(form.get(str(form.get("slot", "")), ""))
        via = form.get("via")
        manifest = holder.current()
        if pending_registration(manifest, work_id) is not None:
            return pending_response()
        error = None
        try:
            if via:
                # Only a companion of this project puts a link on it, so only
                # such a companion's role is changed from this project's form.
                if not any(
                    e.companion_of == work_id for e in answering_entries(manifest, str(via))
                ):
                    raise ValueError(f"{via} is not a companion of {work_id}")
                holder.accept(manifest_edit.set_companion_role(holder.path, str(via), value))
                manifest = holder.current()
            else:
                persisted = [r for r in cold_members(manifest) if r.id == work_id]
                if not persisted:
                    raise HTTPException(status_code=404, detail=f"unknown project: {work_id!r}")
                index = int(str(form.get("index", "")))
                write_editorial(manifest, work_id, "links", _own_links(persisted[0], index, value))
        except ValueError as exc:  # a refused role, a bad index, a refused write
            error = short_error(exc)
        return fragment(manifest, work_id, error)
