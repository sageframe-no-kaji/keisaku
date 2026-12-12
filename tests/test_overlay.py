"""The live overlay: the hot layer comes from the state-summary block at read
time, never from the state file."""

import os
from datetime import datetime
from pathlib import Path

from keisaku.ingest.closeout import load_state_block
from keisaku.models import KeisakuProvenance, WorkRecord
from keisaku.overlay import overlay_live


def write_k6(
    root: Path,
    *,
    next_text: str = "more fixture work.",
    holdup: str = "none blocking.",
    stage: str = "dev",
    completed: str = "fixture work.",
    as_of: str | None = None,
) -> Path:
    """Write the Kamae 6 a project's hot layer comes from. `as_of` sets the
    file's mtime to noon that day; outside a git repository the mtime is the
    whole C9 clock.
    """
    path = root / "ho-process" / f"kamae-6-{root.name}-state-memory.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "**STATE-SUMMARY**\n"
        f"- **COMPLETED** — {completed}\n"
        f"- **NEXT** — {next_text}\n"
        f"- **ACTION ITEMS / BLOCKS** — {holdup}\n"
        f"- **PROJECT LIFECYCLE** — {stage}\n",
        encoding="utf-8",
    )
    if as_of is not None:
        stamp = datetime.fromisoformat(as_of[:10]).replace(hour=12).timestamp()
        os.utime(path, (stamp, stamp))
    return path


def test_overlay_sets_state_headline_and_live_closeout_flags(tmp_path: Path) -> None:
    root = tmp_path / "w"
    write_k6(root, next_text="**ship** it. Then rest.", holdup="BLOCKED: the gate")
    record = WorkRecord(
        id="w",
        name="W",
        provenance=KeisakuProvenance(
            generated_at="x",
            generator_version="1",
            contract_issues=["token-missing", "description-empty"],
        ),
    )
    overlay_live(record, load_state_block(root, None))
    assert record.state is not None and record.state.holdup == "BLOCKED: the gate"
    assert record.headline == "ship it."
    assert record.provenance is not None
    assert record.provenance.contract_issues == ["description-empty"]  # the K6 parses whole


def test_overlay_keeps_an_authored_headline(tmp_path: Path) -> None:
    root = tmp_path / "w"
    write_k6(root)
    parse = load_state_block(root, None)
    authored = WorkRecord(id="w", name="W", headline="more fixture work, my way")
    assert overlay_live(authored, parse).headline == "more fixture work, my way"
    assert overlay_live(WorkRecord(id="w", name="W"), parse).headline == "more fixture work."


def test_overlay_dates_the_block(tmp_path: Path) -> None:
    root = tmp_path / "w"
    write_k6(root, as_of="2026-04-04")
    record = overlay_live(WorkRecord(id="w", name="W"), load_state_block(root, None))
    assert record.state is not None and record.state.as_of == "2026-04-04"


def test_overlay_without_a_k6_clears_the_hot_layer(tmp_path: Path) -> None:
    root = tmp_path / "bare"
    root.mkdir()
    record = overlay_live(WorkRecord(id="bare", name="Bare"), load_state_block(root, None))
    assert record.state is None and record.headline is None
    assert record.provenance is not None
    assert record.provenance.contract_issues == ["no-contract-source"]
