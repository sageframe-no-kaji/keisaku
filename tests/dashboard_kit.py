"""Shared helpers for the dashboard tests: invented projects laid out in a
temporary folder (a state file and a Kamae 6, no git), a manifest naming
them, and a test client that talks to the app the way a browser on this
computer does."""

import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from conftest import write_state
from keisaku.web import create_app
from test_overlay import write_k6

BASE = "http://127.0.0.1:8765"


def project(
    base: Path,
    name: str,
    record: dict[str, Any] | None = None,
    *,
    stage: str | None = "dev",
    **k6: str,
) -> Path:
    """A project folder with a state file holding `record` (id and name by
    default) and, unless `stage` is None, a Kamae 6."""
    root = base / name
    root.mkdir(parents=True, exist_ok=True)
    write_state(root, {"id": name, "name": name.title(), **(record or {})})
    if stage is not None:
        write_k6(root, stage=stage, **k6)
    return root


def client(manifest: Path, *, bind_host: str = "127.0.0.1", base_url: str = BASE) -> TestClient:
    """The dashboard over `manifest`, reached at a trusted local address."""
    return TestClient(create_app(manifest, bind_host=bind_host), base_url=base_url)


def on_disk(root: Path, index: int = 0) -> dict[str, Any]:
    """One record of a project's state file, as written."""
    record: dict[str, Any] = json.loads((root / ".keisaku.json").read_text())["works"][index]
    return record


def between(text: str, start: str, end: str) -> str:
    """The text after the first `start`, up to the next `end`."""
    return text.split(start, 1)[1].split(end, 1)[0]
