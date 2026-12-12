"""The description ingest: `docs/description-contract.md`. Tests cite clauses."""

import json
from pathlib import Path

import pytest

from conftest import make_project
from keisaku.ingest.description import parse_description
from keisaku.manifest import KeisakuManifest, ProjectEntry
from keisaku.refresh import refresh_all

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


@pytest.mark.parametrize(
    "text",
    [
        "---\n---\n\nA real description.\n",  # empty frontmatter
        "---\n---\nA real description.\n",  # no blank line after it
        "---  \n\n---\n\nA real description.\n",  # only a blank line inside
        "---\ntitle: x\nkind: y\n---\nA real description.\n",  # several lines
    ],
)
def test_d2_any_frontmatter_block_is_consumed(tmp_path: Path, text: str) -> None:
    write_description(tmp_path, text)
    parse = parse_description(tmp_path)
    assert parse.short == "A real description."
    assert parse.substantive == []


@pytest.mark.parametrize("text", ["---\n---\n", "---\n---", "---\n---\n\n"])
def test_d7_a_file_of_empty_frontmatter_alone_flags_description_empty(
    tmp_path: Path, text: str
) -> None:
    write_description(tmp_path, text)
    parse = parse_description(tmp_path)
    assert (parse.short, parse.substantive) == (None, [])
    assert parse.issues == ["description-empty"]


def test_d2_empty_frontmatter_closes_at_its_own_closing_line(tmp_path: Path) -> None:
    write_description(tmp_path, "---\n---\nThe one-liner.\n---\nMore.\n")
    parse = parse_description(tmp_path)
    assert parse.short == "The one-liner. --- More."  # D3: the body's lines join
    assert parse.substantive == []


def test_d2_a_rule_later_in_the_body_is_not_frontmatter(tmp_path: Path) -> None:
    write_description(tmp_path, "The one-liner.\n\n---\n\nMore.\n")
    parse = parse_description(tmp_path)
    assert parse.short == "The one-liner."
    assert parse.substantive[-1] == "More."


def test_empty_frontmatter_never_reaches_the_state_file(tmp_path: Path) -> None:
    root = make_project(tmp_path, "lantern")
    write_description(root, "---\n---\n\nA real description.\n")
    refresh_all(KeisakuManifest(projects=[ProjectEntry(path=root)]))
    (work,) = json.loads((root / ".keisaku.json").read_text("utf-8"))["works"]
    assert work["short_description"] == "A real description."
    assert "---" not in json.dumps(work)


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
