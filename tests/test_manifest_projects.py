"""A manifest of three invented Ho projects, refreshed, judged, and read live.

`lantern` is an ordinary project, `lantern-site` its companion, and
`wick-vendored` a read-only checkout of someone else's project. The manifest
sits beside them and names them by relative path, the way a person keeps one.
"""

import json
from pathlib import Path
from typing import Any

import pytest

from conftest import make_project, snapshot
from keisaku import manifest_edit as me
from keisaku.aggregate import DriftReport
from keisaku.editorial import write_editorial
from keisaku.live import live_records
from keisaku.manifest import ROOT_MAP_ENV, load_manifest
from keisaku.refresh import refresh_all
from keisaku.statefile import state_file_path

MANIFEST = """\
# Three projects, kept by hand.
version: 1
projects:
  - path: lantern   # the lamp itself
  - path: lantern-site
    companion_of: lantern
    role: sales
  # someone else's project, read but never written
  - path: wick-vendored
    read_only: true
types:
  instrument: Instrument
  site: Site
"""


@pytest.fixture
def body(tmp_path: Path) -> Path:
    for name in ("lantern", "lantern-site", "wick-vendored"):
        make_project(tmp_path, name)
    path = tmp_path / "keisaku.yaml"
    path.write_text(MANIFEST, encoding="utf-8")
    return path


def _work(root: Path) -> dict[str, Any]:
    work: dict[str, Any] = json.loads(state_file_path(root).read_text("utf-8"))["works"][0]
    return work


def test_refresh_writes_every_writable_project_and_leaves_the_read_only_one(
    body: Path,
) -> None:
    base = body.parent
    vendored = base / "wick-vendored"
    before = snapshot(vendored)

    report = refresh_all(load_manifest(body))

    assert report.written == [
        state_file_path((base / "lantern").resolve()),
        state_file_path((base / "lantern-site").resolve()),
    ]
    assert report.read_only == [vendored]
    assert report.failed == [] and report.no_git == []
    assert _work(base / "lantern")["id"] == "lantern"
    # The companion relation lives in the manifest and is never persisted.
    assert "companion_of" not in _work(base / "lantern-site")
    assert snapshot(vendored) == before  # byte for byte, .git included
    assert not state_file_path(vendored).exists()


def test_a_judgment_survives_the_next_refresh_and_the_rules_hold(body: Path) -> None:
    base = body.parent
    manifest = load_manifest(body)
    refresh_all(manifest)

    write_editorial(manifest, "lantern", "importance", 8)
    write_editorial(manifest, "lantern", "visibility", "public")
    write_editorial(manifest, "lantern", "types", ["instrument"])
    refresh_all(manifest)
    work = _work(base / "lantern")
    assert (work["importance"], work["visibility"], work["types"]) == (8, "public", ["instrument"])

    before = state_file_path(base / "lantern").read_bytes()
    with pytest.raises(ValueError, match="'repo' is derived"):
        write_editorial(manifest, "lantern", "repo", "https://elsewhere.example")
    with pytest.raises(ValueError, match="unknown types id 'gadget'"):
        write_editorial(manifest, "lantern", "types", ["gadget"])
    with pytest.raises(ValueError, match="wick-vendored is read-only"):
        write_editorial(manifest, "wick-vendored", "importance", 3)
    with pytest.raises(ValueError, match="lantern-site is a companion of lantern"):
        write_editorial(manifest, "lantern-site", "visibility", "public")
    assert state_file_path(base / "lantern").read_bytes() == before


def test_the_live_read_serves_all_three_and_writes_nothing(body: Path) -> None:
    base = body.parent
    manifest = load_manifest(body)
    refresh_all(manifest)
    write_editorial(manifest, "lantern", "importance", 6)
    before = {name: snapshot(base / name) for name in ("lantern", "lantern-site", "wick-vendored")}

    drift = DriftReport()
    records = {record.id: record for record, _ in live_records(manifest, drift)}

    assert set(records) == {"lantern", "lantern-site", "wick-vendored"}
    assert records["lantern"].importance == 6
    assert records["lantern"].headline == "more fixture work."
    assert (records["lantern-site"].companion_of, records["lantern-site"].companion_role) == (
        "lantern",
        "sales",
    )
    assert records["wick-vendored"].state is not None
    assert drift.items() == []
    assert {name: snapshot(base / name) for name in before} == before


def test_a_manifest_edit_keeps_every_comment_and_key_order(body: Path) -> None:
    me.add_project(body, "beacon")
    me.create_family(body, "lights", "Lights")
    text = body.read_text(encoding="utf-8")
    assert text.startswith(MANIFEST.split("types:")[0])  # everything above, as written
    assert [line for line in text.splitlines() if line.lstrip().startswith("#")] == [
        "# Three projects, kept by hand.",
        "  # someone else's project, read but never written",
    ]
    assert "  - path: lantern   # the lamp itself\n" in text
    keys = [line.split(":")[0] for line in text.splitlines() if line and line[0].isalpha()]
    # The existing keys keep their order; a new `families` is seated after `projects`.
    assert keys == ["version", "projects", "families", "types"]


def test_a_manifest_with_only_projects_loads_refreshes_and_reads_live(tmp_path: Path) -> None:
    make_project(tmp_path, "lantern")
    path = tmp_path / "keisaku.yaml"
    path.write_text("projects:\n  - path: lantern\n", encoding="utf-8")
    manifest = load_manifest(path)
    assert refresh_all(manifest).written == [state_file_path((tmp_path / "lantern").resolve())]
    drift = DriftReport()
    ((record, _),) = live_records(manifest, drift)
    assert record.id == "lantern" and drift.items() == []


def test_the_root_map_points_a_synced_manifest_at_its_copies(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The manifest names the projects where they live on the first machine;
    # on this one, the synced copies sit elsewhere.
    copies = tmp_path / "synced"
    make_project(copies, "lantern")
    path = tmp_path / "keisaku.yaml"
    path.write_text("projects:\n  - path: /home/first/code/lantern\n", encoding="utf-8")
    monkeypatch.setenv(ROOT_MAP_ENV, f"/home/first/code={copies}")
    manifest = load_manifest(path)
    assert manifest.projects[0].root() == copies / "lantern"
    assert refresh_all(manifest).written == [state_file_path((copies / "lantern").resolve())]
