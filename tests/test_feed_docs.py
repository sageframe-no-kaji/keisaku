"""The two projection contracts name every key the code emits, so a field
added to the schema or a row cannot ship undocumented."""

import re
from pathlib import Path

from keisaku.models import Face, face_map, field_key
from keisaku.status_projection import STATUS_FIELDS

DOCS = Path(__file__).resolve().parent.parent / "docs"


def _table_keys(text: str, heading: str) -> set[str]:
    """The backticked keys in the first column of the table under `heading`."""
    section = text.split(heading, 1)[1].split("\n## ", 1)[0]
    keys: set[str] = set()
    for line in section.splitlines():
        cell = line.split("|")[1] if line.startswith("|") else ""
        keys.update(re.findall(r"`([^`]+)`", cell))
    return keys


def test_the_feed_contract_documents_every_public_field_and_no_private_one() -> None:
    text = (DOCS / "portfolio-feed.md").read_text("utf-8")
    documented = _table_keys(text, "## A work")
    faces = {field_key(name): face for name, face in face_map().items()}
    public = {key for key, face in faces.items() if face is Face.PUBLIC}
    private = {key for key, face in faces.items() if face is Face.PRIVATE}
    assert documented == public
    assert not documented & private


def test_the_status_contract_documents_every_row_key() -> None:
    text = (DOCS / "status-projection.md").read_text("utf-8")
    assert _table_keys(text, "Each row has") == set(STATUS_FIELDS)
