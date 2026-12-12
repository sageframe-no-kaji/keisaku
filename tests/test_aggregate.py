"""Composition: the union, inverse inference, the compose-time views, and the
drift ledger. Compose adds views, never sources. Fixture state files under
tmp_path; every project is invented.
"""

import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from keisaku.aggregate import (
    DriftReport,
    Edge,
    age_days,
    assemble,
    compose,
    derive_blocked,
    derive_in_production,
    feed_ids,
    full_envelope,
    infer_edges,
    is_stale,
)
from keisaku.manifest import FamilyEntry, KeisakuManifest, ProjectEntry
from keisaku.models import SPEC_VERSION, Stage, StateBlock, Usage, WorkRecord, dump_record
from test_overlay import write_k6

# ── fixture helpers ──────────────────────────────────────────────────────────


def _record(work_id: str, **extra: Any) -> dict[str, Any]:
    return {"id": work_id, "name": work_id.title(), **extra}


def _state_file(root: Path, *works: dict[str, Any]) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    path = root / ".keisaku.json"
    path.write_text(json.dumps({"keisaku": 1, "works": list(works)}, indent=2) + "\n", "utf-8")
    return path


def _manifest(*roots: Path, **kwargs: Any) -> KeisakuManifest:
    return KeisakuManifest(projects=[ProjectEntry(path=root) for root in roots], **kwargs)


def _work(work_id: str, **extra: Any) -> WorkRecord:
    return WorkRecord.model_validate(_record(work_id, **extra))


# ── compose: the union ───────────────────────────────────────────────────────


def test_compose_unions_every_project_in_manifest_order(tmp_path: Path) -> None:
    _state_file(tmp_path / "alpha", _record("alpha"))
    _state_file(tmp_path / "beta", _record("beta"), _record("beta-docs"))
    agg = compose(_manifest(tmp_path / "alpha", tmp_path / "beta"))
    assert [record.id for record in agg.records] == ["alpha", "beta", "beta-docs"]
    assert agg.generated_at


def test_compose_never_mutates_state_files_or_records(tmp_path: Path) -> None:
    # The inferred mirror appears in the edge list, not in any record, and
    # the files stay byte-identical.
    path_a = _state_file(
        tmp_path / "a", _record("a", relationships=[{"target": "b", "type": "paired_with"}])
    )
    path_b = _state_file(tmp_path / "b", _record("b"))
    before = (path_a.read_bytes(), path_b.read_bytes())
    agg = compose(_manifest(tmp_path / "a", tmp_path / "b"))
    assert (path_a.read_bytes(), path_b.read_bytes()) == before
    b = next(record for record in agg.records if record.id == "b")
    assert b.relationships == []
    assert sum(1 for edge in agg.edges if edge.inferred) == 1


def test_an_empty_manifest_composes_empty() -> None:
    agg = compose(KeisakuManifest())
    assert agg.records == [] and agg.edges == [] and agg.drift.items() == []


# ── compose: source degradations flag, never throw ──────────────────────────


def test_missing_root_flags(tmp_path: Path) -> None:
    agg = compose(_manifest(tmp_path / "ghost"))
    assert agg.drift.missing == [f"missing-root: {tmp_path / 'ghost'}"]
    assert agg.records == []


def test_missing_state_file_flags(tmp_path: Path) -> None:
    (tmp_path / "bare").mkdir()
    agg = compose(_manifest(tmp_path / "bare"))
    assert agg.drift.missing == ["missing-state-file: bare"]


def test_unreadable_state_file_flags(tmp_path: Path) -> None:
    root = tmp_path / "broken"
    root.mkdir()
    (root / ".keisaku.json").write_text("{not json", encoding="utf-8")
    agg = compose(_manifest(root))
    (flag,) = agg.drift.missing
    assert flag.startswith("unreadable-state-file: broken")


def test_invalid_record_flags_and_valid_siblings_survive(tmp_path: Path) -> None:
    root = tmp_path / "mixed"
    _state_file(root, _record("good"), {"id": "bad", "importance": 99})
    agg = compose(_manifest(root))
    assert [record.id for record in agg.records] == ["good"]
    assert "unreadable-state-file: mixed (invalid record bad)" in agg.drift.missing


def test_a_persisted_state_is_ignored_at_read(tmp_path: Path) -> None:
    # The hot layer's one home is the state-summary block. No Kamae 6, no
    # hot layer, whatever the file says.
    _state_file(tmp_path / "r", _record("r", state={"stage": "dev", "as_of": "2026-07-01"}))
    (record,) = compose(_manifest(tmp_path / "r")).records
    assert record.state is None


# ── inference: the inverse-edge rule ─────────────────────────────────────────


def _rec(work_id: str, *rels: dict[str, Any]) -> WorkRecord:
    return _work(work_id, relationships=list(rels))


def test_symmetric_types_mirror_both_endpoints() -> None:
    edges = infer_edges([_rec("a", {"target": "b", "type": "paired_with"}), _rec("b")])
    assert [(e.source, e.target, e.inferred) for e in edges] == [
        ("a", "b", False),
        ("b", "a", True),
    ]
    assert all(e.declared_on == "a" for e in edges)


def test_companion_to_mirrors() -> None:
    edges = infer_edges([_rec("a", {"target": "b", "type": "companion_to"}), _rec("b")])
    assert [(e.source, e.target, e.inferred) for e in edges] == [
        ("a", "b", False),
        ("b", "a", True),
    ]


def test_succeeds_canonicalises_flipped_not_mirrored() -> None:
    # "A succeeds B" is "B succeeded_by A": one edge, canonical direction,
    # declared (not inferred).
    edges = infer_edges([_rec("a", {"target": "b", "type": "succeeds"}), _rec("b")])
    assert [(e.source, e.target, e.type, e.inferred) for e in edges] == [
        ("b", "a", "succeeded_by", False)
    ]
    assert edges[0].declared_on == "a"


def test_succeeded_by_stays_directed_as_declared() -> None:
    edges = infer_edges([_rec("a", {"target": "b", "type": "succeeded_by"}), _rec("b")])
    assert [(e.source, e.target, e.inferred) for e in edges] == [("a", "b", False)]


def test_directed_types_do_not_mirror_and_qualifiers_ride() -> None:
    edges = infer_edges(
        [
            _rec(
                "a",
                {"target": "b", "type": "documents", "strength": 3, "note": "n"},
                {"target": "b", "type": "descends_from", "articulated_in": "c"},
            ),
            _rec("b"),
        ]
    )
    assert len(edges) == 2
    assert (edges[0].strength, edges[0].note) == (3, "n")
    assert edges[1].articulated_in == "c"
    assert not any(edge.inferred for edge in edges)


def test_operational_edges_ride_directed() -> None:
    edges = infer_edges(
        [
            _rec(
                "reader",
                {"target": "spec", "type": "consumes_spec_of", "edge_class": "operational"},
            ),
            _rec("spec"),
        ]
    )
    assert [(e.source, e.target, e.edge_class, e.inferred) for e in edges] == [
        ("reader", "spec", "operational", False)
    ]


def test_edge_dump_drops_null_qualifiers() -> None:
    dumped = Edge(
        source="a", target="b", type="descends_from", edge_class="narrative", declared_on="a"
    ).dump()
    assert dumped == {
        "source": "a",
        "target": "b",
        "type": "descends_from",
        "edge_class": "narrative",
        "declared_on": "a",
        "inferred": False,
    }


# ── drift: staleness, computed here and never stored ────────────────────────


def _stateful(
    base: Path, work_id: str, as_of: str | None, last_updated: str | None, **extra: Any
) -> Path:
    """A project whose state file holds the cold date and whose Kamae 6
    holds the hot one; `as_of=None` writes no Kamae 6."""
    root = base / work_id
    record = _record(work_id, **extra)
    if last_updated:
        record["last_updated"] = last_updated
    _state_file(root, record)
    if as_of is not None:
        write_k6(root, as_of=as_of)
    return root


def test_stale_when_as_of_precedes_last_updated(tmp_path: Path) -> None:
    root = _stateful(tmp_path, "r", "2026-07-01", "2026-07-10")
    agg = compose(_manifest(root))
    assert agg.drift.stale == ["stale: r (as_of 2026-07-01 < last_updated 2026-07-10)"]


def test_not_stale_when_equal_or_newer(tmp_path: Path) -> None:
    agg = compose(
        _manifest(
            _stateful(tmp_path, "r", "2026-07-10", "2026-07-10"),
            _stateful(tmp_path, "r2", "2026-07-11", "2026-07-10"),
        )
    )
    assert agg.drift.stale == []


def test_no_staleness_verdict_without_both_dates(tmp_path: Path) -> None:
    agg = compose(
        _manifest(
            _stateful(tmp_path, "no-as-of", None, "2026-07-10"),
            _stateful(tmp_path, "no-updated", "2026-07-01", None),
            _stateful(tmp_path, "no-state", None, None),
        )
    )
    assert agg.drift.stale == []


def test_is_stale_matches_the_ledger_line_for_line(tmp_path: Path) -> None:
    agg = compose(
        _manifest(
            _stateful(tmp_path, "old", "2026-07-01", "2026-07-10"),
            _stateful(tmp_path, "same", "2026-07-10", "2026-07-10"),
            _stateful(tmp_path, "fresh", "2026-07-11", "2026-07-10"),
            _stateful(tmp_path, "no-as-of", None, "2026-07-10"),
            _stateful(tmp_path, "no-state", None, None),
        )
    )
    verdicts = {record.id: is_stale(record) for record in agg.records}
    assert verdicts == {
        "old": True,
        "same": False,
        "fresh": False,
        "no-as-of": None,
        "no-state": None,
    }
    flagged = {line.split()[1] for line in agg.drift.stale}
    assert flagged == {work_id for work_id, stale in verdicts.items() if stale}


def test_age_days_is_whole_days_from_an_injected_today() -> None:
    today = date(2026, 11, 8)
    assert age_days("2026-11-08", today) == 0
    assert age_days("2026-09-16", today) == 53
    assert age_days("2026-07-19T10:00:00", today) == 112  # the date prefix counts
    assert age_days(None, today) is None
    assert age_days("", today) is None


# ── drift: contract flags and the graph ledger ──────────────────────────────


def test_contract_flags_surface(tmp_path: Path) -> None:
    _state_file(
        tmp_path / "r",
        _record(
            "quiet",
            _keisaku={
                "generated_at": "x",
                "generator_version": "1",
                "contract_issues": ["description-empty"],
            },
        ),
    )
    agg = compose(_manifest(tmp_path / "r"))
    # The live closeout flag (no Kamae 6) joins the persisted description flag.
    assert agg.drift.contract_flags == [
        "contract-flags: quiet: no-contract-source, description-empty"
    ]


def test_dangling_edge_targets_flag(tmp_path: Path) -> None:
    _state_file(
        tmp_path / "r", _record("a", relationships=[{"target": "ghost", "type": "descends_from"}])
    )
    agg = compose(_manifest(tmp_path / "r"))
    assert agg.drift.graph == ["dangling-edge: a -> ghost (descends_from)"]


def test_dangling_flipped_source_flags(tmp_path: Path) -> None:
    # "a succeeds ghost" canonicalises to ghost -> a; the missing endpoint is
    # the flipped source, and the flag still names the declaring record.
    _state_file(
        tmp_path / "r", _record("a", relationships=[{"target": "ghost", "type": "succeeds"}])
    )
    agg = compose(_manifest(tmp_path / "r"))
    assert agg.drift.graph == ["dangling-edge: a -> ghost (succeeded_by)"]


def test_duplicate_ids_flag_with_origins(tmp_path: Path) -> None:
    _state_file(tmp_path / "one", _record("same"))
    _state_file(tmp_path / "two", _record("same"))
    agg = compose(_manifest(tmp_path / "one", tmp_path / "two"))
    assert agg.drift.graph == ["duplicate-id: same (one, two)"]


def test_drift_items_flatten_in_report_order(tmp_path: Path) -> None:
    root = _stateful(tmp_path, "r", "2026-01-01", "2026-07-10")
    agg = compose(_manifest(root, tmp_path / "ghost"))
    items = agg.drift.items()
    assert items[0].startswith("missing-root:")
    assert items[1].startswith("stale:")


# ── the full envelope ────────────────────────────────────────────────────────


def test_full_envelope_shape(tmp_path: Path) -> None:
    _state_file(
        tmp_path / "r", _record("a", relationships=[{"target": "a", "type": "paired_with"}])
    )
    write_k6(tmp_path / "r", next_text="open the next ho")
    envelope = full_envelope(compose(_manifest(tmp_path / "r")))
    assert envelope["keisaku"] == SPEC_VERSION
    assert envelope["generated_at"]
    assert envelope["works"][0]["state"]["next"] == "open the next ho"  # private faces intact
    assert [edge["type"] for edge in envelope["edges"]] == ["paired_with", "paired_with"]
    assert set(envelope["drift"]) == {"missing", "stale", "contract_flags", "levels", "graph"}
    assert set(envelope) == {
        "keisaku",
        "generated_at",
        "labels",
        "types",
        "themes",
        "doors",
        "families",
        "works",
        "edges",
        "drift",
    }


# ── families: compose-time stamping ──────────────────────────────────────────


def _family_manifest(tmp_path: Path) -> KeisakuManifest:
    _state_file(tmp_path / "lantern", _record("lantern"))
    _state_file(tmp_path / "wick", _record("wick"))
    _state_file(tmp_path / "viewer", _record("lantern-viewer"))
    _state_file(tmp_path / "solo", _record("solo"))
    return KeisakuManifest.model_validate(
        {
            "projects": [
                {"path": str(tmp_path / name)} for name in ("lantern", "wick", "viewer", "solo")
            ],
            "families": [
                {
                    "id": "lamps",
                    "name": "The Lamps",
                    "closeness": "bonded",
                    "lead": "lantern",
                    "members": ["lantern", "wick"],
                    "attached": ["lantern-viewer"],
                }
            ],
        }
    )


def test_compose_stamps_family_and_role(tmp_path: Path) -> None:
    agg = compose(_family_manifest(tmp_path))
    by_id = {record.id: record for record in agg.records}
    assert (by_id["lantern"].family, by_id["lantern"].family_role) == ("lamps", "lead")
    assert (by_id["wick"].family, by_id["wick"].family_role) == ("lamps", "member")
    assert (by_id["lantern-viewer"].family, by_id["lantern-viewer"].family_role) == (
        "lamps",
        "attached",
    )
    assert (by_id["solo"].family, by_id["solo"].family_role) == (None, None)


def test_family_stamp_is_never_persisted(tmp_path: Path) -> None:
    manifest = _family_manifest(tmp_path)
    before = (tmp_path / "lantern" / ".keisaku.json").read_bytes()
    compose(manifest)
    assert (tmp_path / "lantern" / ".keisaku.json").read_bytes() == before
    assert b"family" not in before


def test_family_member_unknown_flags(tmp_path: Path) -> None:
    manifest = _family_manifest(tmp_path)
    manifest.families[0].attached.append("ghost-viewer")
    agg = compose(manifest)
    assert "family-member-unknown: lamps -> ghost-viewer" in agg.drift.graph


def test_full_envelope_carries_the_families_block(tmp_path: Path) -> None:
    envelope = full_envelope(compose(_family_manifest(tmp_path)))
    assert envelope["families"] == [
        {
            "id": "lamps",
            "name": "The Lamps",
            "closeness": "bonded",
            "lead": "lantern",
            "members": ["lantern", "wick"],
            "attached": ["lantern-viewer"],
        }
    ]
    works = {work["id"]: work for work in envelope["works"]}
    assert (works["lantern-viewer"]["family"], works["lantern-viewer"]["family_role"]) == (
        "lamps",
        "attached",
    )
    assert "family" not in works["solo"]  # absent, not null


# ── blocked: the tri-state compose view ─────────────────────────────────────


def test_derive_blocked_truth_table() -> None:
    assert derive_blocked(StateBlock(holdup="BLOCKED: key rotation")) is True
    assert derive_blocked(StateBlock(holdup="waiting on the schema ruling")) is False
    assert derive_blocked(StateBlock(holdup="BLOCKED on the key")) is True
    assert derive_blocked(StateBlock(holdup="No BLOCKED condition known.")) is False
    assert derive_blocked(StateBlock(stage=Stage.DEV)) is False  # parsed, clear
    assert derive_blocked(None) is None  # no block: unknown, not "not blocked"
    assert derive_blocked(StateBlock(holdup="tag pending; BLOCKED: x")) is False  # head only


def test_compose_stamps_blocked_and_never_persists_it(tmp_path: Path) -> None:
    roots = {name: tmp_path / name for name in ("hot", "calm", "mute")}
    paths = [_state_file(root, _record(name)) for name, root in roots.items()]
    write_k6(roots["hot"], holdup="BLOCKED: quota gate")
    write_k6(roots["calm"])
    before = [path.read_bytes() for path in paths]
    agg = compose(_manifest(*roots.values()))
    by_id = {record.id: record for record in agg.records}
    assert by_id["hot"].blocked is True
    assert by_id["calm"].blocked is False
    assert by_id["mute"].blocked is None
    assert [path.read_bytes() for path in paths] == before
    assert all(b"blocked" not in raw for raw in before)


def test_hand_planted_blocked_is_clobbered_by_the_compose(tmp_path: Path) -> None:
    # Derived: recomputed from `state` on every compose, so a value planted in
    # a state file never survives into the view.
    _state_file(tmp_path / "r", _record("calm", blocked=True, status_bucket="production"))
    write_k6(tmp_path / "r")
    (record,) = compose(_manifest(tmp_path / "r")).records
    assert record.blocked is False
    assert record.status_bucket == "in-development"


# ── status_bucket: the public reading of the stage ──────────────────────────


@pytest.mark.parametrize(
    ("stage", "bucket"),
    [
        ("production", "production"),
        ("beta", "in-development"),
        ("dev", "in-development"),
        ("kamae", "seed"),
        (None, None),
    ],
)
def test_status_bucket_reads_the_stage(stage: str | None, bucket: str | None) -> None:
    record = _work("w", state={"stage": stage} if stage else None)
    agg = assemble(KeisakuManifest(), [(record, "r")], DriftReport())
    assert agg.records[0].status_bucket == bucket


# ── in_production: the usage-driven default ─────────────────────────────────


@pytest.mark.parametrize(
    ("stage", "usage", "expected"),
    [
        (Stage.PRODUCTION, Usage.OTHERS, True),
        (Stage.BETA, Usage.ME, True),  # a beta its maker runs daily is in production
        (Stage.DEV, Usage.ME, True),
        (Stage.DEV, Usage.NONE, False),
        (Stage.KAMAE, Usage.ME, False),  # a seed never counts, even when used
        (Stage.KAMAE, Usage.NONE, False),
        (None, Usage.ME, True),  # no parsed stage, but real usage still counts
        (None, Usage.NONE, False),
        (Stage.PRODUCTION, None, None),  # usage unjudged: unknown, never a silent false
        (None, None, None),
    ],
)
def test_in_production_truth_table(
    stage: Stage | None, usage: Usage | None, expected: bool | None
) -> None:
    assert derive_in_production(stage, usage) is expected


def test_in_production_is_stamped_at_compose() -> None:
    daily = _work("p", usage="me", state={"stage": "beta"})
    seed = _work("s", usage="me", state={"stage": "kamae"})
    unset = _work("u", state={"stage": "production"})
    agg = assemble(KeisakuManifest(), [(daily, "r"), (seed, "r"), (unset, "r")], DriftReport())
    by_id = {record.id: record for record in agg.records}
    assert by_id["p"].in_production is True
    assert by_id["s"].in_production is False
    assert by_id["u"].in_production is None


def test_an_authored_in_production_beats_the_default() -> None:
    demo = _work("d", usage="me", state={"stage": "dev"}, in_production=False)
    agg = assemble(KeisakuManifest(), [(demo, "r")], DriftReport())
    assert agg.records[0].in_production is False


def test_the_axes_are_absent_until_authored() -> None:
    dumped = dump_record(_work("x"))
    assert not {"availability", "usage", "in_production"} & set(dumped)


# ── what the feed withholds is flagged ──────────────────────────────────────


def test_feed_ids_are_the_public_non_companion_unduplicated_records() -> None:
    records = [
        _work("open", visibility="public"),
        _work("closed", visibility="private"),
        _work("unjudged"),
        _work("twice", visibility="public"),
        _work("twice", visibility="public"),
    ]
    companion = _work("site", visibility="public")
    companion.companion_of = "open"
    assert feed_ids([*records, companion]) == {"open"}


def test_edges_and_leads_pointing_outside_the_feed_flag() -> None:
    declarer = _work(
        "a",
        visibility="public",
        relationships=[
            {"target": "b", "type": "documents"},
            {"target": "c", "type": "descends_from", "articulated_in": "b"},
            {"target": "b", "type": "part_of", "edge_class": "operational"},
            {"target": "ghost", "type": "documents"},
        ],
    )
    manifest = KeisakuManifest(
        families=[FamilyEntry(id="fam", name="Fam", lead="b", members=["a", "b"])]
    )
    agg = assemble(
        manifest,
        [(declarer, "r"), (_work("b"), "r"), (_work("c", visibility="public"), "r")],
        DriftReport(),
    )
    assert agg.drift.graph == [
        "dangling-edge: a -> ghost (documents)",  # dangling, not private: flagged once
        "edge-to-private: a -> b (documents)",
        "articulated-in-private: a -> b",
        "family-lead-private: fam -> b",
    ]


def test_private_declarers_and_inferred_mirrors_do_not_flag() -> None:
    # The private record declares a symmetric edge to a public one: neither
    # its own edge nor the inferred mirror flags. The flag is for public
    # records' declared edges only.
    private = _work("b", relationships=[{"target": "a", "type": "companion_to"}])
    agg = assemble(
        KeisakuManifest(), [(_work("a", visibility="public"), "r"), (private, "r")], DriftReport()
    )
    assert agg.drift.graph == []


def test_a_duplicated_public_id_is_withheld_and_flagged() -> None:
    agg = assemble(
        KeisakuManifest(),
        [(_work("same", visibility="public"), "one"), (_work("same"), "two")],
        DriftReport(),
    )
    assert agg.drift.graph == ["duplicate-id: same (one, two)", "duplicate-id-withheld: same"]
