"""The description ingest: `docs/description-contract.md`. Tests cite clauses."""

from pathlib import Path

from keisaku.ingest.description import parse_description

_SAMPLE = """# alpha — description

One sentence saying what it is.

First full paragraph, two sentences long. It keeps going.

Second full paragraph.
"""


def write_description(root: Path, text: str) -> Path:
    """Write a project's `metadata/description.md`."""
    (root / "metadata").mkdir(exist_ok=True)
    path = root / "metadata" / "description.md"
    path.write_text(text, encoding="utf-8")
    return path


def test_first_paragraph_is_short_rest_is_substantive(tmp_path: Path) -> None:
    path = write_description(tmp_path, _SAMPLE)
    parse = parse_description(tmp_path)
    assert parse.short == "One sentence saying what it is."
    assert parse.substantive == [
        "First full paragraph, two sentences long. It keeps going.",
        "Second full paragraph.",
    ]
    assert parse.issues == []
    assert parse.source == path


def test_d3_headings_are_apparatus_and_line_breaks_join(tmp_path: Path) -> None:
    write_description(tmp_path, "# Title\n\nA sentence\nwrapped across lines.\n\n## Sub\n\nMore.\n")
    parse = parse_description(tmp_path)
    assert parse.short == "A sentence wrapped across lines."
    assert parse.substantive == ["More."]


def test_d2_frontmatter_is_tolerated_and_consumed_for_nothing(tmp_path: Path) -> None:
    write_description(tmp_path, "---\nwork_id: alpha\n---\n\nThe one-liner.\n")
    parse = parse_description(tmp_path)
    assert parse.short == "The one-liner."
    assert parse.substantive == []


def test_d7_absent_file_is_silent(tmp_path: Path) -> None:
    parse = parse_description(tmp_path)
    assert parse.short is None
    assert parse.substantive == []
    assert parse.source is None
    assert parse.issues == []


def test_d7_empty_file_flags_description_empty(tmp_path: Path) -> None:
    write_description(tmp_path, "# Only a heading\n\n")
    parse = parse_description(tmp_path)
    assert parse.short is None
    assert parse.issues == ["description-empty"]
