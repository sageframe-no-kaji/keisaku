"""A first run, end to end, as a new user meets keisaku: a temporary folder,
no manifest anywhere, two invented Ho projects, and nothing but the command
line."""

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from conftest import make_project
from keisaku.cli import app
from keisaku.manifest import MANIFEST_FILENAME, load_manifest
from keisaku.statefile import state_file_path
from test_overlay import write_k6

runner = CliRunner()


def keisaku(*args: str, code: int = 0) -> str:
    """Run one command; fail the test with its output on an unexpected exit."""
    result = runner.invoke(app, list(args))
    assert result.exit_code == code, f"keisaku {' '.join(args)}\n{result.output}"
    return result.stdout if code == 0 else result.stderr


@pytest.fixture
def first_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An empty home and an empty working folder holding two invented Ho
    projects, Lantern (dev, clear) and Orchard (beta, blocked)."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    work = tmp_path / "work"
    for name in ("lantern", "orchard"):
        make_project(work, name)
    write_k6(
        work / "orchard",
        stage="beta",
        next_text="graft the new stock. Then prune.",
        holdup="BLOCKED: the nursery has not shipped.",
    )
    monkeypatch.chdir(work)
    return work


def test_a_first_run_from_nothing_to_three_projections(first_run: Path) -> None:
    # No manifest anywhere: the message says where keisaku looked and what to do.
    err = keisaku("status", code=1)
    assert "no manifest found" in err and "keisaku init" in err

    out = keisaku("init")
    manifest = first_run / MANIFEST_FILENAME
    assert f"Wrote {manifest}." in out
    assert load_manifest(manifest).projects == []

    for name in ("lantern", "orchard"):
        out = keisaku("add", name)
        assert f"Added {name} ({name})" in out
        assert "a state-summary block (stage" in out
    assert [e.registered_id() for e in load_manifest(manifest).projects] == ["lantern", "orchard"]

    out = keisaku("refresh")
    assert "2 state file(s) written" in out
    for name in ("lantern", "orchard"):
        assert state_file_path(first_run / name).exists()

    rows = keisaku("status").splitlines()
    assert rows[1].split()[:3] == ["lantern", "dev", "more"]
    assert rows[2].split()[:3] == ["orchard", "beta", "graft"]
    assert rows[3] == "  !! BLOCKED: the nursery has not shipped."

    out = keisaku("aggregate")
    aggregate = first_run / "aggregate"
    assert sorted(p.name for p in aggregate.iterdir()) == [
        "full.json",
        "public.json",
        "status.json",
    ]
    status = json.loads((aggregate / "status.json").read_text(encoding="utf-8"))
    assert [row["id"] for row in status["works"]] == ["lantern", "orchard"]

    assert keisaku("set", "lantern", "importance", "7") == "Set importance on lantern: 7\n"
    keisaku("refresh")
    lantern = json.loads(state_file_path(first_run / "lantern").read_text(encoding="utf-8"))
    assert lantern["works"][0]["importance"] == 7
