"""The public projection, tested in the paranoid form.

The feed strips every private-face field and every operational edge, carries
only public projects, and points at nothing outside itself. Raw hot text
must appear nowhere in the serialised projection, not as a field and not as
a substring of anything.
"""

import json
from typing import Any

import pytest

from keisaku.aggregate import Aggregate, DriftReport, assemble, infer_edges
from keisaku.manifest import DoorEntry, FamilyEntry, KeisakuManifest, ThemeEntry
from keisaku.models import (
    Face,
    KeisakuProvenance,
    Link,
    StateBlock,
    WorkRecord,
    face_map,
    is_public,
)
from keisaku.projection import (
    is_public_address,
    public_envelope,
    public_fields,
    public_projection,
)

_HOT = StateBlock(
    stage="dev",
    last="the merge engine landed after a long night",
    next="open the review of the lamp driver",
    holdup="BLOCKED: key rotation on the build box",
    as_of="2026-07-10",
)


def _full_record() -> WorkRecord:
    """A public record with every field populated, private ones with
    recognisable text."""
    return WorkRecord.model_validate(
        {
            "id": "x",
            "name": "X",
            "hero": "a tagline",
            "importance": 7,
            "featured": True,
            "door": "making",
            "types": ["instrument"],
            "themes": ["light"],
            "sort_order_within_door": 10,
            "tags": ["python"],
            "repo": "https://github.com/example/x",
            "license": "MIT",
            "links": [{"label": "Site", "url": "https://x.example", "role": "live"}],
            "tech_stack": "Python, pydantic",
            "created": "2026-01-01",
            "last_updated": "2026-07-10",
            "short_description": "what it is",
            "substantive_description": ["a paragraph"],
            "images": {"preview": {"url": "img.png", "alt": "alt"}},
            "relationships": [
                {"target": "peer", "type": "descends_from"},
                {
                    "target": "peer",
                    "type": "consumes_spec_of",
                    "edge_class": "operational",
                    "note": "reads the private format contract",
                },
            ],
            "visibility": "public",
            "prominent": False,
            "availability": "shipped",
            "usage": "others",
            "in_production": True,
            "extra": {"color": "#aa5533", "nested": {"keep": [1, 2]}},
            "headline": "a private headline line",
            "blocked": True,
            "state": _HOT,
            "status_bucket": "in-development",
            "_keisaku": KeisakuProvenance(
                generated_at="2026-07-10T00:00:00",
                generator_version="1",
                sources={"contract": "ho-process/kamae-6-x-state-memory.md"},
            ),
        }
    )


def _peer(**extra: Any) -> WorkRecord:
    return WorkRecord.model_validate(
        {"id": "peer", "name": "Peer", "visibility": "public", **extra}
    )


FEED = frozenset({"x", "peer"})


# ── one record ───────────────────────────────────────────────────────────────


def test_every_private_face_field_is_absent() -> None:
    projected = public_projection(_full_record(), FEED)
    assert "state" not in projected and "_keisaku" not in projected
    for field_name, face in face_map().items():
        if face is Face.PRIVATE:
            assert field_name not in projected


def test_every_populated_public_field_crosses() -> None:
    projected = public_projection(_full_record(), FEED)
    assert set(projected) == public_fields() - {"family", "family_role"}  # unstamped here
    assert projected["importance"] == 7
    assert projected["status_bucket"] == "in-development"  # stage crosses only as this
    assert projected["availability"] == "shipped" and projected["in_production"] is True
    assert projected["images"]["preview"]["url"] == "img.png"


def test_extra_reaches_the_feed_as_written() -> None:
    projected = public_projection(_full_record(), FEED)
    assert projected["extra"] == {"color": "#aa5533", "nested": {"keep": [1, 2]}}


def test_operational_edges_are_stripped_and_narrative_edges_cross_clean() -> None:
    (edge,) = public_projection(_full_record(), FEED)["relationships"]
    assert edge == {"target": "peer", "type": "descends_from"}  # no edge_class


def test_raw_hot_text_appears_nowhere() -> None:
    serialized = json.dumps(public_projection(_full_record(), FEED), ensure_ascii=False)
    for forbidden in (
        "BLOCKED",
        "merge engine landed",
        "lamp driver",
        "private headline",
        "headline",
        "blocked",
        "usage",
        "visibility",
        "private format contract",  # the operational edge's note is private with its edge
        "kamae-6",
    ):
        assert forbidden not in serialized, forbidden


def test_edges_and_articulations_outside_the_feed_are_stripped() -> None:
    record = WorkRecord.model_validate(
        {
            "id": "x",
            "name": "X",
            "relationships": [
                {"target": "peer", "type": "documents", "articulated_in": "hidden"},
                {"target": "peer", "type": "paired_with", "articulated_in": "peer"},
                {"target": "hidden", "type": "descends_from"},
                {"target": "ghost", "type": "descends_from"},
            ],
        }
    )
    assert public_projection(record, FEED)["relationships"] == [
        {"target": "peer", "type": "documents", "strength": 1},
        {"target": "peer", "type": "paired_with", "articulated_in": "peer"},
    ]


def test_no_surviving_edge_means_no_relationships_key() -> None:
    record = WorkRecord.model_validate(
        {
            "id": "x",
            "name": "X",
            "relationships": [
                {"target": "peer", "type": "consumes_spec_of", "edge_class": "operational"},
                {"target": "hidden", "type": "descends_from"},
            ],
        }
    )
    assert "relationships" not in public_projection(record, FEED)


def test_absent_fields_stay_absent() -> None:
    projected = public_projection(WorkRecord(id="x", name="X"), FEED)
    assert projected == {"id": "x", "name": "X"}  # absent until judged, not null or empty


@pytest.mark.parametrize(
    ("remote", "crosses"),
    [
        ("https://github.com/example/x", True),
        ("https://git.example.org/team/x", True),
        ("git@git.internal.lan:team/x.git", False),
        ("ssh://git@git.internal.lan/team/x", False),
        ("/home/someone/repos/x.git", False),
        ("file:///home/someone/repos/x.git", False),
        ("https://token@git.example.org/x", False),
        ("https://:secret@git.example.org/x", False),
        ("https:///no-host", False),
        ("https://git.example.org/x?private_token=k", False),
        ("https://[unclosed/x", False),
    ],
)
def test_the_remote_crosses_only_as_a_public_address(remote: str, crosses: bool) -> None:
    assert is_public_address(remote) is crosses
    projected = public_projection(WorkRecord(id="x", name="X", repo=remote), FEED)
    assert ("repo" in projected) is crosses
    if not crosses:
        assert remote not in json.dumps(projected)


# ── the envelope ─────────────────────────────────────────────────────────────


def _envelope_fixture() -> Aggregate:
    record = _full_record()
    record.family, record.family_role = "pair", "lead"
    peer = _peer(
        relationships=[{"target": "x", "type": "paired_with"}],
        state=StateBlock(stage="dev", holdup="BLOCKED: something private"),
    )
    peer.family, peer.family_role = "pair", "member"
    hidden = WorkRecord(id="hidden", name="Hidden", door="seeing", family="solo")
    records = [record, peer, hidden]
    return Aggregate(
        records=records,
        edges=infer_edges(records),
        labels={"door": "Section", "family": "Range"},
        types={"instrument": "Instrument", "unused": "Unused"},
        themes={"light": ThemeEntry(label="Light", description="What it is about.")},
        doors=[
            DoorEntry(id="making", number=1, name="Making", intro="Things made."),
            DoorEntry(id="seeing", number=2, name="Seeing"),
        ],
        families=[
            FamilyEntry(
                id="pair", name="Pair", closeness="bonded", lead="x", members=["x", "peer"]
            ),
            FamilyEntry(id="solo", name="Solo", members=["hidden"]),
        ],
        family_links={"pair": [Link(label="About", url="https://about.example", role="sales")]},
        generated_at="2026-07-12T00:00:00",
    )


def test_the_envelope_keys() -> None:
    envelope = public_envelope(_envelope_fixture())
    assert list(envelope) == [
        "keisaku",
        "generated_at",
        "labels",
        "types",
        "themes",
        "doors",
        "families",
        "works",
    ]
    assert envelope["keisaku"] == 1 and envelope["generated_at"] == "2026-07-12T00:00:00"
    assert envelope["labels"] == {"door": "Section", "family": "Range"}
    assert envelope["types"] == {"instrument": "Instrument", "unused": "Unused"}
    assert envelope["themes"] == {"light": {"label": "Light", "description": "What it is about."}}


def test_only_doors_and_families_the_feed_uses_cross() -> None:
    envelope = public_envelope(_envelope_fixture())
    assert envelope["doors"] == [
        {"id": "making", "number": 1, "name": "Making", "intro": "Things made."}
    ]
    assert envelope["families"] == [
        {
            "id": "pair",
            "name": "Pair",
            "closeness": "bonded",
            "lead": "x",
            "links": [{"label": "About", "url": "https://about.example", "role": "sales"}],
        }
    ]


def test_a_family_lead_outside_the_feed_is_left_out() -> None:
    agg = _envelope_fixture()
    agg.families[0] = FamilyEntry(id="pair", name="Pair", lead="hidden", members=["hidden", "x"])
    (family,) = public_envelope(agg)["families"]
    assert "lead" not in family and "closeness" not in family
    assert family["links"][0]["url"] == "https://about.example"


def test_relationships_cross_declared_once() -> None:
    # A reader mirrors the symmetric types itself; shipping the inferred
    # mirror would double every pair.
    works = {work["id"]: work for work in public_envelope(_envelope_fixture())["works"]}
    assert works["peer"]["relationships"] == [{"target": "x", "type": "paired_with"}]
    assert works["x"]["relationships"] == [{"target": "peer", "type": "descends_from"}]


def test_the_envelope_paranoid_sweep() -> None:
    serialized = json.dumps(public_envelope(_envelope_fixture()), ensure_ascii=False)
    for forbidden in (
        "BLOCKED",
        "something private",
        "merge engine landed",
        "lamp driver",
        "edge_class",
        '"state"',
        "_keisaku",
        '"drift"',
        '"edges"',
        "declared_on",
        "inferred",
        "hidden",
        "Hidden",
        "Seeing",
        "Solo",
    ):
        assert forbidden not in serialized, forbidden


# ── membership ───────────────────────────────────────────────────────────────


def _work(work_id: str, **extra: Any) -> WorkRecord:
    return WorkRecord.model_validate({"id": work_id, "name": work_id.title(), **extra})


def test_only_public_records_emit() -> None:
    agg = Aggregate(
        records=[
            _work("a", visibility="public"),
            _work("b", visibility="private"),
            _work("c"),  # unjudged: private
            _work("d", visibility="public"),
        ]
    )
    assert [w["id"] for w in public_envelope(agg)["works"]] == ["a", "d"]


def test_an_empty_aggregate_emits_an_empty_feed() -> None:
    envelope = public_envelope(Aggregate())
    assert envelope["works"] == [] and envelope["doors"] == [] and envelope["families"] == []


def test_a_companion_never_emits_but_its_link_does() -> None:
    parent = _work("app", visibility="public")
    site = _work(
        "site", visibility="public", links=[{"label": "Shop", "url": "https://shop.example"}]
    )
    site.companion_of, site.companion_role = "app", "sales"
    agg = assemble(KeisakuManifest(), [(parent, "p"), (site, "s")], DriftReport())
    assert not is_public(site)
    (work,) = public_envelope(agg)["works"]
    assert work["id"] == "app"
    assert work["links"] == [{"label": "Site", "url": "https://shop.example", "role": "sales"}]
    assert not {"companion_of", "companion_role"} & set(work)


def test_a_duplicated_id_never_emits() -> None:
    agg = Aggregate(records=[_work("same", visibility="public"), _work("same")])
    assert public_envelope(agg)["works"] == []
    agg = Aggregate(
        records=[_work("same", visibility="public"), _work("same", visibility="public")]
    )
    assert public_envelope(agg)["works"] == []


# ── the boundary, driven by the classification ──────────────────────────────

PRIVATE_FIELDS = sorted(name for name, face in face_map().items() if face is Face.PRIVATE)


def test_the_classification_has_private_fields_to_drive_the_sweep() -> None:
    # A sanity floor, so the parametrised sweep below can never be empty.
    assert {"state", "headline", "blocked", "usage", "visibility", "provenance"} <= set(
        PRIVATE_FIELDS
    )


def _subject() -> WorkRecord:
    subject = _full_record()
    subject.family, subject.family_role = "pair", "lead"
    return subject


@pytest.mark.parametrize("field_name", PRIVATE_FIELDS)
def test_a_sentinel_in_any_private_field_never_reaches_the_feed(field_name: str) -> None:
    # The sentinel is planted unvalidated, so the field's type does not
    # matter: a private field added later is covered by this test unedited,
    # and a value the model would refuse cannot slip past the strip either.
    sentinel = f"sentinel-{field_name}-q7x3"
    subject = _subject()
    setattr(subject, field_name, sentinel)
    agg = Aggregate(records=[subject, _peer()], families=[FamilyEntry(id="pair", name="Pair")])
    serialized = json.dumps(public_envelope(agg), ensure_ascii=False)
    assert sentinel not in serialized
    ids = [work["id"] for work in public_envelope(agg)["works"]]
    # The subject stays in the feed unless the field is one the gate reads.
    assert ("x" in ids) is is_public(subject)


def test_the_sweep_can_see_a_planted_string() -> None:
    # The control: the same plant in a public field is found, so the
    # absence above means the strip worked, not that the search is blind.
    subject = _subject()
    subject.hero = "sentinel-hero-q7x3"
    serialized = json.dumps(public_envelope(Aggregate(records=[subject])), ensure_ascii=False)
    assert "sentinel-hero-q7x3" in serialized
