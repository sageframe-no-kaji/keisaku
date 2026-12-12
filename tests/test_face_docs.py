"""The documents for the command line, agent, and watch faces agree with the
code: `.env.example` names every environment variable keisaku reads or sets,
and `docs/mcp-face.md` describes every tool the server lists and every field
of an overview row."""

import re
from pathlib import Path

import anyio

from keisaku import mcp_server
from keisaku.status_projection import STATUS_FIELDS

_ROOT = Path(__file__).resolve().parents[1]
_VARIABLE = re.compile(r"\bKEISAKU_[A-Z_]+\b")


def test_the_env_example_names_every_variable_in_the_code() -> None:
    in_code = {
        name
        for path in (_ROOT / "src" / "keisaku").rglob("*.py")
        for name in _VARIABLE.findall(path.read_text(encoding="utf-8"))
    }
    in_example = set(_VARIABLE.findall((_ROOT / ".env.example").read_text(encoding="utf-8")))
    assert in_code, "the scan found no variables at all"
    assert in_code == in_example


def test_the_mcp_doc_has_a_section_for_every_tool_the_server_lists() -> None:
    tools = anyio.run(mcp_server.server.list_tools)
    listed = {tool.name for tool in tools}
    doc = (_ROOT / "docs" / "mcp-face.md").read_text(encoding="utf-8")
    sections = set(re.findall(r"^### `(\w+)\(", doc, flags=re.MULTILINE))
    assert (
        listed
        == sections
        == {
            "overview",
            "needs_me",
            "work_state",
            "graph",
            "drift",
            "set_editorial",
        }
    )


def test_the_mcp_doc_names_every_field_of_an_overview_row() -> None:
    doc = (_ROOT / "docs" / "mcp-face.md").read_text(encoding="utf-8")
    overview = doc.split("### `overview()`", 1)[1].split("### ", 1)[0]
    for name in STATUS_FIELDS:
        assert f"`{name}`" in overview, name
