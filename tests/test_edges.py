"""The edge model: a discriminated union on `edge_class`."""

import pytest
from pydantic import ValidationError

from keisaku.models import NarrativeEdge, OperationalEdge, WorkRecord


def _record(relationships: list[dict[str, object]]) -> WorkRecord:
    return WorkRecord.model_validate({"id": "x", "name": "X", "relationships": relationships})


def test_narrative_edge_round_trips() -> None:
    record = _record([{"target": "lantern", "type": "descends_from", "edge_class": "narrative"}])
    edge = record.relationships[0]
    assert isinstance(edge, NarrativeEdge)
    assert edge.type == "descends_from"


def test_missing_edge_class_defaults_to_narrative() -> None:
    record = _record([{"target": "lantern", "type": "paired_with"}])
    assert isinstance(record.relationships[0], NarrativeEdge)


def test_operational_type_on_a_narrative_edge_is_unrepresentable() -> None:
    with pytest.raises(ValidationError):
        _record([{"target": "method", "type": "consumes_spec_of"}])


def test_operational_edge_round_trips() -> None:
    record = _record(
        [{"target": "method", "type": "consumes_spec_of", "edge_class": "operational"}]
    )
    edge = record.relationships[0]
    assert isinstance(edge, OperationalEdge)
    assert edge.type == "consumes_spec_of"


def test_strength_is_rejected_off_documents_edges() -> None:
    with pytest.raises(ValidationError, match="documents"):
        _record([{"target": "lantern", "type": "paired_with", "strength": 2}])


def test_documents_edge_defaults_strength_to_topical() -> None:
    record = _record([{"target": "lantern", "type": "documents"}])
    edge = record.relationships[0]
    assert isinstance(edge, NarrativeEdge)
    assert edge.strength == 1  # unspecified documents strength is topical


def test_documents_edge_keeps_declared_strength() -> None:
    record = _record([{"target": "lantern", "type": "documents", "strength": 3}])
    edge = record.relationships[0]
    assert isinstance(edge, NarrativeEdge)
    assert edge.strength == 3


@pytest.mark.parametrize("edge_type", ["part_of", "feeds"])
def test_part_of_and_feeds_are_declarable_operational_edges(edge_type: str) -> None:
    # An embed (a widget inside a site) and the producer's side of a feed.
    record = _record([{"target": "t", "type": edge_type, "edge_class": "operational"}])
    edge = record.relationships[0]
    assert isinstance(edge, OperationalEdge)
    assert edge.type == edge_type
    with pytest.raises(ValidationError):
        _record([{"target": "t", "type": edge_type, "edge_class": "narrative"}])


@pytest.mark.parametrize("edge_type", ["companion_of", "has_companion"])
def test_companion_edges_are_view_only_and_never_declarable(edge_type: str) -> None:
    # The manifest is the one home of a companion relation.
    for edge_class in ("operational", "narrative"):
        with pytest.raises(ValidationError):
            _record([{"target": "t", "type": edge_type, "edge_class": edge_class}])
