"""The three-class merge engine.

Derived recomputes over hand edits; editorial carries forward verbatim;
override detects judgment by comparing the existing value to the previously
recorded derived default, with the drift kept visible in
`_keisaku.derived_defaults`.
"""

from typing import Any

import pytest

from keisaku.merge import merge, merge_record
from keisaku.models import KeisakuProvenance, Link, WorkRecord


def _derived(**overrides: Any) -> WorkRecord:
    """A freshly derived record, defaults recorded as the refresh would."""
    fields: dict[str, Any] = {
        "id": "x",
        "name": "Fresh Name",
        "created": "2026-01-01",
        "repo": "https://github.com/example/x",
        "provenance": KeisakuProvenance(
            generated_at="2026-07-10T00:00:00",
            generator_version="1",
            derived_defaults={"id": "x", "name": "Fresh Name", "created": "2026-01-01"},
        ),
    }
    fields.update(overrides)
    return WorkRecord.model_validate(fields)


def _prior(record: dict[str, Any]) -> dict[str, Any]:
    return {"keisaku": 1, "works": [record]}


def test_no_prior_file_passes_derived_through() -> None:
    result = merge(None, [_derived()])[0]
    assert result.importance is None
    assert result.name == "Fresh Name"


def test_empty_works_list_passes_through() -> None:
    result = merge({"keisaku": 1, "works": []}, [_derived()])[0]
    assert result.name == "Fresh Name"


def test_derived_field_overwrites_a_hand_edit() -> None:
    prior = _prior({"id": "x", "name": "Fresh Name", "repo": "hand-edited-nonsense"})
    result = merge(prior, [_derived()])[0]
    assert result.repo == "https://github.com/example/x"  # overwritten by design


def test_editorial_fields_carry_forward_verbatim() -> None:
    prior = _prior(
        {
            "id": "x",
            "name": "Fresh Name",
            "importance": 7,
            "themes": ["craft"],
            "visibility": "public",
            "extra": {"accent": "#c33"},
            "relationships": [
                {"target": "method", "type": "consumes_spec_of", "edge_class": "operational"}
            ],
        }
    )
    result = merge(prior, [_derived()])[0]
    assert result.importance == 7
    assert result.themes == ["craft"]
    assert result.visibility == "public"
    assert result.extra == {"accent": "#c33"}
    assert result.relationships[0].target == "method"


def test_absent_editorial_stays_absent() -> None:
    result = merge(_prior({"id": "x", "name": "Fresh Name"}), [_derived()])[0]
    assert result.importance is None
    assert result.themes == []
    assert result.visibility is None
    assert result.extra == {}


def test_an_empty_container_in_the_file_is_never_a_judgment() -> None:
    prior = _prior({"id": "x", "name": "Fresh Name", "tags": [], "extra": {}})
    result = merge(prior, [_derived(tags=["python"])])[0]
    assert result.tags == ["python"]
    assert result.extra == {}


def test_override_without_judgment_follows_fresh_derivation() -> None:
    # The prior value equals its recorded default: yesterday's derivation,
    # not a judgment. A changed source (README H1) moves the record.
    prior = _prior(
        {
            "id": "x",
            "name": "Old Name",
            "_keisaku": {"derived_defaults": {"name": "Old Name"}},
        }
    )
    result = merge(prior, [_derived()])[0]
    assert result.name == "Fresh Name"


def test_override_with_judgment_carries_and_drift_stays_visible() -> None:
    # The prior value differs from its recorded default: a judgment. It beats
    # the fresh derivation, and the fresh default sits beside it in provenance.
    prior = _prior(
        {
            "id": "x",
            "name": "灯 Lantern (curated)",
            "_keisaku": {"derived_defaults": {"name": "Old Name"}},
        }
    )
    result = merge(prior, [_derived()])[0]
    assert result.name == "灯 Lantern (curated)"
    assert result.provenance is not None
    assert result.provenance.derived_defaults["name"] == "Fresh Name"  # drift visible


def test_no_recorded_defaults_preserves_a_differing_value() -> None:
    # No baseline (a hand-written record): err toward never destroying judgment.
    prior = _prior({"id": "x", "name": "Judged Name"})
    result = merge(prior, [_derived()])[0]
    assert result.name == "Judged Name"


def test_no_recorded_defaults_recomputes_an_equal_value() -> None:
    prior = _prior({"id": "x", "name": "Fresh Name", "created": "2026-01-01"})
    result = merge(prior, [_derived()])[0]
    assert result.name == "Fresh Name"
    assert result.created == "2026-01-01"


def test_a_derived_link_list_is_not_a_judgment() -> None:
    entry = {"label": "Site", "url": "https://site.example"}
    prior = {
        "id": "x",
        "name": "X",
        "links": [entry],
        "_keisaku": {"derived_defaults": {"links": [entry]}},
    }
    fresh = WorkRecord(id="x", name="X", links=[Link(label="New", url="https://n.example")])
    assert merge_record(prior, fresh).links == fresh.links


def test_a_judged_link_role_carries() -> None:
    entry = {"label": "Site", "url": "https://site.example"}
    prior = {
        "id": "x",
        "name": "X",
        "links": [{**entry, "role": "sales"}],
        "_keisaku": {"derived_defaults": {"links": [entry]}},
    }
    fresh = WorkRecord(id="x", name="X", links=[Link(**entry)])
    assert merge_record(prior, fresh).links[0].role == "sales"


# ── id-keyed matching ────────────────────────────────────────────────────────


def test_id_keyed_match_survives_an_id_override() -> None:
    # The prior record's id was judged ("lantern"), but its recorded default
    # still names what the ingest derives: the match keys on the default, so
    # the override does not orphan its record.
    prior = _prior(
        {
            "id": "lantern",
            "name": "Fresh Name",
            "importance": 9,
            "_keisaku": {"derived_defaults": {"id": "x", "name": "Fresh Name"}},
        }
    )
    result = merge(prior, [_derived()])
    assert len(result) == 1
    assert result[0].id == "lantern"  # the judgment carries
    assert result[0].importance == 9


def test_unmatched_prior_record_carries_forward_verbatim() -> None:
    # A hand-planted second work: no provenance yet, so its record id is the
    # match key by fallback.
    second = {"id": "y", "name": "Second Work", "importance": 4}
    envelope = {"keisaku": 1, "works": [{"id": "x", "name": "Fresh Name"}, second]}
    result = merge(envelope, [_derived()])
    assert len(result) == 2
    assert result[0].id == "x"  # derived order first
    assert result[1].id == "y"  # the survivor, untouched
    assert result[1].importance == 4


def test_new_derived_record_appends() -> None:
    result = merge({"keisaku": 1, "works": []}, [_derived()])
    assert len(result) == 1
    assert result[0].id == "x"


def test_single_record_fallback_merges_a_judged_id_without_defaults() -> None:
    # A judged id with no recorded defaults: the positional fallback keeps one
    # work one record instead of splitting it into two.
    prior = _prior({"id": "lantern", "name": "Lantern", "importance": 8})
    result = merge(prior, [_derived()])
    assert len(result) == 1
    assert result[0].id == "lantern"  # the judged id carries as an override
    assert result[0].name == "Lantern"  # no baseline: conservative
    assert result[0].importance == 8


def test_multi_prior_without_match_never_falls_back() -> None:
    # The fallback is single-to-single only: with two prior records and no id
    # match, both carry forward and the derived record leads. Ambiguity never
    # guesses.
    envelope = {"keisaku": 1, "works": [{"id": "a", "name": "A"}, {"id": "b", "name": "B"}]}
    result = merge(envelope, [_derived()])
    assert [r.id for r in result] == ["x", "a", "b"]


@pytest.mark.parametrize(
    "work",
    [
        "not a record",
        {"id": "x", "name": "X", "_keisaku": []},  # an empty list is not an absence
        {"id": "x", "name": "X", "_keisaku": {"derived_defaults": []}},
        {"id": "x", "name": "X", "_keisaku": "oops"},
    ],
    ids=["not-a-record", "provenance-an-empty-list", "defaults-an-empty-list", "provenance-text"],
)
def test_a_prior_the_merge_cannot_read_stops_it(work: Any) -> None:
    with pytest.raises(ValueError):
        merge({"works": [work]}, [_derived()])


def test_a_prior_with_null_provenance_has_no_recorded_defaults() -> None:
    (merged,) = merge({"works": [{"id": "x", "name": "Hand", "_keisaku": None}]}, [_derived()])
    assert merged.name == "Hand"  # no baseline: the differing value is a judgment
