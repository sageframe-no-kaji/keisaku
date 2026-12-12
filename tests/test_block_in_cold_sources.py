"""A state-summary block kept in a file keisaku also reads for public fields.

The block is private wherever it lives. A project may declare its README,
its description file, or a package manifest as the block's home
(`contract_path`), or point one of those files at its Kamae 6 through a
link. The cold harvesters read those same files for the name, the links,
the descriptions and the tags, all public. Each test here lays out a real
project, refreshes it, judges it public, and emits the three projections:
the block's text must reach the hot layer of the private projections (the
positive control that it was parsed from that very file), and must appear
nowhere in the state file or in `public.json`, while the file's public
prose outside the block still reaches the feed.
"""

import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from conftest import git, make_project
from keisaku.cli import app
from keisaku.editorial import write_editorial
from keisaku.emit import emit_projections
from keisaku.manifest import load_manifest, projections_dir
from keisaku.refresh import refresh_all

HOT_COMPLETED = "hot-completed-zq"
HOT_NEXT = "hot-next-zq"
HOT_HOLDUP = "hot-holdup-zq"
HOT_LINK = "https://hot-link-zq.example/private"

# A block whose every value is private text, wrapped across an indented line,
# with a marked link in its NEXT that the README link harvester would take.
BLOCK = (
    "**STATE-SUMMARY**\n"
    f"- **COMPLETED** — {HOT_COMPLETED}\n"
    f"- **NEXT** — {HOT_NEXT}, then the live demo at [live demo]({HOT_LINK})\n"
    "  hot-wrapped-zq continues the next step\n"
    f"- **ACTION ITEMS / BLOCKS** — BLOCKED: {HOT_HOLDUP}\n"
    "- **PROJECT LIFECYCLE** — beta\n"
)

PUBLIC_SHORT = "A lamp that dims when the reader stops reading."
PUBLIC_LONG = "It watches page turns and fades the lamp after a quiet interval."
PUBLIC_LINK = "https://lantern.example"


def _description_holds_the_block(root: Path) -> str:
    (root / "metadata").mkdir()
    (root / "metadata" / "description.md").write_text(
        f"# lantern — description\n\n{PUBLIC_SHORT}\n\n{BLOCK}\n{PUBLIC_LONG}\n", "utf-8"
    )
    return "metadata/description.md"


def _readme_holds_the_block(root: Path) -> str:
    (root / "README.md").write_text(
        f"# Lantern\n\nLive demo: [lantern]({PUBLIC_LINK})\n\n{BLOCK}\n## Usage\n\nRun it.\n",
        "utf-8",
    )
    return "README.md"


def _readme_spelled_another_way(root: Path) -> str:
    _readme_holds_the_block(root)
    return "./docs/../README.md"


def _requirements_hold_the_block(root: Path) -> str:
    (root / "requirements.txt").write_text(f"lampkit>=1\n{BLOCK}", "utf-8")
    return "requirements.txt"


LAYOUTS: dict[str, Callable[[Path], str]] = {
    "description": _description_holds_the_block,
    "readme": _readme_holds_the_block,
    "readme-by-another-path": _readme_spelled_another_way,
    "requirements": _requirements_hold_the_block,
}


def _body(tmp_path: Path, layout: Callable[[Path], str]) -> Path:
    """One public project whose declared contract file is also a cold source."""
    root = make_project(tmp_path, "lantern")
    contract = layout(root)
    (root / "docs").mkdir(exist_ok=True)
    git(root, "add", ".")
    git(root, "commit", "-m", "the block moves into a cold source")
    manifest = tmp_path / "keisaku.yaml"
    manifest.write_text(
        f"version: 1\nprojects:\n  - path: lantern\n    contract_path: {contract}\n", "utf-8"
    )
    return manifest


def _refresh_judge_emit(manifest_path: Path) -> dict[str, str]:
    manifest = load_manifest(manifest_path)
    report = refresh_all(manifest)
    assert not report.failed, report.failed
    write_editorial(manifest, "lantern", "visibility", "public")
    out = projections_dir(manifest_path)
    emit_projections(load_manifest(manifest_path), out)
    return {name: (out / f"{name}.json").read_text("utf-8") for name in ("full", "public")}


def _assert_private_kept_home(texts: dict[str, str], state_file: str) -> None:
    full = json.loads(texts["full"])
    state = full["works"][0]["state"]
    # The control: the block was parsed, from this very file.
    assert state["last"] == HOT_COMPLETED
    assert state["next"].startswith(HOT_NEXT)
    assert state["holdup"] == f"BLOCKED: {HOT_HOLDUP}"
    for leaked in (state_file, texts["public"]):
        assert "zq" not in leaked
        assert "STATE-SUMMARY" not in leaked
        assert "BLOCKED" not in leaked


@pytest.mark.parametrize("layout", LAYOUTS.values(), ids=list(LAYOUTS))
def test_a_block_in_a_cold_source_never_reaches_the_state_file_or_the_feed(
    tmp_path: Path, layout: Callable[[Path], str]
) -> None:
    manifest = _body(tmp_path, layout)
    texts = _refresh_judge_emit(manifest)
    state_file = (tmp_path / "lantern" / ".keisaku.json").read_text("utf-8")
    _assert_private_kept_home(texts, state_file)
    work: dict[str, Any] = json.loads(texts["public"])["works"][0]
    assert work["id"] == "lantern"
    assert work["name"] == "Lantern"


def test_the_description_outside_the_block_still_reaches_the_feed(tmp_path: Path) -> None:
    texts = _refresh_judge_emit(_body(tmp_path, _description_holds_the_block))
    work = json.loads(texts["public"])["works"][0]
    assert work["short_description"] == PUBLIC_SHORT
    assert work["substantive_description"] == [PUBLIC_LONG]


def test_the_readme_link_outside_the_block_still_reaches_the_feed(tmp_path: Path) -> None:
    texts = _refresh_judge_emit(_body(tmp_path, _readme_holds_the_block))
    work = json.loads(texts["public"])["works"][0]
    assert work["links"] == [{"label": "lantern", "url": PUBLIC_LINK}]


def test_the_dependencies_outside_the_block_still_reach_the_feed(tmp_path: Path) -> None:
    texts = _refresh_judge_emit(_body(tmp_path, _requirements_hold_the_block))
    work = json.loads(texts["public"])["works"][0]
    assert work["tags"] == ["python", "lampkit"]
    assert work["tech_stack"] == "Python (lampkit)"


@pytest.mark.skipif(not hasattr(os, "symlink"), reason="needs symbolic links")
def test_a_description_linked_to_the_kamae_6_keeps_the_block_private(tmp_path: Path) -> None:
    # No contract_path: the block lives in the Kamae 6, and the description
    # file is a link to it, so the description harvester reads the same bytes.
    root = make_project(tmp_path, "lantern")
    k6 = root / "ho-process" / "kamae-6-lantern-state-memory.md"
    k6.write_text(f"# Lantern — State Memory\n\n{PUBLIC_SHORT}\n\n{BLOCK}", "utf-8")
    (root / "metadata").mkdir()
    (root / "metadata" / "description.md").symlink_to(k6)
    git(root, "add", ".")
    git(root, "commit", "-m", "link the description")
    manifest = tmp_path / "keisaku.yaml"
    manifest.write_text("version: 1\nprojects:\n  - path: lantern\n", "utf-8")
    texts = _refresh_judge_emit(manifest)
    _assert_private_kept_home(texts, (root / ".keisaku.json").read_text("utf-8"))
    assert json.loads(texts["public"])["works"][0]["short_description"] == PUBLIC_SHORT


def test_the_command_line_keeps_the_block_out_of_the_feed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    manifest = _body(tmp_path, _readme_holds_the_block)
    monkeypatch.chdir(tmp_path)
    runner = CliRunner()
    for args in (
        ["refresh"],
        ["set", "lantern", "visibility", "public"],
        ["aggregate"],
    ):
        result = runner.invoke(app, [*args, "--manifest", str(manifest)])
        assert result.exit_code == 0, result.output
    out = projections_dir(manifest)
    texts = {name: (out / f"{name}.json").read_text("utf-8") for name in ("full", "public")}
    _assert_private_kept_home(texts, (tmp_path / "lantern" / ".keisaku.json").read_text("utf-8"))
