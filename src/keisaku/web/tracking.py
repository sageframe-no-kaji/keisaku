"""Stop tracking a project: a two-step dashboard action that removes one
registration from the manifest.

The first step (GET) explains what would be removed, or why it cannot be,
and hands the page a confirmation signed with a key that lives only in this
server's memory. The signature covers the project, the registration's path
as shown, and the manifest's SHA-256 as it was read. The second step (POST)
checks the signature, then `tracking.stop_tracking` checks the manifest is
still that revision and every dependency again, under the manifest's lock.
The project's own folder is never touched, and a project whose folder is
gone can be removed the same way.
"""

import hashlib
import hmac
import json
import secrets
from typing import Any

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from keisaku.manifest import parse_manifest
from keisaku.tracking import stop_target, stop_tracking
from keisaku.web.common import TEMPLATES, ManifestHolder


def register(app: FastAPI, holder: ManifestHolder) -> None:
    """Mount `/work/{id}/stop-tracking`, both steps."""
    key = secrets.token_bytes(32)

    def signature(work_id: str, revision: str, source: str) -> str:
        message = json.dumps([work_id, revision, source]).encode()
        return hmac.new(key, message, hashlib.sha256).hexdigest()

    def page(request: Request, work_id: str, *, error: str = "", **fields: str) -> HTMLResponse:
        return TEMPLATES.TemplateResponse(
            request,
            "stop_tracking.html",
            {"work_id": work_id, "error": error, "levels": holder.levels(), **fields},
            status_code=409 if error else 200,
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/work/{work_id}/stop-tracking", response_class=HTMLResponse)
    def confirm(request: Request, work_id: str) -> HTMLResponse:
        # One read: the registration shown and the revision signed are the
        # same bytes, so the confirmation describes the file it names.
        data = holder.path.read_bytes()
        revision = hashlib.sha256(data).hexdigest()
        try:
            target = stop_target(parse_manifest(data.decode("utf-8"), holder.path), work_id)
        except ValueError as exc:
            return page(request, work_id, error=str(exc))
        return page(
            request,
            work_id,
            source=target.source,
            revision=revision,
            token=signature(work_id, revision, target.source),
        )

    @app.post("/work/{work_id}/stop-tracking", response_class=HTMLResponse)
    def remove(
        request: Request,
        work_id: str,
        revision: str = Form(...),
        source: str = Form(...),
        token: str = Form(...),
    ) -> Any:
        if not hmac.compare_digest(token.encode(), signature(work_id, revision, source).encode()):
            return page(request, work_id, error="Open the confirmation for this project again.")
        try:
            stop_tracking(holder.path, work_id, revision, source)
        except ValueError as exc:
            return page(request, work_id, error=str(exc))
        return RedirectResponse("/desk", status_code=303)
