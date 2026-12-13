"""One project's malformed input never takes the others down.

Each case breaks one input of the first of two refreshed projects: its state
file (valid JSON of the wrong shape, undecodable bytes, a folder where the
file should be, a record whose provenance is not a mapping), a package
manifest of the wrong shape, an undecodable README or contract file, a
folder where the description or the declared contract should be. Then the
refresh, the persisted compose, the live compose, the status compose and a
focused read all carry on: the broken project is reported (as a failed
refresh, a drift line, or a contract issue), its state file is left as it
was for recovery, and the healthy project after it is read and written as
before.
"""

import json
import os
import shutil
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import anyio
import pytest
from mcp.shared.memory import create_connected_server_and_client_session
from typer.testing import CliRunner

from conftest import make_project, write_state
from dashboard_kit import client
from keisaku import mcp_server
from keisaku.aggregate import compose
from keisaku.cli import app
from keisaku.editorial import write_editorial
from keisaku.live import compose_focused, compose_live
from keisaku.manifest import load_manifest, projections_dir
from keisaku.refresh import refresh_all
from keisaku.status_projection import compose_status
from keisaku.watch import run_once

Break = Callable[[Path], None]


def _state(root: Path) -> Path:
    return root / ".keisaku.json"


def _as_array(root: Path) -> None:
    _state(root).write_text('["a", "b"]\n', "utf-8")


def _works_not_a_list(root: Path) -> None:
    _state(root).write_text('{"keisaku": 1, "works": "oops"}\n', "utf-8")


def _undecodable_state(root: Path) -> None:
    _state(root).write_bytes(b'{"keisaku": 1, "works": [\xff\xfe]}\n')


def _state_is_a_folder(root: Path) -> None:
    _state(root).unlink()
    _state(root).mkdir()


def _provenance_not_a_mapping(root: Path) -> None:
    write_state(root, {"id": "broken", "name": "Broken", "_keisaku": "oops"})


def _defaults_not_a_mapping(root: Path) -> None:
    write_state(
        root,
        {
            "id": "broken",
            "name": "Broken",
            "_keisaku": {"generated_at": "x", "derived_defaults": ["id"]},
        },
    )


def _non_record_beside_a_valid_one(root: Path) -> None:
    write_state(root, {"id": "broken", "name": "Broken", "importance": 3}, "not a record")  # type: ignore[arg-type]  # a non-dict entry is the case under test


def _raw_state(text: str) -> Break:
    def brk(root: Path) -> None:
        _state(root).write_text(text, "utf-8")

    return brk


def _record(**fields: Any) -> Break:
    """A state file holding one record for `broken` that someone has judged
    (importance 4), with `fields` on top."""

    def brk(root: Path) -> None:
        write_state(root, {"id": "broken", "name": "Hand Named", "importance": 4, **fields})

    return brk


_PROVENANCE = {"generated_at": "2026-01-01T00:00:00", "generator_version": "1"}

# The state-file cases: the refresh must fail the entry and keep its bytes.
STATE_BREAKS: dict[str, Break] = {
    "array": _as_array,
    "works-not-a-list": _works_not_a_list,
    "undecodable": _undecodable_state,
    "folder": _state_is_a_folder,
    "provenance-not-a-mapping": _provenance_not_a_mapping,
    "defaults-not-a-mapping": _defaults_not_a_mapping,
    "non-record-sibling": _non_record_beside_a_valid_one,
    # An empty container where a mapping belongs is still the wrong type.
    "provenance-an-empty-array": _record(_keisaku=[]),
    "defaults-an-empty-array": _record(_keisaku={**_PROVENANCE, "derived_defaults": []}),
    "provenance-sources-not-a-mapping": _record(_keisaku={**_PROVENANCE, "sources": ["x"]}),
    "provenance-incomplete": _record(_keisaku={"derived_defaults": {"name": "Broken"}}),
    # The envelope: every shape but `{"keisaku": 1, "works": [...]}`.
    "no-works-key": _raw_state('{"id": "broken", "name": "Hand Named", "importance": 4}\n'),
    "an-empty-object": _raw_state("{}\n"),
    "an-unknown-envelope-key": _raw_state('{"keisaku": 1, "works": [], "note": "keep this"}\n'),
    "another-envelope-version": _raw_state('{"keisaku": 2, "works": []}\n'),
    "an-envelope-version-not-a-number": _raw_state('{"keisaku": "1", "works": []}\n'),
    # A record of the wrong shape at each level a reader touches: a derived
    # field, an override, an editorial value, a link, a relationship.
    "derived-field-of-the-wrong-type": _record(license=5),
    "override-of-the-wrong-type": _record(tags="lamp"),
    "editorial-of-the-wrong-type": _record(visibility="everyone"),
    "link-of-the-wrong-shape": _record(links=[{"url": "https://x.example"}]),
    "relationship-of-the-wrong-shape": _record(relationships=[{"type": "inspired_by"}]),
    "id-not-a-string": _record(id=7),
}


def _package_json_array(root: Path) -> None:
    (root / "package.json").write_text("[]\n", "utf-8")


def _pyproject_project_not_a_table(root: Path) -> None:
    (root / "pyproject.toml").write_text('project = "lamp"\n', "utf-8")


def _pyproject_dependencies_not_a_list(root: Path) -> None:
    (root / "pyproject.toml").write_text('[project]\ndependencies = "lampkit"\n', "utf-8")


def _undecodable_readme(root: Path) -> None:
    (root / "README.md").write_bytes(b"# Broken \xff\n\nLive demo: [d](https://d.example)\n")


def _undecodable_contract(root: Path) -> None:
    (root / "ho-process" / "kamae-6-broken-state-memory.md").write_bytes(b"**STATE-SUMMARY**\n\xff")


def _contract_is_a_folder(root: Path) -> None:
    k6 = root / "ho-process" / "kamae-6-broken-state-memory.md"
    k6.unlink()
    k6.mkdir()


def _description_is_a_folder(root: Path) -> None:
    (root / "metadata" / "description.md").mkdir(parents=True)


# The source cases: the project still refreshes, and the source degrades.
SOURCE_BREAKS: dict[str, Break] = {
    "package-json-array": _package_json_array,
    "pyproject-project-not-a-table": _pyproject_project_not_a_table,
    "pyproject-dependencies-not-a-list": _pyproject_dependencies_not_a_list,
    "undecodable-readme": _undecodable_readme,
    "undecodable-contract": _undecodable_contract,
    "contract-is-a-folder": _contract_is_a_folder,
    "description-is-a-folder": _description_is_a_folder,
}


@pytest.fixture
def pair(tmp_path: Path) -> Path:
    """Two refreshed projects, `broken` before `healthy`."""
    for name in ("broken", "healthy"):
        make_project(tmp_path, name)
    path = tmp_path / "keisaku.yaml"
    path.write_text("version: 1\nprojects:\n  - path: broken\n  - path: healthy\n", "utf-8")
    assert not refresh_all(load_manifest(path)).failed
    return path


def _every_read_carries_on(path: Path) -> None:
    manifest = load_manifest(path)
    for agg in (compose(manifest), compose_live(manifest), compose_status(manifest)):
        assert "healthy" in {record.id for record in agg.records}
    focused = compose_focused(manifest, "healthy")
    assert any(record.id == "healthy" and record.state for record in focused.records)


@pytest.mark.parametrize("brk", STATE_BREAKS.values(), ids=list(STATE_BREAKS))
def test_a_malformed_state_file_is_reported_and_kept(pair: Path, brk: Break) -> None:
    broken, healthy = pair.parent / "broken", pair.parent / "healthy"
    brk(broken)
    kept = _state(broken).read_bytes() if _state(broken).is_file() else None
    healthy_state = _state(healthy)
    healthy_state.unlink()  # so the refresh has something to write for it

    report = refresh_all(load_manifest(pair))
    assert [failed for failed, _ in report.failed] == [_state(broken)]
    assert report.written == [healthy_state]
    if kept is not None:
        assert _state(broken).read_bytes() == kept  # preserved for recovery
    _every_read_carries_on(pair)
    live = compose_live(load_manifest(pair))
    assert any("unreadable-state-file: broken" in item for item in live.drift.missing)
    assert "broken" in {record.id for record in live.records}  # served from its derivation


def test_a_record_with_a_key_keisaku_does_not_know_is_read_and_flagged_as_stuck(
    pair: Path,
) -> None:
    """Such a record validates, so every read keeps it, but a rewrite would
    drop the key, so a refresh leaves the file alone. Every read says so,
    rather than serving a record that will never refresh as if it were
    current."""
    broken = pair.parent / "broken"
    _record(colour="amber", shelf="top")(broken)
    kept = _state(broken).read_bytes()
    report = refresh_all(load_manifest(pair))
    assert [failed for failed, _ in report.failed] == [_state(broken)]
    assert "has a key keisaku does not know: 'colour', 'shelf'" in report.failed[0][1]
    assert _state(broken).read_bytes() == kept
    manifest = load_manifest(pair)
    for agg in (compose(manifest), compose_live(manifest), compose_status(manifest)):
        assert [item for item in agg.drift.missing if "broken" in item] == [
            "unrefreshable-state-file: broken (record 'broken' has a key keisaku does not "
            "know: 'colour', 'shelf')"
        ]
    persisted = compose(manifest)
    assert [r.importance for r in persisted.records if r.id == "broken"] == [4]


@pytest.mark.parametrize("brk", SOURCE_BREAKS.values(), ids=list(SOURCE_BREAKS))
def test_a_malformed_source_degrades_and_the_refresh_carries_on(pair: Path, brk: Break) -> None:
    brk(pair.parent / "broken")
    report = refresh_all(load_manifest(pair))
    assert report.failed == []
    _every_read_carries_on(pair)
    live = compose_live(load_manifest(pair))
    assert "broken" in {record.id for record in live.records}


def test_a_dependency_string_is_not_read_letter_by_letter(pair: Path) -> None:
    _pyproject_dependencies_not_a_list(pair.parent / "broken")
    live = compose_live(load_manifest(pair))
    broken = next(record for record in live.records if record.id == "broken")
    assert (broken.tech_stack, broken.tags) == ("Python", ["python"])


def test_a_contract_kept_outside_the_project_is_read(tmp_path: Path) -> None:
    make_project(tmp_path, "lantern")
    outside = tmp_path / "notes" / "lantern-state.md"
    outside.parent.mkdir()
    outside.write_text("**STATE-SUMMARY**\n- **NEXT** — from outside.\n", "utf-8")
    path = tmp_path / "keisaku.yaml"
    path.write_text(
        f"version: 1\nprojects:\n  - path: lantern\n    contract_path: {outside}\n", "utf-8"
    )
    assert not refresh_all(load_manifest(path)).failed
    (record,) = compose_live(load_manifest(path)).records
    assert record.state is not None and record.state.next == "from outside."
    assert record.provenance is not None
    assert record.provenance.sources["contract"] == str(outside)


def test_an_unreadable_contract_is_flagged_not_raised(pair: Path) -> None:
    _undecodable_contract(pair.parent / "broken")
    live = compose_live(load_manifest(pair))
    broken = next(record for record in live.records if record.id == "broken")
    assert broken.state is None
    assert broken.provenance is not None
    assert any(
        i.startswith("contract-file-unreadable: ") for i in broken.provenance.contract_issues
    )


def test_a_valid_sibling_record_is_still_read_beside_a_broken_one(pair: Path) -> None:
    _non_record_beside_a_valid_one(pair.parent / "broken")
    persisted = compose(load_manifest(pair))
    assert [r.importance for r in persisted.records if r.id == "broken"] == [3]
    live = compose_live(load_manifest(pair))
    assert [r.importance for r in live.records if r.id == "broken"] == [3]


# ── the faces ────────────────────────────────────────────────────────────────


def test_the_command_line_reads_and_refreshes_past_a_broken_project(
    pair: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _as_array(pair.parent / "broken")
    monkeypatch.chdir(pair.parent)
    runner = CliRunner()
    status = runner.invoke(app, ["status", "--manifest", str(pair)])
    assert status.exit_code == 0, status.output
    assert "healthy" in status.stdout and "unreadable-state-file: broken" in status.stdout
    refreshed = runner.invoke(app, ["refresh", "--manifest", str(pair)])
    assert refreshed.exit_code == 0, refreshed.output
    assert "not refreshed, left as it was" in refreshed.stdout
    one = runner.invoke(app, ["refresh", str(pair.parent / "broken"), "--manifest", str(pair)])
    assert one.exit_code == 0, one.output
    aggregated = runner.invoke(app, ["aggregate", "--manifest", str(pair)])
    assert aggregated.exit_code == 0, aggregated.output


def test_the_command_line_reports_an_unregistered_broken_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = make_project(tmp_path, "loose")
    _as_array(root)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))
    result = CliRunner().invoke(app, ["refresh", str(root)])
    assert result.exit_code == 1
    assert "left as it was" in result.stderr
    assert _state(root).read_text("utf-8") == '["a", "b"]\n'


def test_the_agent_overview_reads_past_a_broken_project(
    pair: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _as_array(pair.parent / "broken")
    monkeypatch.setattr(mcp_server, "_manifest_override", pair)

    async def call() -> dict[str, Any]:
        async with create_connected_server_and_client_session(mcp_server.server) as session:
            result = await session.call_tool("overview", {})
            assert not result.isError, result.content
            payload: dict[str, Any] = json.loads(getattr(result.content[0], "text", ""))
            return payload

    overview = anyio.run(call)
    assert [row["id"] for row in overview["works"]] == ["broken", "healthy"]


def test_the_watch_regenerates_past_a_broken_project(pair: Path) -> None:
    _as_array(pair.parent / "broken")
    out = projections_dir(pair)
    assert run_once(pair, out, None, 5.0, refresh=True)
    status = json.loads((out / "status.json").read_text("utf-8"))
    assert [row["id"] for row in status["works"]] == ["broken", "healthy"]


def test_a_companions_unparseable_link_never_stops_composition(tmp_path: Path) -> None:
    for name in ("lantern", "site"):
        make_project(tmp_path, name)
    path = tmp_path / "keisaku.yaml"
    path.write_text(
        "version: 1\nprojects:\n  - path: lantern\n"
        "  - path: site\n    companion_of: lantern\n    role: sales\n",
        "utf-8",
    )
    refresh_all(load_manifest(path))
    links = [
        {"label": "bad", "url": "https://[unclosed"},
        {"label": "ok", "url": "https://ok.example"},
    ]
    write_editorial(load_manifest(path), "site", "links", links)
    agg = compose(load_manifest(path))
    lantern = next(record for record in agg.records if record.id == "lantern")
    assert [link.url for link in lantern.links] == ["https://ok.example"]
    write_editorial(load_manifest(path), "site", "links", links[:1])
    agg = compose(load_manifest(path))
    assert "companion-no-url: site" in agg.drift.graph


# ── a record keisaku would have to drop part of ──────────────────────────────


def test_a_record_with_a_key_keisaku_does_not_know_is_kept_whole(pair: Path) -> None:
    broken = pair.parent / "broken"
    _record(importnace=7)(broken)  # a misspelt judgment: rewriting would drop it
    kept = _state(broken).read_bytes()
    report = refresh_all(load_manifest(pair))
    assert [(failed, "importnace" in why) for failed, why in report.failed] == [
        (_state(broken), True)
    ]
    assert _state(broken).read_bytes() == kept
    with pytest.raises(ValueError, match="importnace"):
        write_editorial(load_manifest(pair), "broken", "importance", 5)
    assert _state(broken).read_bytes() == kept
    _every_read_carries_on(pair)


@pytest.mark.parametrize("brk", STATE_BREAKS.values(), ids=list(STATE_BREAKS))
def test_a_judgment_is_never_written_into_a_malformed_state_file(pair: Path, brk: Break) -> None:
    broken = pair.parent / "broken"
    brk(broken)
    kept = _state(broken).read_bytes() if _state(broken).is_file() else None
    with pytest.raises(ValueError):
        write_editorial(load_manifest(pair), "broken", "importance", 5)
    if kept is not None:
        assert _state(broken).read_bytes() == kept


@pytest.mark.parametrize(
    "text", ['{"keisaku": 1, "works": []}\n', '{"works": []}\n'], ids=["versioned", "bare"]
)
def test_a_valid_empty_state_file_is_refreshed(pair: Path, text: str) -> None:
    broken = pair.parent / "broken"
    _state(broken).write_text(text, "utf-8")
    report = refresh_all(load_manifest(pair))
    assert report.failed == [] and _state(broken) in report.written
    assert [w["id"] for w in json.loads(_state(broken).read_text("utf-8"))["works"]] == ["broken"]


# ── a project folder that cannot be read ─────────────────────────────────────


def _root_a_file(root: Path) -> None:
    shutil.rmtree(root)
    root.write_text("not a folder\n", "utf-8")


def _root_a_dangling_link(root: Path) -> None:
    shutil.rmtree(root)
    root.symlink_to(root.parent / "nowhere")


def _root_unreadable(root: Path) -> None:
    root.chmod(0)


def _root_not_enterable(root: Path) -> None:
    root.chmod(0o400)  # listable, but no folder inside it can be entered


ROOT_BREAKS: dict[str, tuple[Break, str]] = {
    "a-file": (_root_a_file, "unusable-root: broken (not a folder)"),
    "a-dangling-link": (_root_a_dangling_link, "missing-root: broken"),
    "unreadable": (_root_unreadable, "unusable-root: broken ("),
    "not-enterable": (_root_not_enterable, "unusable-root: broken (permission denied)"),
}


@pytest.fixture(params=list(ROOT_BREAKS))
def broken_root(request: pytest.FixtureRequest, pair: Path) -> Iterator[tuple[Path, str]]:
    brk, flag = ROOT_BREAKS[request.param]
    root = pair.parent / "broken"
    if request.param in {"unreadable", "not-enterable"} and os.geteuid() == 0:
        pytest.skip("a superuser reads every folder")
    brk(root)
    try:
        yield pair, flag
    finally:
        if root.is_dir() and not root.is_symlink():
            root.chmod(0o755)


def test_an_unusable_project_folder_is_reported_and_the_rest_are_read(
    broken_root: tuple[Path, str],
) -> None:
    pair, flag = broken_root
    manifest = load_manifest(pair)
    healthy = pair.parent / "healthy" / ".keisaku.json"
    healthy.unlink()
    report = refresh_all(manifest)
    assert report.written == [healthy]
    assert all("broken" in str(failed) for failed, _ in report.failed)
    _every_read_carries_on(pair)
    for agg in (compose(manifest), compose_live(manifest), compose_status(manifest)):
        assert any(item.startswith(flag) for item in agg.drift.missing), agg.drift.missing
        assert "broken" not in {record.id for record in agg.records}
    # A focused read that names the broken project reads the rest.
    focused = compose_focused(manifest, "broken")
    assert "healthy" in {record.id for record in focused.records}
    assert any(item.startswith(flag) for item in focused.drift.missing)


def test_an_unusable_project_folder_does_not_stop_the_faces(
    broken_root: tuple[Path, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    pair, _ = broken_root
    runner = CliRunner()
    for args in (["status"], ["refresh"], ["aggregate"]):
        result = runner.invoke(app, [*args, "--manifest", str(pair)])
        assert result.exit_code == 0, result.output
    out = projections_dir(pair)
    assert run_once(pair, out, None, 5.0, refresh=True)
    assert [row["id"] for row in json.loads((out / "status.json").read_text())["works"]] == [
        "healthy"
    ]
    monkeypatch.setattr(mcp_server, "_manifest_override", pair)

    async def call(tool: str, args: dict[str, Any]) -> None:
        async with create_connected_server_and_client_session(mcp_server.server) as session:
            result = await session.call_tool(tool, args)
            assert not result.isError, result.content

    anyio.run(call, "overview", {})
    anyio.run(call, "work_state", {"work_id": "healthy"})
    dashboard = client(pair)
    for page in ("/", "/desk", "/families", "/work/healthy"):
        assert dashboard.get(page).status_code == 200, page
    # The broken registration can still be found and removed by its
    # registered id (a dangling link's is its target's, as a derivation
    # through the link gave it).
    registered = load_manifest(pair).projects[0].registered_id()
    assert registered in dashboard.get("/desk").text
    assert dashboard.get(f"/work/{registered}/stop-tracking").status_code == 200
