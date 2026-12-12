"""The agent face: six tools over the engine. The reads serve current truth
and persist nothing; the one writer is gated by the ownership map read off
the schema, never a hand-kept list, and validated through the record model.
"""

import json
from datetime import date
from pathlib import Path

import anyio
import pytest
from mcp.shared.memory import create_connected_server_and_client_session

from conftest import make_project, write_state
from keisaku import mcp_server
from keisaku.aggregate import compose
from keisaku.manifest import MANIFEST_FILENAME, load_manifest
from keisaku.mcp_server import (
    NEEDS_ME_DAYS,
    _mentions,
    _needs_me,
    drift,
    graph,
    needs_me,
    overview,
    set_editorial,
    work_state,
)
from keisaku.models import Ownership, ownership_map
from keisaku.projection import public_envelope
from keisaku.refresh import refresh_repo
from keisaku.statefile import read_state_file
from keisaku.status_projection import STATUS_FIELDS, compose_status, status_envelope


@pytest.fixture
def face(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    """Two derivable projects with state files (alpha judged, with an edge to
    beta), a family, and the tools pointed at the manifest."""
    alpha = make_project(tmp_path, "alpha")
    beta = make_project(tmp_path, "beta")
    write_state(
        alpha,
        {
            "id": "alpha",
            "name": "Alpha",
            "importance": 8,
            # The canonical shape, `edge_class` explicit: every writer round-trips
            # records through the model, so a defaulted one would change on write.
            "relationships": [
                {"edge_class": "narrative", "target": "beta", "type": "companion_to"}
            ],
        },
    )
    write_state(beta, {"id": "beta", "name": "Beta"})

    manifest = tmp_path / MANIFEST_FILENAME
    manifest.write_text(
        f"""\
version: 1
projects:
  - path: {alpha}
  - path: {beta}
families:
  - id: fam
    name: The Fam
    closeness: bonded
    lead: alpha
    members: [alpha]
    attached: [beta]
""",
        encoding="utf-8",
    )
    monkeypatch.setattr(mcp_server, "_manifest_override", manifest)
    return {"alpha": alpha, "beta": beta, "manifest": manifest}


# ── read tools ───────────────────────────────────────────────────────────────


def test_overview_rows_families_and_counts(face: dict[str, Path]) -> None:
    payload = overview()

    rows = {row["id"]: row for row in payload["works"]}
    assert set(rows) == {"alpha", "beta"}
    assert rows["alpha"]["stage"] == "dev"  # read live from the Kamae 6
    assert rows["alpha"]["last"] == "fixture work."  # COMPLETED, verbatim
    assert rows["alpha"]["headline"] == "more fixture work."
    assert rows["alpha"]["family"] == "fam"
    assert rows["beta"]["family"] == "fam"
    assert payload["families"] == [
        {
            "id": "fam",
            "name": "The Fam",
            "closeness": "bonded",
            "lead": "alpha",
            "members": ["alpha"],
            "attached": ["beta"],
        }
    ]
    assert payload["counts"]["records"] == 2
    assert payload["counts"]["works"] == 2
    assert payload["counts"]["edges"] == 2
    assert payload["counts"]["drift"] == sum(len(v) for v in payload["drift"].values())
    assert payload["generated_at"]


_BLOCKED_K6 = """---
kamae: 6
---

# beta — State Memory

**STATE-SUMMARY**
- **COMPLETED** — 2026-11-16: shipped the fixture. Then more.
- **NEXT** — wait for the vendor. Then build.
- **ACTION ITEMS / BLOCKS** — BLOCKED: the vendor has not answered.
- **PROJECT LIFECYCLE** — dev.
"""


def _block_beta(face: dict[str, Path]) -> None:
    k6 = face["beta"] / "ho-process" / "kamae-6-beta-state-memory.md"
    k6.write_text(_BLOCKED_K6, encoding="utf-8")


def test_overview_row_is_a_status_row(face: dict[str, Path]) -> None:
    # One row builder, two faces: the same keys, in order.
    for row in overview()["works"]:
        assert tuple(row) == STATUS_FIELDS
        assert "_keisaku" not in row  # compact: provenance stays in work_state


def test_overview_reads_a_blocked_holdup_as_blocked(face: dict[str, Path]) -> None:
    _block_beta(face)
    rows = {row["id"]: row for row in overview()["works"]}
    beta = rows["beta"]
    assert beta["blocked"] is True
    assert beta["holdup"] == "BLOCKED: the vendor has not answered."
    assert beta["headline"] == "wait for the vendor."
    assert beta["last_headline"] == "shipped the fixture."
    assert beta["last_date"] == "2026-11-16"
    assert rows["alpha"]["blocked"] is False  # "none blocking" is not a block


def test_overview_and_status_json_agree_on_the_hot_fields(face: dict[str, Path]) -> None:
    # Same input, two feeds (fully live here, hot over persisted there): every
    # field read from the hot layer comes out the same. `stale` and
    # `last_updated` are cold: the fixture's state files carry no git date, so
    # only the live feed can judge staleness. That is the feeds differing, not
    # the rows.
    _block_beta(face)
    live = {row["id"]: row for row in overview()["works"]}
    persisted = status_envelope(compose_status(load_manifest(face["manifest"])), date.today())
    hot = (
        "stage",
        "headline",
        "last",
        "last_headline",
        "last_date",
        "next",
        "holdup",
        "blocked",
        "as_of",
        "age_days",
        "contract_issues",
    )
    assert [row["id"] for row in persisted["works"]] == list(live)
    for row in persisted["works"]:
        assert {k: row[k] for k in hot} == {k: live[row["id"]][k] for k in hot}
    assert live["beta"]["stale"] is False and live["beta"]["age_days"] == 0


class _Later(date):
    """`date.today()` thirty days on: every fixture row ages out of the window."""

    @classmethod
    def today(cls) -> "_Later":
        real = date.today()
        return cls.fromordinal(real.toordinal() + 30)


def test_needs_me_is_blocked_stale_or_recent_in_order(
    face: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = needs_me()  # both fixture projects were touched today
    assert [row["id"] for row in payload["works"]] == ["alpha", "beta"]  # ties: manifest order
    assert payload["count"] == 2 and payload["window_days"] == NEEDS_ME_DAYS == 14
    assert all(tuple(row) == STATUS_FIELDS for row in payload["works"])

    _block_beta(face)
    assert [row["id"] for row in needs_me()["works"]] == ["beta", "alpha"]  # blocked first

    monkeypatch.setattr(mcp_server, "date", _Later)
    aged = needs_me()
    assert [row["id"] for row in aged["works"]] == ["beta"]  # alpha aged out; beta is blocked
    assert aged["works"][0]["age_days"] == 30


def test_needs_me_filter_edges() -> None:
    def row(**values: object) -> dict[str, object]:
        return {"blocked": None, "stale": None, "age_days": None, **values}

    assert _needs_me(row(age_days=14))
    assert not _needs_me(row(age_days=15))
    assert not _needs_me(row())  # no as_of: not recent, not judged
    assert _needs_me(row(age_days=-2))  # a future as_of reads as recent (the ledger flags it)
    assert _needs_me(row(stale=True, age_days=400))
    assert _needs_me(row(blocked=True, age_days=400))
    assert not _needs_me(row(blocked=False, stale=False, age_days=400))


def test_work_state_returns_record_edges_both_directions_and_drift(
    face: dict[str, Path],
) -> None:
    payload = work_state("beta")

    assert payload["work"]["id"] == "beta"
    assert payload["work"]["state"]["stage"] == "dev"
    assert payload["status"] == {
        "headline": "more fixture work.",
        "last_headline": "fixture work.",
        "last_date": None,
        "blocked": False,
        "age_days": 0,
        "stale": False,
    }
    assert "_keisaku" in payload["work"]  # the private face, intact
    # alpha declares companion_to beta: the declared edge and its inferred
    # mirror both touch beta.
    directions = {(e["source"], e["target"], e.get("inferred", False)) for e in payload["edges"]}
    assert directions == {("alpha", "beta", False), ("beta", "alpha", True)}
    assert all(_mentions(item, "beta") for item in payload["drift"])


def test_work_state_carries_the_drift_that_names_the_project(face: dict[str, Path]) -> None:
    write_state(
        face["beta"],
        {"id": "beta", "name": "Beta", "relationships": [{"target": "ghost", "type": "documents"}]},
    )
    assert any("beta -> ghost" in item for item in work_state("beta")["drift"])
    assert not any("ghost" in item for item in work_state("alpha")["drift"])


def test_work_state_unknown_id_errors_pointing_at_overview(face: dict[str, Path]) -> None:
    with pytest.raises(ValueError, match=r"unknown project id 'nowhere'.*overview"):
        work_state("nowhere")


def test_mentions_matches_whole_ids_only() -> None:
    assert _mentions("stale: lantern (as_of ...)", "lantern")
    assert not _mentions("stale: lantern-site (as_of ...)", "lantern")
    assert _mentions("family-member-unknown: fam -> lantern", "lantern")


def test_graph_whole_filtered_and_flags(face: dict[str, Path]) -> None:
    whole = graph()
    assert {(e["source"], e["target"]) for e in whole["edges"]} == {
        ("alpha", "beta"),
        ("beta", "alpha"),
    }
    assert whole["families"][0]["id"] == "fam"
    assert whole["graph_flags"] == []

    filtered = graph(work_id="alpha")
    assert filtered["edges"] and all(
        "alpha" in (e["source"], e["target"]) for e in filtered["edges"]
    )
    assert graph(work_id="nowhere")["edges"] == []


def test_graph_surfaces_dangling_edge_flags(face: dict[str, Path]) -> None:
    write_state(
        face["beta"],
        {
            "id": "beta",
            "name": "Beta",
            "relationships": [{"target": "ghost", "type": "documents"}],
        },
    )
    payload = graph()
    assert any(item.startswith("dangling-edge: beta -> ghost") for item in payload["graph_flags"])


def test_drift_groups_and_count(face: dict[str, Path], tmp_path: Path) -> None:
    payload = drift()
    groups = {k: v for k, v in payload.items() if k != "count"}
    assert set(groups) == {"missing", "stale", "contract_flags", "levels", "graph"}
    assert payload["count"] == sum(len(v) for v in groups.values())

    make_project(tmp_path, "gamma")  # registered and never refreshed
    text = face["manifest"].read_text(encoding="utf-8")
    gamma = f"  - path: {tmp_path / 'gamma'}\nfamilies:"
    face["manifest"].write_text(text.replace("families:", gamma), encoding="utf-8")
    assert "missing-state-file: gamma" in drift()["missing"]


def test_reads_persist_nothing(face: dict[str, Path], tmp_path: Path) -> None:
    bare = make_project(tmp_path, "bare")  # not in the manifest; no state file appears
    snapshots = {
        root: (root / ".keisaku.json").read_bytes() for root in (face["alpha"], face["beta"])
    }

    overview()
    needs_me()
    work_state("alpha")
    graph()
    drift()

    for root, before in snapshots.items():
        assert (root / ".keisaku.json").read_bytes() == before
    assert not (bare / ".keisaku.json").exists()


# ── the write tool ───────────────────────────────────────────────────────────


def test_set_editorial_writes_the_judgment_and_it_survives_regeneration(
    face: dict[str, Path],
) -> None:
    payload = set_editorial("beta", "importance", 7)
    assert payload["work"]["importance"] == 7

    on_disk = read_state_file(face["beta"] / ".keisaku.json") or {}
    assert on_disk["works"][0]["importance"] == 7

    refresh_repo(face["beta"], write=True)  # regeneration
    regenerated = read_state_file(face["beta"] / ".keisaku.json") or {}
    assert regenerated["works"][0]["importance"] == 7  # the merge carries it


def test_set_editorial_override_write_beats_the_derived_default(face: dict[str, Path]) -> None:
    payload = set_editorial("beta", "name", "Beta, Judged")
    assert payload["work"]["name"] == "Beta, Judged"


def test_set_editorial_writes_the_usage_and_availability_axes(face: dict[str, Path]) -> None:
    set_editorial("beta", "availability", "shipped")
    payload = set_editorial("beta", "usage", "others")
    assert payload["work"]["availability"] == "shipped"
    assert payload["work"]["usage"] == "others"

    on_disk = read_state_file(face["beta"] / ".keisaku.json") or {}
    assert on_disk["works"][0]["availability"] == "shipped"
    assert on_disk["works"][0]["usage"] == "others"


def test_set_editorial_refuses_derived_fields_naming_the_class(face: dict[str, Path]) -> None:
    before = (face["beta"] / ".keisaku.json").read_bytes()
    for field_name, ownership in ownership_map().items():
        if ownership is not Ownership.DERIVED:
            continue
        with pytest.raises(ValueError, match=f"'{field_name}' is derived"):
            set_editorial("beta", field_name, "anything")
    assert (face["beta"] / ".keisaku.json").read_bytes() == before


def test_set_editorial_unknown_field_lists_the_writable_surface(face: dict[str, Path]) -> None:
    with pytest.raises(ValueError, match=r"unknown field 'vibes'.*importance"):
        set_editorial("beta", "vibes", 11)


def test_set_editorial_invalid_value_fails_the_record_model(face: dict[str, Path]) -> None:
    before = (face["beta"] / ".keisaku.json").read_bytes()
    with pytest.raises(ValueError, match="invalid value for 'importance'"):
        set_editorial("beta", "importance", 15)  # importance is 1 to 10
    assert (face["beta"] / ".keisaku.json").read_bytes() == before  # nothing landed


def test_set_editorial_null_and_empty_list_withdraw_the_judgment(face: dict[str, Path]) -> None:
    set_editorial("beta", "importance", 7)
    set_editorial("beta", "importance", None)
    on_disk = read_state_file(face["beta"] / ".keisaku.json") or {}
    assert "importance" not in on_disk["works"][0]

    set_editorial("beta", "themes", ["memory"])
    set_editorial("beta", "themes", [])
    on_disk = read_state_file(face["beta"] / ".keisaku.json") or {}
    assert "themes" not in on_disk["works"][0]


def test_set_editorial_unknown_id_names_the_missing_state_file(face: dict[str, Path]) -> None:
    with pytest.raises(ValueError, match="no state file carries 'nowhere'"):
        set_editorial("nowhere", "importance", 5)


def test_set_editorial_touches_only_the_asked_field(face: dict[str, Path]) -> None:
    before = json.loads((face["alpha"] / ".keisaku.json").read_text(encoding="utf-8"))
    set_editorial("alpha", "hero", "The one-line pitch.")
    after = json.loads((face["alpha"] / ".keisaku.json").read_text(encoding="utf-8"))

    changed = {*before["works"][0], *after["works"][0]} - {"hero"}
    for key in changed:
        assert before["works"][0].get(key) == after["works"][0].get(key)
    assert after["works"][0]["hero"] == "The one-line pitch."


def test_set_editorial_visibility_gates_the_public_projection(face: dict[str, Path]) -> None:
    set_editorial("alpha", "visibility", "public")
    envelope = public_envelope(compose(load_manifest(face["manifest"])))
    assert [w["id"] for w in envelope["works"]] == ["alpha"]
    # alpha's edge to the private beta stays out of the feed.
    alpha = envelope["works"][0]
    assert all(e["target"] != "beta" for e in alpha.get("relationships", []))


# ── the protocol layer (an in-memory session through the SDK transport) ──────


def test_session_lists_six_tools_and_round_trips_calls(face: dict[str, Path]) -> None:
    async def go() -> None:
        async with create_connected_server_and_client_session(mcp_server.server) as session:
            listed = await session.list_tools()
            assert {tool.name for tool in listed.tools} == {
                "overview",
                "needs_me",
                "work_state",
                "graph",
                "drift",
                "set_editorial",
            }
            assert all(tool.description for tool in listed.tools)

            result = await session.call_tool("work_state", {"work_id": "alpha"})
            assert not result.isError
            assert result.structuredContent is not None
            assert result.structuredContent["work"]["id"] == "alpha"

            listed_needs = await session.call_tool("needs_me", {})
            assert not listed_needs.isError
            assert listed_needs.structuredContent is not None
            assert listed_needs.structuredContent["count"] == 2

            instructions = (await session.initialize()).instructions or ""
            assert "name — stage — headline" in instructions
            assert "needs_me()" in instructions

            error = await session.call_tool("work_state", {"work_id": "nowhere"})
            assert error.isError  # the ValueError crosses as a tool error

    anyio.run(go)


# ── finding the manifest ─────────────────────────────────────────────────────


def test_without_a_manifest_the_tools_say_where_they_looked(
    face: dict[str, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(mcp_server, "_manifest_override", None)
    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.setenv("HOME", str(empty))
    monkeypatch.chdir(empty)
    with pytest.raises(ValueError, match=r"(?s)no manifest found.*keisaku init"):
        overview()


def test_without_an_override_the_lookup_finds_the_manifest(
    face: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(mcp_server, "_manifest_override", None)
    monkeypatch.chdir(face["manifest"].parent)  # ./keisaku.yaml
    assert [row["id"] for row in overview()["works"]] == ["alpha", "beta"]


def test_configure_points_the_tools_at_a_manifest(
    face: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(mcp_server, "_manifest_override", None)
    mcp_server.configure(face["manifest"])
    assert mcp_server._manifest_override == face["manifest"]
    assert any(row["id"] == "alpha" for row in overview()["works"])


def test_the_instructions_are_general() -> None:
    text = mcp_server.INSTRUCTIONS
    for tool in ("overview()", "needs_me()", "work_state(work_id)", "graph()", "drift()"):
        assert tool in text
    assert "set_editorial" in text
    assert "alpha" not in text and "lantern" not in text  # no one's projects
