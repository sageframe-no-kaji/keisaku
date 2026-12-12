"""The weld between the system design's field table and the schema.

The dict below is the record's field table transcribed row by row. The test
asserts the model's introspected classification equals it exactly, in both
directions: no field may exist unclassified, and no row may lack a field.
Adding, removing, or reclassifying a field fails here until the table changes
with it.
"""

import pytest
from pydantic import BaseModel, ValidationError

from keisaku.models import (
    NOT_PERSISTED,
    ROLES,
    Face,
    Link,
    Ownership,
    WorkRecord,
    classification,
    dump_record,
    face_map,
    field_key,
    is_public,
    ownership_map,
)

# The record's field table. `relationships` is one field: public at field
# level, with operational edges private per edge (enforced by the feed).
# `_keisaku` is the serialized name of the `provenance` field.
FIELD_TABLE: dict[str, tuple[Ownership, Face]] = {
    "id": (Ownership.OVERRIDE, Face.PUBLIC),
    "name": (Ownership.OVERRIDE, Face.PUBLIC),
    "repo": (Ownership.DERIVED, Face.PUBLIC),
    "license": (Ownership.DERIVED, Face.PUBLIC),
    "tech_stack": (Ownership.DERIVED, Face.PUBLIC),
    "last_updated": (Ownership.DERIVED, Face.PUBLIC),
    "created": (Ownership.OVERRIDE, Face.PUBLIC),
    "tags": (Ownership.OVERRIDE, Face.PUBLIC),
    "links": (Ownership.OVERRIDE, Face.PUBLIC),
    "short_description": (Ownership.OVERRIDE, Face.PUBLIC),
    "substantive_description": (Ownership.OVERRIDE, Face.PUBLIC),
    "hero": (Ownership.EDITORIAL, Face.PUBLIC),
    "images": (Ownership.EDITORIAL, Face.PUBLIC),
    "importance": (Ownership.EDITORIAL, Face.PUBLIC),
    "visibility": (Ownership.EDITORIAL, Face.PRIVATE),
    "prominent": (Ownership.EDITORIAL, Face.PUBLIC),
    "availability": (Ownership.EDITORIAL, Face.PUBLIC),
    "usage": (Ownership.EDITORIAL, Face.PRIVATE),
    "in_production": (Ownership.OVERRIDE, Face.PUBLIC),
    "types": (Ownership.EDITORIAL, Face.PUBLIC),
    "themes": (Ownership.EDITORIAL, Face.PUBLIC),
    "door": (Ownership.EDITORIAL, Face.PUBLIC),
    "featured": (Ownership.EDITORIAL, Face.PUBLIC),
    "sort_order_within_door": (Ownership.EDITORIAL, Face.PUBLIC),
    "family": (Ownership.DERIVED, Face.PUBLIC),
    "family_role": (Ownership.DERIVED, Face.PUBLIC),
    "companion_of": (Ownership.DERIVED, Face.PRIVATE),
    "companion_role": (Ownership.DERIVED, Face.PRIVATE),
    "relationships": (Ownership.EDITORIAL, Face.PUBLIC),
    "extra": (Ownership.EDITORIAL, Face.PUBLIC),
    "headline": (Ownership.OVERRIDE, Face.PRIVATE),
    "state": (Ownership.DERIVED, Face.PRIVATE),
    "blocked": (Ownership.DERIVED, Face.PRIVATE),
    "status_bucket": (Ownership.DERIVED, Face.PUBLIC),
    "provenance": (Ownership.DERIVED, Face.PRIVATE),
}

# Where a field lives, not who may write it. `headline` is persisted only when
# authored, which test_statefile covers.
NEVER_PERSISTED = {
    "status_bucket",
    "state",
    "blocked",
    "family",
    "family_role",
    "companion_of",
    "companion_role",
}


def test_schema_matches_the_field_table_field_for_field() -> None:
    introspected = classification()
    assert set(introspected) == set(FIELD_TABLE)  # both directions
    for field_name, (ownership, face) in FIELD_TABLE.items():
        spec = introspected[field_name]
        assert spec.ownership is ownership, field_name
        assert spec.face is face, field_name


def test_derived_maps_are_views_of_the_table() -> None:
    assert ownership_map() == {f: o for f, (o, _) in FIELD_TABLE.items()}
    assert face_map() == {f: face for f, (_, face) in FIELD_TABLE.items()}


def test_never_persisted_fields_are_the_declared_set() -> None:
    assert set(NOT_PERSISTED) == NEVER_PERSISTED
    assert set(FIELD_TABLE) >= NEVER_PERSISTED


def test_provenance_serializes_as_keisaku_underscore() -> None:
    assert field_key("provenance") == "_keisaku"
    assert field_key("id") == "id"


def test_an_unclassified_field_cannot_exist() -> None:
    class Unclassified(BaseModel):
        loose: str

    with pytest.raises(TypeError, match="Classified"):
        classification(Unclassified)


# ── links ────────────────────────────────────────────────────────────────────


def test_link_role_vocabulary_round_trips_and_is_optional() -> None:
    assert ROLES == ("live", "demo", "sales", "informational")
    for role in ROLES:
        typed = Link(label="Site", url="https://x.example", role=role)
        assert typed.model_dump(mode="json", exclude_none=True)["role"] == role
    assert Link(label="Source", url="https://g.example").role is None
    with pytest.raises(ValidationError):
        Link.model_validate({"label": "x", "role": "marketing"})


# ── visibility ───────────────────────────────────────────────────────────────


def test_absent_visibility_is_private() -> None:
    assert is_public(WorkRecord(id="x", name="X")) is False


def test_visibility_vocabulary() -> None:
    assert is_public(WorkRecord(id="x", name="X", visibility="public")) is True
    assert is_public(WorkRecord(id="x", name="X", visibility="private")) is False
    with pytest.raises(ValidationError):
        WorkRecord.model_validate({"id": "x", "name": "X", "visibility": "listed"})


def test_a_companion_is_never_public() -> None:
    companion = WorkRecord(id="site", name="Site", visibility="public", companion_of="tool")
    assert is_public(companion) is False


# ── availability, usage, and the absent-until-judged rule ────────────────────


def _work(work_id: str, **extra: object) -> WorkRecord:
    return WorkRecord.model_validate({"id": work_id, "name": work_id.title(), **extra})


def test_availability_vocabulary_round_trips_and_rejects_unknown() -> None:
    assert _work("a", availability="demo").availability == "demo"
    with pytest.raises(ValidationError):
        _work("b", availability="freeware")


def test_usage_vocabulary_round_trips_and_rejects_unknown() -> None:
    assert _work("a", usage="others").usage == "others"
    with pytest.raises(ValidationError):
        _work("b", usage="everyone")


def test_importance_is_one_to_ten() -> None:
    assert _work("a", importance=10).importance == 10
    for bad in (0, 11):
        with pytest.raises(ValidationError):
            _work("b", importance=bad)


@pytest.mark.parametrize("role", ["lead", "member", "attached"])
def test_family_role_vocabulary(role: str) -> None:
    assert _work("a", family="f", family_role=role).family_role == role


def test_family_role_rejects_other_words() -> None:
    with pytest.raises(ValidationError):
        _work("a", family_role="captain")


@pytest.mark.parametrize("bucket", ["production", "in-development", "seed"])
def test_status_bucket_vocabulary(bucket: str) -> None:
    assert _work("a", status_bucket=bucket).status_bucket == bucket


def test_editorial_fields_are_absent_until_judged() -> None:
    dumped = dump_record(_work("x"))
    assert dumped == {"id": "x", "name": "X"}


def test_extra_is_carried_as_written() -> None:
    extra = {"accent": "#c33", "nested": {"a": [1, 2]}, "ordinal": 3}
    record = _work("x", extra=extra)
    assert record.extra == extra
    assert dump_record(record)["extra"] == extra


def test_empty_containers_are_not_facts() -> None:
    dumped = dump_record(_work("x", tags=[], extra={}, types=[]))
    assert "tags" not in dumped and "extra" not in dumped and "types" not in dumped


def test_removed_fields_are_not_in_the_schema() -> None:
    removed = {
        "status",
        "media",
        "listed",
        "plot",
        "deployment",
        "type",
        "portfolio_themes",
        "color",
        "ordinal",
        "word_count",
    }
    assert not removed & set(WorkRecord.model_fields)
