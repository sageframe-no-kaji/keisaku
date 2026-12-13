"""The refresh loop end to end: real derivation, idempotency, judgments that
survive, and the guards around the manifest walk."""

import json
import subprocess
from pathlib import Path
from typing import Any

from conftest import git, make_project, snapshot, write_state
from keisaku.manifest import KeisakuManifest, ProjectEntry
from keisaku.models import WorkRecord
from keisaku.refresh import (
    derive_entry_record,
    refresh_all,
    refresh_repo,
    resolve_repo_root,
    run_refresh,
)
from keisaku.statefile import state_file_path


def _content_modulo_provenance(path: Path) -> dict[str, Any]:
    """The state file with the volatile provenance stamp removed."""
    env: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    for work in env["works"]:
        work.pop("_keisaku", None)
    return env


def _work(root: Path) -> dict[str, Any]:
    work: dict[str, Any] = json.loads(state_file_path(root).read_text(encoding="utf-8"))["works"][0]
    return work


def _mini_repo(base: Path, name: str, h1: str) -> Path:
    root = base / name
    root.mkdir()
    (root / "README.md").write_text(f"# {h1}\n", encoding="utf-8")
    git(root, "init")
    git(root, "add", ".")
    git(root, "commit", "-m", "init")
    return root


# ── one project ──────────────────────────────────────────────────────────────


def test_refresh_writes_the_state_file(repo: Path) -> None:
    records = run_refresh(repo)
    assert len(records) == 1
    assert state_file_path(repo).exists()
    assert records[0].id == repo.resolve().name.lower().replace("_", "-")


def test_refresh_is_idempotent_modulo_provenance(repo: Path) -> None:
    run_refresh(repo)
    first = _content_modulo_provenance(state_file_path(repo))
    run_refresh(repo)
    assert _content_modulo_provenance(state_file_path(repo)) == first


def test_a_hand_planted_editorial_field_survives(repo: Path) -> None:
    run_refresh(repo)
    path = state_file_path(repo)
    env = json.loads(path.read_text(encoding="utf-8"))
    env["works"][0]["importance"] = 9
    path.write_text(json.dumps(env), encoding="utf-8")

    run_refresh(repo)
    after = _work(repo)
    assert after["importance"] == 9  # editorial survived
    assert after["repo"] == "https://github.com/example/fixture"  # derived intact


def test_a_planted_operational_edge_survives_refreshes(repo: Path) -> None:
    run_refresh(repo)
    path = state_file_path(repo)
    env = json.loads(path.read_text(encoding="utf-8"))
    env["works"][0]["relationships"] = [
        {
            "target": "lamp-protocol",
            "type": "consumes_spec_of",
            "edge_class": "operational",
            "note": "reads the lamp protocol's message format",
        }
    ]
    path.write_text(json.dumps(env), encoding="utf-8")

    run_refresh(repo)
    run_refresh(repo)
    edges = _work(repo)["relationships"]
    assert len(edges) == 1
    assert (edges[0]["target"], edges[0]["edge_class"]) == ("lamp-protocol", "operational")


def test_the_state_file_is_absent_until_judged(repo: Path) -> None:
    run_refresh(repo)
    raw = json.loads(state_file_path(repo).read_text(encoding="utf-8"))
    work = raw["works"][0]
    assert raw["keisaku"] == 1
    assert "importance" not in work  # absent until judged, not null
    assert "themes" not in work and "extra" not in work  # empty containers are not facts
    assert "state" not in work  # the hot layer lives in the Kamae 6, never here


def test_refresh_writes_no_hot_layer_and_no_derived_headline(repo: Path) -> None:
    records = run_refresh(repo)
    assert records[0].state is not None and records[0].state.next  # live, in memory
    work = _work(repo)
    assert "state" not in work and "blocked" not in work
    assert "headline" not in work  # the derived headline is a read-time view
    assert "headline" not in work["_keisaku"]["derived_defaults"]


def test_closeout_flags_are_not_persisted_but_description_flags_are(repo: Path) -> None:
    k6 = next((repo / "ho-process").glob("kamae-6-*"))
    k6.write_text("**STATE-SUMMARY**\n- **PROJECT LIFECYCLE** — dev\n", encoding="utf-8")
    (repo / "metadata").mkdir()
    (repo / "metadata" / "description.md").write_text("", encoding="utf-8")
    records = run_refresh(repo)
    assert records[0].provenance is not None
    assert "missing-label: COMPLETED" in records[0].provenance.contract_issues  # live
    assert _work(repo)["_keisaku"]["contract_issues"] == ["description-empty"]


def test_an_authored_headline_survives_refresh(repo: Path) -> None:
    run_refresh(repo)
    path = state_file_path(repo)
    env = json.loads(path.read_text(encoding="utf-8"))
    env["works"][0]["headline"] = "run the walking skeleton against it."  # = the derivation
    path.write_text(json.dumps(env), encoding="utf-8")

    run_refresh(repo)
    run_refresh(repo)
    # No recorded default, so a persisted headline is always the judgment,
    # even one that happens to equal what the NEXT would derive.
    assert _work(repo)["headline"] == "run the walking skeleton against it."


def test_refresh_populates_the_cold_fields(repo: Path) -> None:
    (repo / "pyproject.toml").write_text(
        '[project]\nname = "fixture"\ndependencies = ["typer"]\n', encoding="utf-8"
    )
    (repo / "LICENSE").write_text("MIT License\n", encoding="utf-8")
    record = run_refresh(repo)[0]
    assert record.tech_stack == "Python (typer)"
    assert record.tags == ["python", "typer"]
    assert record.license == "MIT"
    assert record.created is not None
    assert record.provenance is not None
    assert record.provenance.derived_defaults["created"] == record.created


def test_a_read_without_write_changes_nothing(repo: Path) -> None:
    path = write_state(repo, {"id": repo.name.lower(), "name": "Hand", "importance": 6})
    before = path.read_bytes()
    (record,) = refresh_repo(repo, write=False)
    assert record.importance == 6  # the merge saw the real file
    assert record.repo == "https://github.com/example/fixture"  # derived fresh
    assert path.read_bytes() == before


def test_a_read_without_write_honours_a_contract_path(tmp_path: Path) -> None:
    node = _mini_repo(tmp_path, "node", "Node")
    (node / "STATUS.md").write_text(
        "**STATE-SUMMARY**\n- **PROJECT LIFECYCLE** — beta\n", encoding="utf-8"
    )
    (record,) = refresh_repo(node, write=False, contract_path=Path("STATUS.md"))
    assert record.state is not None and record.state.stage == "beta"
    assert not state_file_path(node).exists()


def test_resolve_repo_root_finds_the_git_dir(repo: Path) -> None:
    nested = repo / "src" / "deep"
    nested.mkdir(parents=True)
    assert resolve_repo_root(nested) == repo.resolve()


def test_resolve_repo_root_without_git_returns_start(tmp_path: Path) -> None:
    assert resolve_repo_root(tmp_path) == tmp_path.resolve()


# ── an entry's derived record ────────────────────────────────────────────────


def test_derive_entry_record_seats_a_declared_id(tmp_path: Path) -> None:
    root = _mini_repo(tmp_path, "lamp_controller", "Lamp")
    plain = derive_entry_record(ProjectEntry(path=root))
    assert plain.id == "lamp-controller"
    seated = derive_entry_record(ProjectEntry(path=root, id="lamp"))
    assert seated.id == "lamp"
    assert seated.provenance is not None
    # A declaration is a source: recorded as the id's default, so a changed
    # declaration replaces it at the next refresh, and a judgment still shows.
    assert seated.provenance.derived_defaults["id"] == "lamp"


# ── refresh_all: the manifest walk ───────────────────────────────────────────


def test_refresh_all_seats_a_declared_id_and_skips_missing_roots(tmp_path: Path) -> None:
    root = _mini_repo(tmp_path, "lampmaker", "Lampmaker")
    manifest = KeisakuManifest(
        projects=[
            ProjectEntry(path=root, id="lamp-maker"),
            ProjectEntry(path=tmp_path / "gone"),
        ]
    )
    assert refresh_all(manifest).written == [state_file_path(root.resolve())]
    record = _work(root)
    assert record["id"] == "lamp-maker"
    assert record["_keisaku"]["derived_defaults"]["id"] == "lamp-maker"
    assert refresh_all(manifest).written == []  # unchanged content: nothing written


def test_refresh_all_survives_an_unreadable_state_file(tmp_path: Path) -> None:
    roots = [_mini_repo(tmp_path, name, name.title()) for name in ("one", "two", "three")]
    corrupt = state_file_path(roots[1])
    corrupt.write_text('{"keisaku": 1, "works": [', encoding="utf-8")  # a torn write
    report = refresh_all(KeisakuManifest(projects=[ProjectEntry(path=root) for root in roots]))
    assert report.written == [
        state_file_path(roots[0].resolve()),
        state_file_path(roots[2].resolve()),
    ]
    assert [path for path, _ in report.failed] == [state_file_path(roots[1].resolve())]
    assert report.failed[0][1].startswith("StateFileError: ")
    assert report.failed[0][1].endswith("Expecting value")
    assert corrupt.read_text(encoding="utf-8") == '{"keisaku": 1, "works": ['  # left as it was


def test_refresh_all_skips_a_tree_with_no_git_and_keeps_its_dates(tmp_path: Path) -> None:
    plain = tmp_path / "plain"  # a synced copy: files, no .git
    plain.mkdir()
    (plain / "README.md").write_text("# Plain\n", encoding="utf-8")
    planted = (
        '{"keisaku": 1, "works": [{"id": "plain", "name": "Plain", '
        '"created": "2025-01-01", "last_updated": "2026-10-01"}]}\n'
    )
    state_file_path(plain).write_text(planted, encoding="utf-8")
    report = refresh_all(KeisakuManifest(projects=[ProjectEntry(path=plain)]))
    assert report.no_git == [plain.resolve()] and report.written == []
    assert state_file_path(plain).read_text(encoding="utf-8") == planted


def test_a_null_git_date_never_overwrites_a_known_one(tmp_path: Path) -> None:
    host = _mini_repo(tmp_path, "host", "Host")
    sub = host / "apps" / "fresh"  # inside a repo, but nothing under it is committed
    sub.mkdir(parents=True)
    (sub / "README.md").write_text("# Fresh\n", encoding="utf-8")
    write_state(
        sub, {"id": "fresh", "name": "Fresh", "created": "2025-01-01", "last_updated": "2026-10-01"}
    )
    report = refresh_all(KeisakuManifest(projects=[ProjectEntry(path=sub)]))
    assert report.written == [state_file_path(sub.resolve())]
    record = _work(sub)
    assert record["created"] == "2025-01-01" and record["last_updated"] == "2026-10-01"


def test_a_null_last_updated_beside_a_resolved_created_stays_null(tmp_path: Path) -> None:
    # Git answered (created resolves) and only bookkeeping ever landed, so the
    # known date is the stale one: it is not restored.
    root = tmp_path / "seed"
    (root / "ho-process").mkdir(parents=True)
    (root / "ho-process" / "kamae-1-seed-seed.md").write_text("# seed\n", encoding="utf-8")
    for args in (["init"], ["add", "."], ["commit", "-m", "seed"]):
        git(root, *args)
    write_state(
        root, {"id": "seed", "name": "seed", "created": "2025-01-01", "last_updated": "2026-10-01"}
    )
    refresh_all(KeisakuManifest(projects=[ProjectEntry(path=root)]))
    record = _work(root)
    assert "last_updated" not in record  # null, not the bookkeeping date
    assert record["created"] == "2025-01-01"  # an override: the persisted judgment holds


def test_no_history_and_no_known_dates_leaves_both_null(tmp_path: Path) -> None:
    host = _mini_repo(tmp_path, "host", "Host")
    sub = host / "apps" / "blank"  # inside a repo, nothing committed, nothing known
    sub.mkdir(parents=True)
    write_state(sub, {"id": "blank", "name": "blank"})
    refresh_all(KeisakuManifest(projects=[ProjectEntry(path=sub)]))
    record = _work(sub)
    assert "created" not in record and "last_updated" not in record


def test_refresh_all_never_writes_into_a_read_only_project(tmp_path: Path) -> None:
    vendored = make_project(tmp_path, "vendored")
    mine = make_project(tmp_path, "mine")
    nested = vendored / "tools" / "inner"  # a writable entry inside a read-only folder
    nested.mkdir(parents=True)
    before = snapshot(vendored)
    manifest = KeisakuManifest(
        projects=[
            ProjectEntry(path=vendored, read_only=True),
            ProjectEntry(path=mine),
            ProjectEntry(path=nested),
        ]
    )
    report = refresh_all(manifest)
    assert report.written == [state_file_path(mine.resolve())]
    assert report.read_only == [vendored, nested]
    assert snapshot(vendored) == before


def test_write_if_changed_rewrites_a_hand_edited_file(tmp_path: Path) -> None:
    from keisaku.statefile import write_state_file_if_changed

    path = write_state(tmp_path, {"id": "x", "name": "Hand"})
    records = [WorkRecord(id="x", name="Derived")]
    assert write_state_file_if_changed(path, records) is True  # no _keisaku block on disk
    assert _work(tmp_path)["name"] == "Derived"
    assert write_state_file_if_changed(path, records) is False


def test_git_reads_leave_a_project_byte_for_byte(tmp_path: Path) -> None:
    root = make_project(tmp_path, "lamp")
    subprocess.run(["git", "status"], cwd=root, check=True, capture_output=True)
    before = snapshot(root)
    refresh_repo(root, write=False)
    assert snapshot(root) == before  # the harvesters' git calls write nothing
