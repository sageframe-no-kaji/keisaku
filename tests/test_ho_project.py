"""A whole invented Ho project, read from its own files.

The project is laid out in a temporary folder the way a Ho project keeps
itself: a README, git history, a licence, a package manifest,
`metadata/description.md`, and a Kamae 6 carrying the state-summary block.
The record derived from it carries the cold facts and the hot layer; the
state file written for it carries cold facts and judgments, and nothing hot.
"""

import json
from pathlib import Path

import pytest

from conftest import commit_at, git
from keisaku.ingest.closeout import load_state_block
from keisaku.merge import merge
from keisaku.models import NOT_PERSISTED, WorkRecord
from keisaku.overlay import overlay_live
from keisaku.refresh import derive_record
from keisaku.statefile import read_state_file, read_works, state_file_path, write_state_file

_README = """# 灯 Lantern — a reading lamp that knows when you stop

Lantern dims a desk lamp when the page has not turned for a while.

The demo is live at [lantern.example.org](https://lantern.example.org).
Read the [docs](https://docs.example.org/lantern).
"""

_PYPROJECT = """[project]
name = "lantern"
dependencies = ["fastapi>=0.115", "pydantic[email]>=2"]
"""

_DESCRIPTION = """# lantern — description

A desk lamp controller that dims when the reader stops reading.

Lantern watches page turns through a small camera and fades the lamp after a
quiet interval. It runs on a single-board computer beside the desk.
"""

_K6 = """---
kamae: 6
---

# lantern — State Memory

**STATE-SUMMARY**
- **COMPLETED** — 2026-03-14, ho-03 closed: the fade curve is tuned.
- **NEXT** — **ho-04**: wire the page-turn sensor. Then the enclosure.
- **ACTION ITEMS / BLOCKS** — BLOCKED: the camera module is back-ordered.
- **PROJECT LIFECYCLE** — `dev` (mid-build)
"""


@pytest.fixture
def lantern(tmp_path: Path) -> Path:
    """An invented Ho project with two commits of history."""
    root = tmp_path / "lantern"
    (root / "ho-process").mkdir(parents=True)
    (root / "README.md").write_text(_README, encoding="utf-8")
    (root / "LICENSE").write_text("MIT License\n\nCopyright (c) 2026\n", encoding="utf-8")
    (root / "pyproject.toml").write_text(_PYPROJECT, encoding="utf-8")
    git(root, "init")
    git(root, "remote", "add", "origin", "git@github-work:example-org/lantern.git")
    commit_at(root, "2026-01-05T12:00:00", ".")

    (root / "src").mkdir()
    (root / "src" / "fade.py").write_text("CURVE = [1.0, 0.5, 0.0]\n", encoding="utf-8")
    commit_at(root, "2026-03-10T12:00:00", "src")

    (root / "metadata").mkdir()
    (root / "metadata" / "description.md").write_text(_DESCRIPTION, encoding="utf-8")
    (root / "ho-process" / "kamae-6-lantern-state-memory.md").write_text(_K6, encoding="utf-8")
    commit_at(root, "2026-03-14T12:00:00", "metadata", "ho-process")
    return root


def test_the_record_carries_the_cold_fields(lantern: Path) -> None:
    record = derive_record(lantern)
    assert record.id == "lantern"
    assert record.name == "灯 Lantern"
    assert record.repo == "https://github.com/example-org/lantern"
    assert record.license == "MIT"
    assert record.tech_stack == "Python (fastapi, pydantic)"
    assert record.tags == ["python", "fastapi", "pydantic"]
    assert record.created == "2026-01-05"
    assert record.last_updated == "2026-03-10"  # the description and K6 commit is bookkeeping
    assert [(link.label, link.url) for link in record.links] == [
        ("lantern.example.org", "https://lantern.example.org")
    ]
    assert record.short_description == (
        "A desk lamp controller that dims when the reader stops reading."
    )
    assert record.substantive_description == [
        "Lantern watches page turns through a small camera and fades the lamp after a "
        "quiet interval. It runs on a single-board computer beside the desk."
    ]
    assert record.provenance is not None
    assert record.provenance.sources == {
        "readme": "README.md",
        "contract": "ho-process/kamae-6-lantern-state-memory.md",
        "description": "metadata/description.md",
        "manifest": "pyproject.toml",
    }
    assert record.provenance.contract_issues == []


def test_the_record_carries_the_hot_layer(lantern: Path) -> None:
    record = derive_record(lantern)
    assert record.state is not None
    assert record.state.stage == "dev"
    assert record.state.last == "2026-03-14, ho-03 closed: the fade curve is tuned."
    assert record.state.next == "**ho-04**: wire the page-turn sensor. Then the enclosure."
    assert record.state.holdup == "BLOCKED: the camera module is back-ordered."
    assert record.state.as_of is not None and record.state.as_of >= "2026-03-14"


def test_editorial_fields_are_absent_until_judged(lantern: Path) -> None:
    record = derive_record(lantern)
    assert record.visibility is None and record.hero is None and record.importance is None
    assert record.types == [] and record.themes == [] and record.extra == {}


def _write(lantern: Path, record: WorkRecord) -> dict[str, object]:
    path = state_file_path(lantern)
    write_state_file(path, merge(read_state_file(path), [record]))
    works = read_works(read_state_file(path))
    assert len(works) == 1
    work: dict[str, object] = works[0]
    return work


def test_the_state_file_carries_nothing_hot(lantern: Path) -> None:
    record = derive_record(lantern)
    # Stamp everything a compose would, to prove the writer drops it.
    record.blocked = True
    record.family = "reading"
    record.family_role = "lead"
    record.companion_of = None
    record.status_bucket = "in-development"

    work = _write(lantern, record)
    assert not set(work) & NOT_PERSISTED
    for key in ("state", "blocked", "family", "status_bucket", "headline"):
        assert key not in work, key
    assert work["id"] == "lantern" and work["license"] == "MIT"

    text = state_file_path(lantern).read_text(encoding="utf-8")
    assert "back-ordered" not in text and "page-turn sensor" not in text  # no hot text at all


def test_a_headline_is_persisted_only_when_authored(lantern: Path) -> None:
    path = state_file_path(lantern)
    assert "headline" not in _write(lantern, derive_record(lantern))

    envelope = read_state_file(path) or {}
    envelope["works"][0]["headline"] = "Lantern needs its camera."
    path.write_text(json.dumps(envelope), encoding="utf-8")

    work = _write(lantern, derive_record(lantern))  # the next refresh
    assert work["headline"] == "Lantern needs its camera."


def test_a_reader_overlays_the_live_block_on_the_persisted_record(lantern: Path) -> None:
    _write(lantern, derive_record(lantern))
    persisted = WorkRecord.model_validate(read_works(read_state_file(state_file_path(lantern)))[0])
    assert persisted.state is None and persisted.headline is None

    live = overlay_live(persisted, load_state_block(lantern))
    assert live.state is not None and live.state.stage == "dev"
    assert live.headline == "ho-04: wire the page-turn sensor."
