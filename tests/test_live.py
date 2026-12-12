"""The per-entry readers and the live read. Persisted reads report their gaps;
live reads derive fresh and persist nothing, while the drift ledger keeps
pointing at the persisted record's gaps."""

from pathlib import Path

from conftest import make_project, snapshot, write_state
from keisaku.aggregate import (
    DriftReport,
    RepoOrigin,
    load_entry_records,
    load_overlaid_records,
)
from keisaku.live import (
    compose_focused,
    compose_live,
    home_entry,
    live_entry_records,
    live_records,
)
from keisaku.manifest import KeisakuManifest, ProjectEntry


def _manifest(*roots: Path) -> KeisakuManifest:
    return KeisakuManifest(projects=[ProjectEntry(path=root) for root in roots])


# ── the drift report ─────────────────────────────────────────────────────────


def test_the_drift_report_flattens_in_report_order() -> None:
    drift = DriftReport(missing=["m"], stale=["s"], contract_flags=["c"], graph=["g"])
    drift.levels.append("t")
    assert drift.items() == ["m", "s", "c", "t", "g"]
    assert drift.dump()["graph"] == ["g"]


# ── the persisted reader ─────────────────────────────────────────────────────


def test_load_entry_records_reads_and_stamps_the_state_file(tmp_path: Path) -> None:
    root = make_project(tmp_path, "site")
    write_state(root, {"id": "site", "name": "Site"}, {"id": "site-docs", "name": "Docs"})
    entry = ProjectEntry(path=root, companion_of="app", role="sales")
    drift = DriftReport()
    records = load_entry_records(entry, drift)
    assert [r.id for r, _ in records] == ["site", "site-docs"]
    assert all((r.companion_of, r.companion_role) == ("app", "sales") for r, _ in records)
    origin = records[0][1]
    assert isinstance(origin, RepoOrigin) and origin == "site" and origin.entry is entry
    assert drift.items() == []
    assert records[0][0].state is None  # cold: no hot layer from the file


def test_load_entry_records_flags_every_gap(tmp_path: Path) -> None:
    drift = DriftReport()
    assert load_entry_records(ProjectEntry(path=tmp_path / "ghost"), drift) == []
    bare = tmp_path / "bare"
    bare.mkdir()
    assert load_entry_records(ProjectEntry(path=bare), drift) == []
    torn = tmp_path / "torn"
    torn.mkdir()
    (torn / ".keisaku.json").write_text('{"keisaku": 1, "works": [', encoding="utf-8")
    assert load_entry_records(ProjectEntry(path=torn), drift) == []
    mixed = tmp_path / "mixed"
    mixed.mkdir()
    write_state(mixed, {"id": "good", "name": "Good"}, {"name": "no id"}, "not a record")  # type: ignore[arg-type]  # a non-dict entry is the case under test
    assert [r.id for r, _ in load_entry_records(ProjectEntry(path=mixed), drift)] == ["good"]
    assert drift.missing == [
        f"missing-root: {tmp_path / 'ghost'}",
        "missing-state-file: bare",
        "unreadable-state-file: torn (Expecting value)",
        "unreadable-state-file: mixed (invalid record ?)",
        "unreadable-state-file: mixed (invalid record ?)",
    ]


def test_a_read_only_entry_is_derived_fresh_and_ignores_any_state_file(tmp_path: Path) -> None:
    root = make_project(tmp_path, "vendored")
    write_state(root, {"id": "vendored", "name": "Hand", "importance": 9, "visibility": "public"})
    before = snapshot(root)
    drift = DriftReport()
    ((record, _),) = load_entry_records(
        ProjectEntry(path=root, read_only=True, id="the-vendored"), drift
    )
    assert record.id == "the-vendored"  # the declared id is seated
    assert record.name == "Vendored"  # derived, not the file's
    assert record.importance is None and record.visibility is None  # no judgments
    assert drift.items() == []
    assert snapshot(root) == before


def test_load_overlaid_records_adds_the_live_hot_layer(tmp_path: Path) -> None:
    root = make_project(tmp_path, "lamp")
    write_state(root, {"id": "lamp", "name": "Lamp"})
    ((record, _),) = load_overlaid_records(ProjectEntry(path=root), DriftReport())
    assert record.state is not None and record.state.next == "more fixture work."
    assert record.headline == "more fixture work."
    assert load_overlaid_records(ProjectEntry(path=tmp_path / "ghost"), DriftReport()) == []


# ── the live read ────────────────────────────────────────────────────────────


def test_live_serves_the_derivation_and_still_flags_a_missing_state_file(tmp_path: Path) -> None:
    root = make_project(tmp_path, "fresh")
    drift = DriftReport()
    ((record, origin),) = live_records(_manifest(root), drift)
    assert record.repo == "https://github.com/example/fresh"  # derived live
    assert record.headline == "more fixture work."  # overlaid
    assert origin == "fresh"
    assert drift.missing == ["missing-state-file: fresh"]
    assert not (root / ".keisaku.json").exists()  # reads persist nothing


def test_live_merges_judgments_from_disk_without_touching_it(tmp_path: Path) -> None:
    root = make_project(tmp_path, "judged")
    path = write_state(root, {"id": "judged", "name": "Judged", "importance": 8, "repo": "stale"})
    before = path.read_bytes()
    drift = DriftReport()
    ((record, _),) = live_records(_manifest(root), drift)
    assert record.importance == 8  # the judgment rides the live derivation
    assert record.repo == "https://github.com/example/judged"  # derived fields fresh
    assert path.read_bytes() == before
    assert drift.items() == []


def test_live_seats_a_declared_id_before_any_refresh(tmp_path: Path) -> None:
    root = make_project(tmp_path, "lamp_controller")
    ((record, _),) = live_entry_records(ProjectEntry(path=root, id="lamp"), DriftReport())
    assert record.id == "lamp"


def test_live_reads_a_read_only_project_without_its_file(tmp_path: Path) -> None:
    root = make_project(tmp_path, "vendored")
    write_state(root, {"id": "vendored", "name": "Hand", "importance": 9})
    before = snapshot(root)
    drift = DriftReport()
    ((record, _),) = live_entry_records(ProjectEntry(path=root, read_only=True), drift)
    assert record.name == "Vendored" and record.importance is None
    assert record.state is not None
    assert drift.items() == []  # a read-only project is never expected to have a file
    assert snapshot(root) == before


def test_live_serves_the_derivation_over_a_torn_state_file(tmp_path: Path) -> None:
    root = make_project(tmp_path, "torn")
    (root / ".keisaku.json").write_text("{", encoding="utf-8")
    drift = DriftReport()
    ((record, _),) = live_entry_records(ProjectEntry(path=root), drift)
    assert record.id == "torn"
    assert drift.missing == [
        "unreadable-state-file: torn (Expecting property name enclosed in double quotes)"
    ]


def test_live_missing_root_flags_and_derives_nothing(tmp_path: Path) -> None:
    drift = DriftReport()
    assert live_records(_manifest(tmp_path / "ghost"), drift) == []
    assert drift.missing == [f"missing-root: {tmp_path / 'ghost'}"]


def test_live_stamps_the_companion_relation(tmp_path: Path) -> None:
    root = make_project(tmp_path, "site")
    entry = ProjectEntry(path=root, companion_of="app", role="demo")
    ((record, _),) = live_entry_records(entry, DriftReport())
    assert (record.companion_of, record.companion_role) == ("app", "demo")


# ── home_entry ───────────────────────────────────────────────────────────────


def test_home_entry_finds_the_entry_whose_record_carries_the_id(tmp_path: Path) -> None:
    a = make_project(tmp_path, "alpha")
    b = make_project(tmp_path, "beta")
    c = make_project(tmp_path, "gamma")
    write_state(a, {"id": "alpha", "name": "Alpha"})
    write_state(b, {"id": "chosen-beta", "name": "Beta"})
    manifest = KeisakuManifest(
        projects=[ProjectEntry(path=a), ProjectEntry(path=b), ProjectEntry(path=c, read_only=True)]
    )
    assert home_entry(manifest, "chosen-beta") is manifest.projects[1]
    assert home_entry(manifest, "alpha") is manifest.projects[0]
    assert home_entry(manifest, "gamma") is manifest.projects[2]  # derived, read-only
    assert home_entry(manifest, "nowhere") is None


# ── the live compositions ────────────────────────────────────────────────────


def test_compose_live_derives_every_project_and_keeps_the_membership(tmp_path: Path) -> None:
    a = make_project(tmp_path, "alpha")
    b = make_project(tmp_path, "beta")
    write_state(a, {"id": "alpha", "name": "Alpha", "repo": "stale", "visibility": "public"})
    before = snapshot(tmp_path)
    agg = compose_live(_manifest(a, b, tmp_path / "ghost"))
    assert [record.id for record in agg.members] == ["alpha", "beta"]
    alpha = agg.members[0]
    assert alpha.repo == "https://github.com/example/alpha"  # derived, not the file's
    assert alpha.visibility == "public"  # the judgment rides
    assert alpha.blocked is False and alpha.status_bucket == "in-development"  # composed
    assert agg.drift.missing == ["missing-state-file: beta", f"missing-root: {tmp_path / 'ghost'}"]
    assert snapshot(tmp_path) == before  # reads persist nothing


def test_compose_focused_derives_the_home_and_reads_the_rest_from_disk(tmp_path: Path) -> None:
    a = make_project(tmp_path, "alpha")
    b = make_project(tmp_path, "beta")
    write_state(a, {"id": "alpha", "name": "Alpha", "repo": "stale-a"})
    write_state(
        b,
        {
            "id": "beta",
            "name": "Beta",
            "repo": "stale-b",
            "relationships": [{"target": "alpha", "type": "paired_with"}],
        },
    )
    before = snapshot(tmp_path)
    agg = compose_focused(_manifest(a, b), "alpha")
    by_id = {record.id: record for record in agg.records}
    assert by_id["alpha"].repo == "https://github.com/example/alpha"  # live
    assert by_id["beta"].repo == "stale-b"  # from disk
    assert [(e.source, e.target) for e in agg.edges] == [("beta", "alpha"), ("alpha", "beta")]
    assert snapshot(tmp_path) == before


def test_compose_focused_on_an_unknown_id_is_the_persisted_compose(tmp_path: Path) -> None:
    a = make_project(tmp_path, "alpha")
    write_state(a, {"id": "alpha", "name": "Alpha", "repo": "stale-a"})
    (record,) = compose_focused(_manifest(a), "nowhere").records
    assert record.repo == "stale-a"
