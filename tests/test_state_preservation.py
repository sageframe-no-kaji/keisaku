"""A state file keisaku does not understand whole is never rewritten.

A state file is someone's judgments. Keisaku rewrites one only when reading
it into the record model and writing it out again would carry every value in
it unchanged, at every depth: an unknown key inside a link, an image, a
relationship or the provenance, or a value the model would store in another
form, leaves the whole file byte-for-byte as it was, reported, while the
other projects refresh and take judgments as before. The open mappings
(`extra`, the provenance's `sources` and `derived_defaults`) are kept as
written by construction, so a file that uses them stays writable.

The witnesses drive the real command line, a refresh, the dashboard's save
and the agent tool, each against a project refreshed for real and then
edited by hand.
"""

import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import anyio
import pytest
from mcp.shared.memory import create_connected_server_and_client_session
from typer.testing import CliRunner

from conftest import make_project
from dashboard_kit import client
from keisaku import mcp_server
from keisaku.aggregate import compose
from keisaku.cli import app
from keisaku.editorial import write_editorial
from keisaku.manifest import load_manifest
from keisaku.refresh import refresh_all
from keisaku.statefile import rewrite_problem

Edit = Callable[[dict[str, Any]], None]


def _state(root: Path) -> Path:
    return root / ".keisaku.json"


@pytest.fixture
def pair(tmp_path: Path) -> Path:
    """Two refreshed projects, `project-a` and `project-b`; the manifest."""
    make_project(tmp_path, "project-a")
    make_project(tmp_path, "project-b")
    path = tmp_path / "keisaku.yaml"
    path.write_text("version: 1\nprojects:\n  - path: project-a\n  - path: project-b\n", "utf-8")
    assert len(refresh_all(load_manifest(path)).written) == 2
    return path


def _edit_by_hand(root: Path, edit: Edit) -> bytes:
    """Change the one record in `root`'s state file as a person would, and
    return the bytes written."""
    envelope = json.loads(_state(root).read_text("utf-8"))
    edit(envelope["works"][0])
    _state(root).write_text(json.dumps(envelope, indent=2) + "\n", "utf-8")
    return _state(root).read_bytes()


def _set(key: str, value: Any) -> Edit:
    def edit(work: dict[str, Any]) -> None:
        work[key] = value

    return edit


def _provenance(key: str, value: Any) -> Edit:
    def edit(work: dict[str, Any]) -> None:
        work["_keisaku"][key] = value

    return edit


_IMAGE = {"url": "https://example.org/a.png", "alt": "A screen"}
_LINK = {"label": "Home", "url": "https://example.org/"}

# Every structured field of the record, with a key the model does not
# declare somewhere inside it; and values the model would store otherwise.
NOT_UNDERSTOOD: dict[str, Edit] = {
    "a-link": _set("links", [{**_LINK, "annotation": "keep this"}]),
    "the-second-link": _set("links", [_LINK, {**_LINK, "annotation": "keep this"}]),
    "the-preview-image": _set("images", {"preview": {**_IMAGE, "credit": "a photographer"}}),
    "a-gallery-image": _set("images", {"gallery": [{**_IMAGE, "credit": "a photographer"}]}),
    "the-images": _set("images", {"preview": _IMAGE, "layout": "grid"}),
    "a-narrative-edge": _set(
        "relationships", [{"target": "project-b", "type": "paired_with", "weight": 2}]
    ),
    "an-operational-edge": _set(
        "relationships",
        [{"edge_class": "operational", "target": "project-b", "type": "feeds", "weight": 2}],
    ),
    "the-provenance": _provenance("checked_by", "a person"),
    "a-hand-written-state": _set("state", {"next": "ship it.", "mood": "keen"}),
    "the-record": _set("colour", "amber"),
    "a-number-as-text": _set("importance", "4"),
    "a-word-for-a-tick": _set("featured", "yes"),
    "true-for-a-number": _set("sort_order_within_door", True),
}


@pytest.mark.parametrize("edit", NOT_UNDERSTOOD.values(), ids=list(NOT_UNDERSTOOD))
def test_the_command_line_leaves_a_file_it_does_not_understand_as_it_was(
    pair: Path, edit: Edit
) -> None:
    damaged, healthy = pair.parent / "project-a", pair.parent / "project-b"
    kept = _edit_by_hand(damaged, edit)
    runner = CliRunner()

    result = runner.invoke(app, ["set", "project-a", "importance", "4", "--manifest", str(pair)])
    assert result.exit_code == 1, result.output
    assert "unreadable state file" in result.output
    assert _state(damaged).read_bytes() == kept

    result = runner.invoke(app, ["refresh", "--manifest", str(pair)])
    assert result.exit_code == 0, result.output
    assert "not refreshed, left as it was" in result.output
    assert _state(damaged).read_bytes() == kept

    healthy_before = _state(healthy).read_bytes()
    result = runner.invoke(app, ["set", "project-b", "importance", "6", "--manifest", str(pair)])
    assert result.exit_code == 0, result.output
    assert json.loads(_state(healthy).read_text("utf-8"))["works"][0]["importance"] == 6
    assert _state(healthy).read_bytes() != healthy_before


@pytest.mark.parametrize("edit", NOT_UNDERSTOOD.values(), ids=list(NOT_UNDERSTOOD))
def test_every_read_reports_the_file_as_stuck(pair: Path, edit: Edit) -> None:
    _edit_by_hand(pair.parent / "project-a", edit)
    drift = compose(load_manifest(pair)).drift.missing
    assert [item for item in drift if "project-a" in item and "state-file" in item] != []


def test_the_dashboard_and_the_agent_tool_leave_it_as_it_was(pair: Path) -> None:
    damaged = pair.parent / "project-a"
    kept = _edit_by_hand(damaged, NOT_UNDERSTOOD["a-link"])

    with client(pair) as browser:
        response = browser.post(
            "/work/project-a/judge", data={"field": "importance", "importance": "4"}
        )
    assert response.status_code == 422
    assert _state(damaged).read_bytes() == kept

    mcp_server.configure(pair)

    async def call() -> bool:
        async with create_connected_server_and_client_session(mcp_server.server) as session:
            result = await session.call_tool(
                "set_editorial", {"work_id": "project-a", "field": "importance", "value": 4}
            )
            return bool(result.isError)

    assert anyio.run(call) is True
    assert _state(damaged).read_bytes() == kept


# The open mappings: whatever they hold is carried as written.
UNDERSTOOD: dict[str, Edit] = {
    "extra-at-every-depth": _set(
        "extra", {"colour": None, "shelf": {"row": 2, "note": None}, "list": [None, 1.5]}
    ),
    "recorded-defaults": _provenance(
        "derived_defaults", {"id": "project-a", "anything": {"a": None}}
    ),
    "sources": _provenance("sources", {"readme": "README.md", "elsewhere": "notes.md"}),
    "a-documents-edge-without-its-defaults": _set(
        "relationships", [{"target": "project-b", "type": "documents"}]
    ),
    "a-whole-number-written-as-a-decimal": _set("importance", 4.0),
}


@pytest.mark.parametrize("edit", UNDERSTOOD.values(), ids=list(UNDERSTOOD))
def test_a_file_whose_every_value_is_kept_stays_writable(pair: Path, edit: Edit) -> None:
    root = pair.parent / "project-a"
    _edit_by_hand(root, edit)
    before = json.loads(_state(root).read_text("utf-8"))["works"][0]

    result = CliRunner().invoke(
        app, ["set", "project-a", "hero", "One line.", "--manifest", str(pair)]
    )
    assert result.exit_code == 0, result.output
    after = json.loads(_state(root).read_text("utf-8"))["works"][0]
    assert after["hero"] == "One line."
    if "extra" in before:
        assert after["extra"] == before["extra"]
    for key in ("sources", "derived_defaults"):
        assert after["_keisaku"][key] == before["_keisaku"][key]
    assert rewrite_problem(after) is None


@pytest.mark.parametrize(
    ("field", "value", "dropped"),
    [
        ("links", [{**_LINK, "annotation": "keep this"}], "links[0].annotation"),
        ("images", {"preview": {**_IMAGE, "credit": "me"}}, "images.preview.credit"),
        ("images", {"gallery": [_IMAGE, {**_IMAGE, "credit": "me"}]}, "images.gallery[1].credit"),
        (
            "relationships",
            [{"target": "project-b", "type": "validates", "weight": 2}],
            "relationships[0].weight",
        ),
    ],
)
def test_a_judgment_whose_value_would_lose_a_key_is_refused(
    pair: Path, field: str, value: Any, dropped: str
) -> None:
    root = pair.parent / "project-a"
    before = _state(root).read_bytes()
    with pytest.raises(ValueError, match=re.escape(f"keisaku does not know the key '{dropped}'")):
        write_editorial(load_manifest(pair), "project-a", field, value)
    assert _state(root).read_bytes() == before

    result = CliRunner().invoke(
        app, ["set", "project-a", field, json.dumps(value), "--manifest", str(pair)]
    )
    assert result.exit_code == 1
    assert _state(root).read_bytes() == before
