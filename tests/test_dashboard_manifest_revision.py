"""The dashboard never acts on a manifest older than the file.

Two families edits are sent at once. The first commits its change to the
file and is held before it answers; the second commits after it and
answers first. When the first finally answers, the dashboard must still be
reading the file as it now is, both edits in it: a later read shows both,
and a later write that needs the second edit's family succeeds.
"""

import os
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from dashboard_kit import BASE, project
from keisaku import manifest_edit
from keisaku.manifest import load_manifest
from keisaku.web import create_app


@pytest.fixture
def manifest(tmp_path: Path) -> Path:
    project(tmp_path, "solo", stage=None)
    path = tmp_path / "keisaku.yaml"
    path.write_text(
        f"version: 1\nprojects:\n  - path: {tmp_path / 'solo'}\n"
        "families:\n  - id: grove\n    name: Grove\n    members: []\n",
        "utf-8",
    )
    return path


def test_an_edit_that_answers_last_does_not_hide_a_newer_one(
    manifest: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = create_app(manifest)
    real = manifest_edit.rename_family
    committed, release = threading.Event(), threading.Event()

    def held(path: Path, family_id: str, name: str):  # type: ignore[no-untyped-def]  # mirrors the editor
        result = real(path, family_id, name)
        committed.set()  # on disk; the answer waits
        assert release.wait(30)
        return result

    monkeypatch.setattr(manifest_edit, "rename_family", held)
    answers: list[int] = []

    def first() -> None:
        with TestClient(app, base_url=BASE) as browser:
            answers.append(browser.post("/families/grove/name", data={"name": "North"}).status_code)

    thread = threading.Thread(target=first)
    thread.start()
    try:
        assert committed.wait(30)
        with TestClient(app, base_url=BASE) as browser:
            second = browser.post("/families", data={"id": "late", "name": "Late"})
            assert second.status_code == 200
    finally:
        release.set()
        thread.join(30)
    assert answers == [200]
    on_disk = {f.id: f.name for f in load_manifest(manifest).families}
    assert on_disk == {"grove": "North", "late": "Late"}

    with TestClient(app, base_url=BASE) as browser:
        page = browser.get("/families")
        assert page.status_code == 200
        assert "North" in page.text and "Late" in page.text
        renamed = browser.post("/families/late/name", data={"name": "Later"})
        assert renamed.status_code == 200, renamed.text
        added = browser.post("/families/late/members", data={"work_id": "solo"})
        assert added.status_code == 200, added.text
    families = {f.id: (f.name, f.members) for f in load_manifest(manifest).families}
    assert families == {"grove": ("North", []), "late": ("Later", ["solo"])}


def test_a_file_replaced_by_hand_within_one_clock_tick_is_seen(manifest: Path) -> None:
    """Same size, same modification time: only the content differs."""
    app = create_app(manifest)
    with TestClient(app, base_url=BASE) as browser:
        assert "Grove" in browser.get("/families").text
        stat = manifest.stat()
        manifest.write_text(manifest.read_text("utf-8").replace("Grove", "Glade"), "utf-8")
        os.utime(manifest, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        assert manifest.stat().st_mtime_ns == stat.st_mtime_ns
        page = browser.get("/families").text
        assert "Glade" in page and "Grove" not in page


def test_a_manifest_removed_while_the_dashboard_runs_is_reported(manifest: Path) -> None:
    app = create_app(manifest)
    manifest.unlink()
    with TestClient(app, base_url=BASE) as browser, pytest.raises(ValueError, match="not found"):
        browser.get("/families")
