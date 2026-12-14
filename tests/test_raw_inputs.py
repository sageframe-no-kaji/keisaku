"""A file is judged as written, byte for byte, and one that cannot be read
stops only itself.

A repeated key inside one JSON object is decided by the decoder (the last
one wins) before any model sees the record, so it is caught while the text
is decoded: such a state file is someone's judgments in a form keisaku
cannot carry, and it is left as it was and reported. A value the decoder or
the model cannot handle (an integer past the interpreter's digit limit, a
value nested deeper than the serialiser goes) fails that one file, never a
command about another project. The same holds for the project files a
derivation reads, the manifest, and a value typed on the command line.
"""

import json
from collections.abc import Callable
from pathlib import Path

import anyio
import pytest
from mcp.shared.memory import create_connected_server_and_client_session
from typer.testing import CliRunner

from conftest import make_project
from keisaku import mcp_server
from keisaku.cli import app
from keisaku.manifest import load_manifest
from keisaku.refresh import refresh_all

Plant = Callable[[str], str]


def _state(root: Path) -> Path:
    return root / ".keisaku.json"


@pytest.fixture
def pair(tmp_path: Path) -> Path:
    """`alder`, declared `cedar`, and `birch`, both refreshed."""
    make_project(tmp_path, "alder")
    make_project(tmp_path, "birch")
    path = tmp_path / "keisaku.yaml"
    path.write_text(
        "version: 1\nprojects:\n  - path: alder\n    id: cedar\n  - path: birch\n", "utf-8"
    )
    refresh_all(load_manifest(path))
    return path


def _plant(root: Path, key: str, raw_value: str) -> bytes:
    """Write `"key": <raw_value>` into the record's text by hand, after its
    name, and return the bytes."""
    text = _state(root).read_text("utf-8")
    marker = '"name": '
    head, tail = text.split(marker, 1)
    name, rest = tail.split("\n", 1)
    text = f"{head}{marker}{name}\n      {json.dumps(key)}: {raw_value},\n{rest}"
    _state(root).write_text(text, "utf-8")
    return _state(root).read_bytes()


def _nested(depth: int) -> str:
    return "[" * depth + "1" + "]" * depth


REPEATED = {
    "inside-extra": ("extra", '{"caption": "first", "caption": "last"}'),
    "a-judgment": ("importance", '3, "importance": 4'),
    "inside-a-link": ("links", '[{"label": "a", "label": "b"}]'),
}


@pytest.mark.parametrize(("key", "raw"), REPEATED.values(), ids=list(REPEATED))
def test_a_repeated_key_leaves_the_file_as_it_was(pair: Path, key: str, raw: str) -> None:
    alder = pair.parent / "alder"
    kept = _plant(alder, key, raw)
    runner = CliRunner()
    result = runner.invoke(app, ["set", "cedar", "hero", "example", "--manifest", str(pair)])
    assert result.exit_code == 1
    assert "appears twice" in result.output
    assert _state(alder).read_bytes() == kept

    # A changed declaration forces a rewrite at the next refresh: still kept.
    pair.write_text(pair.read_text("utf-8").replace("id: cedar", "id: elm"), "utf-8")
    result = runner.invoke(app, ["refresh", "--manifest", str(pair)])
    assert "not refreshed, left as it was" in result.output
    assert _state(alder).read_bytes() == kept
    result = runner.invoke(app, ["status", "--manifest", str(pair)])
    assert "unreadable-state-file: alder" in result.output


UNREADABLE = {
    "an-integer-past-the-digit-limit": ("extra", '{"value": ' + "1" * 4500 + "}"),
    "nesting-past-the-serialiser": ("extra", '{"value": ' + _nested(300) + "}"),
    "nesting-past-the-decoder": ("extra", '{"value": ' + _nested(100_000) + "}"),
}


@pytest.mark.parametrize(("key", "raw"), UNREADABLE.values(), ids=list(UNREADABLE))
def test_a_value_that_cannot_be_read_stops_only_its_own_file(
    pair: Path, key: str, raw: str
) -> None:
    alder, birch = pair.parent / "alder", pair.parent / "birch"
    kept = _plant(alder, key, raw)
    runner = CliRunner()

    result = runner.invoke(app, ["set", "birch", "importance", "4", "--manifest", str(pair)])
    assert result.exit_code == 0, result.output
    assert json.loads(_state(birch).read_text("utf-8"))["works"][0]["importance"] == 4
    result = runner.invoke(app, ["aggregate", "--manifest", str(pair)])
    assert result.exit_code == 0, result.output
    assert "alder" in (pair.parent / "aggregate" / "full.json").read_text("utf-8")
    result = runner.invoke(app, ["status", "--manifest", str(pair)])
    assert result.exit_code == 0, result.output
    assert "state-file: alder" in result.output
    result = runner.invoke(app, ["refresh", "--manifest", str(pair)])
    assert result.exit_code == 0, result.output
    result = runner.invoke(app, ["set", "cedar", "importance", "4", "--manifest", str(pair)])
    assert result.exit_code == 1
    assert _state(alder).read_bytes() == kept

    mcp_server.configure(pair)

    async def overview() -> bool:
        async with create_connected_server_and_client_session(mcp_server.server) as session:
            return bool((await session.call_tool("overview", {})).isError)

    assert anyio.run(overview) is False


PROJECT_FILES = {
    "package-json-integer": ("package.json", '{"dependencies": {"x": ' + "1" * 4500 + "}}"),
    "package-json-nesting": ("package.json", '{"dependencies": ' + _nested(100_000) + "}"),
    "pyproject-integer": ("pyproject.toml", "[project]\nversion = " + "1" * 4500 + "\n"),
    "cargo-integer": ("Cargo.toml", "[dependencies]\nx = " + "1" * 4500 + "\n"),
}


@pytest.mark.parametrize(("name", "text"), PROJECT_FILES.values(), ids=list(PROJECT_FILES))
def test_a_project_file_that_cannot_be_read_degrades_its_own_project(
    pair: Path, name: str, text: str
) -> None:
    (pair.parent / "alder" / name).write_text(text, "utf-8")
    mcp_server.configure(pair)

    async def call() -> list[bool]:
        async with create_connected_server_and_client_session(mcp_server.server) as session:
            return [
                bool((await session.call_tool("overview", {})).isError),
                bool((await session.call_tool("work_state", {"work_id": "birch"})).isError),
            ]

    assert anyio.run(call) == [False, False]
    result = CliRunner().invoke(app, ["refresh", "--manifest", str(pair)])
    assert result.exit_code == 0, result.output


def test_a_manifest_with_a_repeated_key_is_refused(tmp_path: Path) -> None:
    make_project(tmp_path, "alder")
    path = tmp_path / "keisaku.yaml"
    path.write_text("version: 1\nprojects:\n  - path: alder\n    id: cedar\n    id: elm\n", "utf-8")
    result = CliRunner().invoke(app, ["status", "--manifest", str(path)])
    assert result.exit_code == 1
    assert "'id' appears twice" in result.output


@pytest.mark.parametrize(
    "value",
    ['{"caption": "first", "caption": "last"}', '{"value": ' + "1" * 4500 + "}"],
    ids=["a-repeated-key", "an-integer-past-the-digit-limit"],
)
def test_a_typed_value_that_cannot_be_read_whole_is_refused(pair: Path, value: str) -> None:
    alder = pair.parent / "alder"
    before = _state(alder).read_bytes()
    result = CliRunner().invoke(app, ["set", "cedar", "extra", value, "--manifest", str(pair)])
    assert result.exit_code == 1
    assert result.exception is None or isinstance(result.exception, SystemExit)
    assert _state(alder).read_bytes() == before
