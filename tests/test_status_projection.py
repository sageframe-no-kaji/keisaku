"""The status projection: membership by manifest entry, the field set on
every row, hot live over cold persisted, and the full drift ledger."""

import datetime
import json
from pathlib import Path
from typing import Any

from conftest import make_project, write_state
from keisaku.ingest.closeout import is_closeout_issue
from keisaku.manifest import FamilyEntry, KeisakuManifest, ProjectEntry, ThemeEntry
from keisaku.models import SPEC_VERSION, StateBlock, WorkRecord
from keisaku.status_projection import (
    STATUS_FIELDS,
    PendingRecord,
    cold_members,
    compose_status,
    needs_me_order,
    pending_registration,
    status_envelope,
    status_row,
)

TODAY = datetime.date(2026, 11, 8)


def _k6(root: Path, next_text: str, holdup: str = "none blocking.", stage: str = "dev") -> None:
    (root / "ho-process" / f"kamae-6-{root.name}-state-memory.md").write_text(
        "**STATE-SUMMARY**\n"
        "- **COMPLETED** — fixture work.\n"
        f"- **NEXT** — {next_text}\n"
        f"- **ACTION ITEMS / BLOCKS** — {holdup}\n"
        f"- **PROJECT LIFECYCLE** — {stage}\n",
        encoding="utf-8",
    )


def _persisted(root: Path, **extra: Any) -> None:
    write_state(
        root,
        {
            "id": root.name,
            "name": root.name.title(),
            "last_updated": "2026-07-10",
            "state": {"stage": "kamae", "next": "the persisted next.", "as_of": "2026-07-01"},
            "_keisaku": {
                "generated_at": "x",
                "generator_version": "1",
                "contract_issues": ["missing-label: COMPLETED", "description-empty"],
            },
            **extra,
        },
    )


def _rows(manifest: KeisakuManifest) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = status_envelope(compose_status(manifest), TODAY)["works"]
    return rows


def _one(root: Path) -> dict[str, Any]:
    (row,) = _rows(KeisakuManifest(projects=[ProjectEntry(path=root)]))
    return row


def test_membership_is_every_manifest_entry_visibility_ignored(tmp_path: Path) -> None:
    alpha = make_project(tmp_path, "alpha")
    _persisted(alpha, visibility="public")
    beta = make_project(tmp_path, "beta")
    _persisted(beta, visibility="private")  # private is a feed verdict; still a row
    agg = compose_status(
        KeisakuManifest(projects=[ProjectEntry(path=alpha), ProjectEntry(path=beta)])
    )
    envelope = status_envelope(agg, TODAY)
    assert [row["id"] for row in envelope["works"]] == ["alpha", "beta"]
    assert [row["visibility"] for row in envelope["works"]] == ["public", "private"]
    assert list(envelope) == ["keisaku", "generated_at", "works", "drift", "chains"]
    assert envelope["keisaku"] == SPEC_VERSION
    assert set(envelope["drift"]) == {"missing", "stale", "contract_flags", "levels", "graph"}


def test_every_row_carries_the_field_set_with_keys_always_present(tmp_path: Path) -> None:
    alpha = make_project(tmp_path, "alpha")
    _persisted(alpha)
    bare = tmp_path / "bare"
    bare.mkdir()  # no state file, no Kamae 6: the pending row
    envelope = status_envelope(
        compose_status(
            KeisakuManifest(projects=[ProjectEntry(path=alpha), ProjectEntry(path=bare)])
        ),
        TODAY,
    )
    for row in envelope["works"]:
        assert tuple(row) == STATUS_FIELDS
    assert json.dumps(envelope)  # serialisable as emitted


def test_the_row_key_order() -> None:
    assert STATUS_FIELDS == (
        "id",
        "name",
        "stage",
        "family",
        "family_name",
        "types",
        "themes",
        "door",
        "featured",
        "companion_of",
        "role",
        "visibility",
        "headline",
        "last",
        "last_headline",
        "last_date",
        "next",
        "holdup",
        "blocked",
        "as_of",
        "age_days",
        "stale",
        "last_updated",
        "contract_issues",
    )


def test_the_last_layer_is_computed_from_the_live_completed(tmp_path: Path) -> None:
    alpha = make_project(tmp_path, "alpha")
    _persisted(alpha)
    row = _one(alpha)
    assert row["last"] == "fixture work."  # live COMPLETED, verbatim
    assert row["last_headline"] == "fixture work." and row["last_date"] is None
    (alpha / "ho-process" / "kamae-6-alpha-state-memory.md").write_text(
        "**STATE-SUMMARY**\n"
        "- **COMPLETED** — **ho-3 closed (2026-11-15, builds `a..b`): the thing.** More.\n"
        "- **NEXT** — n.\n"
        "- **ACTION ITEMS / BLOCKS** — none.\n"
        "- **PROJECT LIFECYCLE** — dev\n",
        encoding="utf-8",
    )
    row = _one(alpha)
    assert row["last"] == "**ho-3 closed (2026-11-15, builds `a..b`): the thing.** More."
    assert row["last_headline"] == "ho-3 closed (2026-11-15, builds a..b): the thing."
    assert row["last_date"] == "2026-11-15"
    on_disk = json.loads((alpha / ".keisaku.json").read_text(encoding="utf-8"))["works"][0]
    assert "last_headline" not in on_disk and "last_date" not in on_disk  # never persisted


def test_hot_overlays_cold_and_last_updated_stays_persisted(tmp_path: Path) -> None:
    alpha = make_project(tmp_path, "alpha")
    _persisted(alpha)  # persisted next: "the persisted next."; the Kamae 6 says otherwise
    row = _one(alpha)
    assert row["next"] == "more fixture work."  # live
    assert row["stage"] == "dev"  # live (the file said kamae)
    assert row["headline"] == "more fixture work."  # the default, from the live next
    assert row["last_updated"] == "2026-07-10"  # cold, persisted
    assert row["as_of"] is not None  # the live clock
    # The Kamae 6 moves again: the row moves, the file does not.
    _k6(alpha, "**ship it** now. Then rest.", holdup="BLOCKED: the gate", stage="beta")
    row2 = _one(alpha)
    assert row2["next"] == "**ship it** now. Then rest."
    assert row2["headline"] == "ship it now."
    assert row2["blocked"] is True and row2["holdup"] == "BLOCKED: the gate"
    assert row2["stage"] == "beta"
    on_disk = json.loads((alpha / ".keisaku.json").read_text(encoding="utf-8"))["works"][0]
    assert on_disk["state"]["next"] == "the persisted next."  # the read never writes


def test_an_authored_headline_survives_the_overlay(tmp_path: Path) -> None:
    alpha = make_project(tmp_path, "alpha")
    _persisted(alpha, headline="my own words")
    row = _one(alpha)
    assert row["headline"] == "my own words"
    assert row["next"] == "more fixture work."


def test_live_closeout_flags_replace_persisted_ones_but_other_contracts_ride(
    tmp_path: Path,
) -> None:
    alpha = make_project(tmp_path, "alpha")
    _persisted(alpha)  # persisted: a stale closeout flag and a description flag
    assert _one(alpha)["contract_issues"] == ["description-empty"]  # the Kamae 6 is whole
    # A Kamae 6 that disappears flags live, at once, without a refresh.
    (alpha / "ho-process" / "kamae-6-alpha-state-memory.md").unlink()
    row = _one(alpha)
    assert row["contract_issues"] == ["no-contract-source", "description-empty"]
    assert row["stage"] is None and row["next"] is None and row["blocked"] is None


def test_the_pending_row_for_an_entry_without_a_state_file(tmp_path: Path) -> None:
    fresh = make_project(tmp_path, "Fresh_Seed")  # a Kamae 6 but no .keisaku.json yet
    agg = compose_status(KeisakuManifest(projects=[ProjectEntry(path=fresh)]))
    (row,) = status_envelope(agg, TODAY)["works"]
    assert row["id"] == "fresh-seed"  # the folder's name, kebab-case
    assert row["name"] == "Fresh_Seed"
    assert row["next"] == "more fixture work."  # the hot layer is live
    assert row["headline"] == "more fixture work."
    assert row["stage"] == "dev" and row["blocked"] is False
    assert row["last_updated"] is None and row["stale"] is None
    assert row["visibility"] == "private"
    assert row["contract_issues"] == []
    assert agg.drift.missing == ["missing-state-file: Fresh_Seed"]


def test_the_pending_row_without_any_source_is_null_and_flagged(tmp_path: Path) -> None:
    bare = tmp_path / "bare"
    bare.mkdir()
    agg = compose_status(KeisakuManifest(projects=[ProjectEntry(path=bare)]))
    (row,) = status_envelope(agg, TODAY)["works"]
    assert row["id"] == "bare" and row["headline"] is None and row["as_of"] is None
    assert row["last"] is None and row["last_headline"] is None and row["last_date"] is None
    assert row["age_days"] is None and row["blocked"] is None
    assert row["contract_issues"] == ["no-contract-source"]
    assert agg.drift.missing == ["missing-state-file: bare"]


def test_a_missing_root_yields_no_row_and_the_flag(tmp_path: Path) -> None:
    agg = compose_status(KeisakuManifest(projects=[ProjectEntry(path=tmp_path / "ghost")]))
    assert status_envelope(agg, TODAY)["works"] == []
    assert agg.drift.missing == [f"missing-root: {tmp_path / 'ghost'}"]


def test_a_read_only_entry_is_a_row_derived_fresh(tmp_path: Path) -> None:
    vendored = make_project(tmp_path, "vendored")
    write_state(vendored, {"id": "vendored", "name": "Planted", "visibility": "public"})
    agg = compose_status(KeisakuManifest(projects=[ProjectEntry(path=vendored, read_only=True)]))
    (row,) = status_envelope(agg, TODAY)["works"]
    assert row["name"] == "Vendored" and row["visibility"] == "private"  # no judgments
    assert row["next"] == "more fixture work."
    assert agg.drift.missing == []


def test_a_record_without_provenance_gets_live_issues_only(tmp_path: Path) -> None:
    alpha = make_project(tmp_path, "alpha")
    write_state(alpha, {"id": "alpha", "name": "Alpha"})
    row = _one(alpha)
    assert row["contract_issues"] == []
    assert row["headline"] == "more fixture work."


def test_visibility_resolves_and_computed_fields_compute() -> None:
    record = WorkRecord(
        id="x",
        name="X",
        last_updated="2026-11-01",
        state=StateBlock(stage="dev", as_of="2026-09-16", holdup="BLOCKED: y", next="n."),
    )
    record.blocked = True  # the compose stamp
    row = status_row(record, TODAY)
    assert row["visibility"] == "private"  # absent means private
    assert row["age_days"] == 53 and row["stale"] is True  # 09-16 < last_updated 11-01
    assert row["family_name"] is None
    assert status_row(WorkRecord(id="x", name="X", visibility="public"), TODAY)["visibility"] == (
        "public"
    )
    companion = WorkRecord(id="x", name="X", visibility="public", companion_of="app")
    assert status_row(companion, TODAY)["visibility"] == "private"


def test_a_stale_row_matches_the_ledger(tmp_path: Path) -> None:
    alpha = make_project(tmp_path, "alpha")
    _persisted(alpha, last_updated="2999-01-01")  # a commit far ahead of any as_of
    agg = compose_status(KeisakuManifest(projects=[ProjectEntry(path=alpha)]))
    (row,) = status_envelope(agg, TODAY)["works"]
    assert row["stale"] is True
    assert any(line.startswith("stale: alpha") for line in agg.drift.stale)


def test_today_defaults_to_the_real_date(tmp_path: Path) -> None:
    alpha = make_project(tmp_path, "alpha")
    _persisted(alpha)
    manifest = KeisakuManifest(projects=[ProjectEntry(path=alpha)])
    (row,) = status_envelope(compose_status(manifest))["works"]
    assert row["age_days"] == 0  # as_of clocks today (the commit and the mtime are now)


def test_blocked_wording_is_recognised_and_live_replaced(tmp_path: Path) -> None:
    alpha = make_project(tmp_path, "alpha")
    _persisted(alpha)
    _k6(alpha, "n.", holdup="BLOCKED on the review")
    row = _one(alpha)
    assert row["blocked"] is True and row["holdup"] == "BLOCKED on the review"
    assert row["contract_issues"] == ["blocked-wording: BLOCKED on the revie", "description-empty"]
    _k6(alpha, "n.", holdup="BLOCKED: the review")  # normalised at the source
    row = _one(alpha)
    assert row["blocked"] is True and row["contract_issues"] == ["description-empty"]


def test_is_closeout_issue_knows_the_closeout_vocabulary() -> None:
    assert is_closeout_issue("token-missing")
    assert is_closeout_issue("blocked-wording: BLOCKED on the revie")
    assert is_closeout_issue("missing-label: NEXT")
    assert is_closeout_issue("contract-file-missing: x.md")
    assert not is_closeout_issue("description-empty")


def test_rows_carry_the_family_name_door_and_companion_pair(tmp_path: Path) -> None:
    app = make_project(tmp_path, "app")
    _persisted(app, door="making")
    site = make_project(tmp_path, "site")
    _persisted(site)
    web = tmp_path / "web"
    web.mkdir()  # no state file: the pending row is stamped too
    manifest = KeisakuManifest(
        projects=[
            ProjectEntry(path=app),
            ProjectEntry(path=site, companion_of="app", role="sales"),
            ProjectEntry(path=web, companion_of="family:lamps", role="informational"),
        ],
        families=[FamilyEntry(id="lamps", name="The Lamps", members=["app"])],
    )
    rows = {row["id"]: row for row in _rows(manifest)}
    assert (rows["app"]["family"], rows["app"]["family_name"], rows["app"]["door"]) == (
        "lamps",
        "The Lamps",
        "making",
    )
    assert (rows["site"]["companion_of"], rows["site"]["role"], rows["site"]["door"]) == (
        "app",
        "sales",
        "making",  # a companion of a project takes its parent's door
    )
    assert (rows["web"]["companion_of"], rows["web"]["role"]) == ("family:lamps", "informational")
    assert rows["site"]["visibility"] == rows["web"]["visibility"] == "private"


def test_rows_carry_the_tag_levels_and_a_companion_takes_its_parents(tmp_path: Path) -> None:
    app = make_project(tmp_path, "app")
    _persisted(app, types=["tool"], themes=["light", "stray"], featured=True)
    site = make_project(tmp_path, "site")
    _persisted(site, types=["tool"])
    web = tmp_path / "web"
    web.mkdir()
    manifest = KeisakuManifest(
        projects=[
            ProjectEntry(path=app),
            ProjectEntry(path=site, companion_of="app", role="sales"),
            ProjectEntry(path=web),
        ],
        types={"tool": "Tool"},
        themes={"light": ThemeEntry(label="Light")},
    )
    rows = {row["id"]: row for row in _rows(manifest)}
    assert (rows["app"]["types"], rows["app"]["themes"], rows["app"]["featured"]) == (
        ["tool"],
        ["light"],  # an undeclared id is dropped
        True,
    )
    assert (rows["site"]["types"], rows["site"]["themes"]) == (["tool"], ["light"])
    assert (rows["web"]["types"], rows["web"]["themes"], rows["web"]["featured"]) == ([], [], None)


# ── the cold readers ─────────────────────────────────────────────────────────


def test_cold_members_reads_identity_and_judgments_without_the_hot_layer(tmp_path: Path) -> None:
    app = make_project(tmp_path, "app")
    write_state(app, {"id": "app", "name": "App", "door": "making", "importance": 4})
    site = make_project(tmp_path, "site")
    write_state(site, {"id": "site", "name": "Site", "door": "stray"})
    bare = tmp_path / "bare"
    bare.mkdir()
    manifest = KeisakuManifest(
        projects=[
            ProjectEntry(path=app),
            ProjectEntry(path=site, companion_of="app", role="demo"),
            ProjectEntry(path=bare, id="the-bare"),
            ProjectEntry(path=tmp_path / "ghost"),
        ]
    )
    members = cold_members(manifest)
    assert [record.id for record in members] == ["app", "site", "the-bare"]
    assert all(record.state is None and record.headline is None for record in members)
    assert members[0].importance == 4
    assert members[1].door == "making"  # the parent's, as compose resolves it
    assert isinstance(members[2], PendingRecord)


def test_pending_registration_finds_a_registered_project_without_a_record(tmp_path: Path) -> None:
    app = make_project(tmp_path, "app")
    write_state(app, {"id": "app", "name": "App"})
    fresh = make_project(tmp_path, "fresh")
    manifest = KeisakuManifest(
        projects=[
            ProjectEntry(path=app),
            ProjectEntry(path=fresh),
            ProjectEntry(path=tmp_path / "gone", id="gone"),
            ProjectEntry(path=tmp_path / "vanished"),
        ]
    )
    pending = pending_registration(manifest, "fresh")
    assert pending is not None and pending.name == "fresh"
    gone = pending_registration(manifest, "gone")  # a declared id still resolves
    assert gone is not None and gone.id == "gone"
    assert pending_registration(manifest, "app") is None  # it has a record
    assert pending_registration(manifest, "vanished") is None  # no declared id, no folder
    assert pending_registration(manifest, "nowhere") is None


def test_needs_me_order_puts_blocked_then_stale_then_newest_first() -> None:
    def row(
        name: str, as_of: str | None, *, blocked: bool = False, stale: bool = False
    ) -> dict[str, Any]:
        return {"id": name, "as_of": as_of, "blocked": blocked, "stale": stale}

    rows = [
        row("undated", None),
        row("old", "2026-01-01"),
        row("new", "2026-06-01"),
        row("stale", "2026-02-01", stale=True),
        row("blocked", "2026-01-15", blocked=True),
        row("tie", "2026-06-01"),
    ]
    order = [r["id"] for r in needs_me_order(rows)]
    assert order == ["blocked", "stale", "new", "tie", "old", "undated"]
