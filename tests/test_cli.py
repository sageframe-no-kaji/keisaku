"""The command line: each command over a manifest of invented projects, the
manifest lookup and its helpful failure, and the help text."""

import json
import sys
from datetime import datetime
from pathlib import Path

import pytest
from typer.testing import CliRunner

from conftest import git, make_project, write_state
from keisaku.cli import TOOL_INSTALL, app, parse_value, survey
from keisaku.emit import emit_projections
from keisaku.manifest import MANIFEST_FILENAME, load_manifest
from keisaku.manifest_edit import FRESH_MANIFEST
from keisaku.statefile import STATE_FILE_VERSION, state_file_path
from test_overlay import write_k6

runner = CliRunner()

_JSON_FILES = ["full.json", "public.json", "status.json"]


@pytest.fixture
def here(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A working folder with no manifest anywhere: an empty home, and the
    current folder set to an empty `work/`."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    return work


def _manifest(folder: Path, *entries: str) -> Path:
    body = "".join(f"  - {entry}\n" for entry in entries)
    path = folder / MANIFEST_FILENAME
    path.write_text(f"version: 1\nprojects:\n{body}" if entries else "version: 1\n", "utf-8")
    return path


# ── help ─────────────────────────────────────────────────────────────────────

_COMMANDS = ("init", "add", "refresh", "status", "aggregate", "set", "mcp", "watch", "serve")


def test_bare_invocation_shows_the_help() -> None:
    result = runner.invoke(app, [])
    assert "Usage" in result.output
    assert "keisaku init" in result.output


@pytest.mark.parametrize("command", _COMMANDS)
def test_every_command_has_help(command: str) -> None:
    result = runner.invoke(app, [command, "--help"])
    assert result.exit_code == 0, result.output
    assert "Usage" in result.output


def test_the_top_level_help_lists_every_command() -> None:
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    for command in _COMMANDS:
        assert command in result.output


# ── finding the manifest ─────────────────────────────────────────────────────


@pytest.mark.parametrize("command", ["status", "refresh", "aggregate", "add ."])
def test_no_manifest_names_the_four_places_and_suggests_init(here: Path, command: str) -> None:
    result = runner.invoke(app, command.split())
    assert result.exit_code == 1
    err = result.stderr
    assert "no manifest found" in err
    assert "--manifest option" in err and "KEISAKU_MANIFEST" in err
    assert str(here / MANIFEST_FILENAME) in err
    assert str(Path.home() / ".config" / "keisaku" / MANIFEST_FILENAME) in err
    assert "keisaku init" in err


def test_set_without_a_manifest_fails_helpfully(here: Path) -> None:
    result = runner.invoke(app, ["set", "lantern", "importance", "7"])
    assert result.exit_code == 1 and "keisaku init" in result.stderr


def test_a_named_manifest_that_is_missing_says_so(
    here: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    result = runner.invoke(app, ["status", "--manifest", str(here / "elsewhere" / "k.yaml")])
    assert result.exit_code == 1
    assert "manifest not found" in result.stderr
    assert f"keisaku init {here / 'elsewhere'}" in result.stderr

    monkeypatch.setenv("KEISAKU_MANIFEST", str(here / "named.yaml"))
    result = runner.invoke(app, ["status"])
    assert result.exit_code == 1 and "named.yaml" in result.stderr


def test_an_invalid_manifest_is_reported_without_a_traceback(here: Path) -> None:
    (here / MANIFEST_FILENAME).write_text("projects: [unclosed\n", encoding="utf-8")
    result = runner.invoke(app, ["status"])
    assert result.exit_code == 1
    assert "not valid YAML" in result.stderr


def test_the_environment_and_the_user_folder_are_found(
    here: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = Path.home() / ".config" / "keisaku"
    user.mkdir(parents=True)
    _manifest(user)
    assert runner.invoke(app, ["status"]).exit_code == 0

    other = here / "other"
    other.mkdir()
    _manifest(other, "path: nowhere")
    monkeypatch.setenv("KEISAKU_MANIFEST", str(other / MANIFEST_FILENAME))
    result = runner.invoke(app, ["status"])
    assert result.exit_code == 0 and "nowhere" in result.stdout


# ── init ─────────────────────────────────────────────────────────────────────


def test_init_writes_the_starter_here_and_points_at_add(here: Path) -> None:
    result = runner.invoke(app, ["init"])
    assert result.exit_code == 0, result.output
    path = here / MANIFEST_FILENAME
    assert path.read_text(encoding="utf-8") == FRESH_MANIFEST
    assert load_manifest(path).projects == []
    assert f"Wrote {path}." in result.stdout
    assert "keisaku add PATH" in result.stdout and "--manifest" not in result.stdout


def test_init_refuses_to_overwrite(here: Path) -> None:
    path = _manifest(here, "path: lantern")
    result = runner.invoke(app, ["init"])
    assert result.exit_code == 1
    assert "already exists" in result.stderr and "never overwrites" in result.stderr
    assert "lantern" in path.read_text(encoding="utf-8")


def test_init_elsewhere_says_how_to_find_it(here: Path) -> None:
    result = runner.invoke(app, ["init", "config"])
    assert result.exit_code == 0
    path = here / "config" / MANIFEST_FILENAME
    assert path.exists()
    assert f"--manifest {path}" in result.stdout and "KEISAKU_MANIFEST" in result.stdout


def test_init_in_the_user_folder_is_found_from_anywhere(here: Path) -> None:
    result = runner.invoke(app, ["init", "~/.config/keisaku"])
    assert result.exit_code == 0
    assert (Path.home() / ".config" / "keisaku" / MANIFEST_FILENAME).exists()
    assert "--manifest" not in result.stdout
    assert runner.invoke(app, ["status"]).exit_code == 0


# ── add ──────────────────────────────────────────────────────────────────────


def test_add_registers_a_project_and_reports_what_it_found(here: Path) -> None:
    runner.invoke(app, ["init"])
    make_project(here, "lantern")
    result = runner.invoke(app, ["add", "lantern"])
    assert result.exit_code == 0, result.output
    assert "Added lantern (lantern)" in result.stdout
    assert (
        "Found a README.md, a git repository, and a state-summary block (stage dev)."
        in result.stdout
    )
    manifest = load_manifest(here / MANIFEST_FILENAME)
    assert [entry.root() for entry in manifest.projects] == [here / "lantern"]


def test_add_reports_what_is_missing(here: Path) -> None:
    runner.invoke(app, ["init"])
    (here / "notes").mkdir()
    (here / "notes" / "README.md").write_text("# Notes\n", encoding="utf-8")
    result = runner.invoke(app, ["add", "notes"])
    assert result.exit_code == 0
    assert (
        "Found a README.md. Missing a git repository and a state-summary block; keisaku "
        "looks for the block in ho-process/kamae-6-<name>-state-memory.md."
    ) in result.stdout


def test_add_writes_a_path_that_means_the_same_from_the_manifest(
    here: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runner.invoke(app, ["init", "config"])
    manifest = here / "config" / MANIFEST_FILENAME
    inside = make_project(here / "config", "lantern")
    outside = make_project(tmp_path, "orchard")
    monkeypatch.chdir(here / "config")
    assert runner.invoke(app, ["add", "lantern", "--manifest", str(manifest)]).exit_code == 0
    monkeypatch.chdir(tmp_path)
    assert runner.invoke(app, ["add", "orchard", "--manifest", str(manifest)]).exit_code == 0
    home_project = make_project(Path.home(), "kiln")
    assert runner.invoke(app, ["add", "~/kiln", "--manifest", str(manifest)]).exit_code == 0

    text = manifest.read_text(encoding="utf-8")
    assert "  - path: lantern\n" in text
    assert f"  - path: {outside}\n" in text
    assert "  - path: ~/kiln\n" in text
    roots = [entry.root().resolve() for entry in load_manifest(manifest).projects]
    assert roots == [inside.resolve(), outside.resolve(), home_project.resolve()]


def test_add_with_an_id_and_read_only(here: Path) -> None:
    runner.invoke(app, ["init"])
    make_project(here, "vendored-thing")
    result = runner.invoke(app, ["add", "vendored-thing", "--id", "wick", "--read-only"])
    assert result.exit_code == 0, result.output
    assert "Added wick (vendored-thing, read-only)" in result.stdout
    (entry,) = load_manifest(here / MANIFEST_FILENAME).projects
    assert (entry.id, entry.read_only) == ("wick", True)


def test_add_refuses_a_missing_folder_a_file_and_a_repeat(here: Path) -> None:
    runner.invoke(app, ["init"])
    make_project(here, "lantern")
    (here / "file.txt").write_text("x", encoding="utf-8")
    assert runner.invoke(app, ["add", "lantern"]).exit_code == 0
    before = (here / MANIFEST_FILENAME).read_bytes()

    for args, message in (
        (["add", "nowhere"], "nowhere is not a folder"),
        (["add", "file.txt"], "file.txt is not a folder"),
        (["add", "./lantern"], "lantern is already in the manifest"),
        (["add", str(here / "lantern")], "lantern is already in the manifest"),
    ):
        result = runner.invoke(app, args)
        assert result.exit_code == 1, args
        assert message in result.stderr, args
    assert (here / MANIFEST_FILENAME).read_bytes() == before


def test_add_refuses_a_duplicate_declared_id(here: Path) -> None:
    runner.invoke(app, ["init"])
    make_project(here, "lantern")
    make_project(here, "orchard")
    assert runner.invoke(app, ["add", "lantern", "--id", "lamp"]).exit_code == 0
    result = runner.invoke(app, ["add", "orchard", "--id", "lamp"])
    assert result.exit_code == 1
    assert "already registers the id 'lamp'" in result.stderr
    make_project(here, "kiln")
    assert runner.invoke(app, ["add", "kiln"]).exit_code == 0
    result = runner.invoke(app, ["add", "orchard", "--id", "kiln"])  # kiln's folder id
    assert result.exit_code == 1 and "already registers the id 'kiln'" in result.stderr


def test_add_needs_an_existing_named_manifest(here: Path) -> None:
    make_project(here, "lantern")
    result = runner.invoke(app, ["add", "lantern", "--manifest", "missing.yaml"])
    assert result.exit_code == 1 and "manifest not found: missing.yaml" in result.stderr


def test_survey_follows_a_declared_contract_path(tmp_path: Path) -> None:
    root = make_project(tmp_path, "lantern")
    assert "Missing a state-summary block; keisaku looks for the block in notes/state.md." in (
        survey(root, Path("notes/state.md"))
    )
    (root / "ho-process" / "kamae-6-lantern-state-memory.md").write_text("no block", "utf-8")
    assert survey(root).startswith("Found a README.md and a git repository. Missing")
    (root / "notes").mkdir()
    (root / "notes" / "state.md").write_text(
        "**STATE-SUMMARY**\n- **COMPLETED** — a.\n- **NEXT** — b.\n"
        "- **ACTION ITEMS / BLOCKS** — none.\n- **PROJECT LIFECYCLE** — oops\n",
        encoding="utf-8",
    )
    assert survey(root, Path("notes/state.md")).endswith("a state-summary block.")
    (root / "README.md").unlink()
    assert survey(root, Path("notes/state.md")).endswith(
        "a state-summary block. Missing a README.md."
    )
    empty = tmp_path / "empty"
    empty.mkdir()
    assert survey(empty).startswith("Found nothing keisaku reads.")


# ── refresh ──────────────────────────────────────────────────────────────────


def test_refresh_of_one_unregistered_folder_writes_its_state_file(repo: Path, here: Path) -> None:
    result = runner.invoke(app, ["refresh", str(repo)])
    assert result.exit_code == 0, result.output
    assert "stage dev" in result.stdout
    env = json.loads(state_file_path(repo).read_text(encoding="utf-8"))
    assert env["keisaku"] == STATE_FILE_VERSION
    assert env["works"][0]["name"] == "Fixture Project"
    assert "state" not in env["works"][0]  # the stage printed above came from the live block


def test_refresh_walks_the_manifest_and_reports_each_case(here: Path) -> None:
    lantern = make_project(here, "lantern")
    torn = make_project(here, "torn")
    state_file_path(torn).write_text("{torn", encoding="utf-8")
    make_project(here, "vendored")
    (here / "plain").mkdir()
    _manifest(
        here,
        "path: lantern",
        "path: torn",
        "path: vendored\n    read_only: true",
        "path: plain",
        "path: gone",
    )
    result = runner.invoke(app, ["refresh"])
    assert result.exit_code == 0, result.output
    out = result.stdout
    assert f"wrote {state_file_path(lantern.resolve())}" in out
    assert f"! not refreshed, left as it was: {state_file_path(torn.resolve())}" in out
    assert f"read-only, not written: {here / 'vendored'}" in out
    assert "plain: no git repository" in out
    assert f"! skipped {here / 'gone'}: no such folder" in out
    assert "1 state file(s) written, 0 unchanged" in out
    assert not state_file_path(here / "vendored").exists()

    again = runner.invoke(app, ["refresh"]).stdout
    assert "0 state file(s) written, 1 unchanged" in again


def test_refresh_of_a_registered_folder_seats_its_declared_id(here: Path) -> None:
    lantern = make_project(here, "lantern")
    make_project(here, "orchard")
    _manifest(here, "path: lantern\n    id: lamp", "path: orchard")
    result = runner.invoke(app, ["refresh", "lantern/ho-process"])  # any folder inside it
    assert result.exit_code == 0, result.output
    assert "1 state file(s) written" in result.stdout
    assert json.loads(state_file_path(lantern).read_text("utf-8"))["works"][0]["id"] == "lamp"
    assert not state_file_path(here / "orchard").exists()


def test_refresh_refuses_a_folder_inside_a_read_only_project(here: Path) -> None:
    vendored = make_project(here, "vendored")
    _manifest(here, "path: vendored\n    read_only: true")
    result = runner.invoke(app, ["refresh", "vendored"])
    assert result.exit_code == 0  # registered: reported as read-only, never written
    assert "read-only, not written" in result.stdout

    inner = vendored / "inner"
    inner.mkdir()
    from conftest import git

    git(inner, "init")
    result = runner.invoke(app, ["refresh", str(inner)])
    assert result.exit_code == 1
    assert "vendored is read-only" in result.stderr
    assert not state_file_path(inner).exists()


def test_refresh_of_an_unregistered_folder_beside_a_manifest(here: Path) -> None:
    lantern = make_project(here, "lantern")
    _manifest(here)
    result = runner.invoke(app, ["refresh", "lantern"])
    assert result.exit_code == 0
    assert "lantern: stage dev" in result.stdout
    assert state_file_path(lantern).exists()


# ── status ───────────────────────────────────────────────────────────────────


@pytest.fixture
def body(here: Path) -> Path:
    """Two refreshed projects: `hot` with a BLOCKED holdup and a stale
    block (an old as_of under a newer last_updated) and an edge to `calm`;
    `calm` with no Kamae 6 at all."""
    hot = here / "hot"
    hot.mkdir()
    write_state(
        hot,
        {
            "id": "hot",
            "name": "Hot",
            "last_updated": "2026-07-10",
            "relationships": [{"target": "calm", "type": "paired_with"}],
        },
    )
    write_k6(hot, next_text="open the next ho.", holdup="BLOCKED: key rotation", as_of="2026-07-01")
    calm = here / "calm"
    calm.mkdir()
    write_state(calm, {"id": "calm", "name": "Calm"})
    return _manifest(here, "path: hot", "path: calm")


def test_status_prints_the_table_the_holdups_and_the_drift(body: Path) -> None:
    result = runner.invoke(app, ["status"])
    assert result.exit_code == 0, result.output
    lines = result.stdout.splitlines()
    assert lines[0].split() == ["project", "stage", "headline", "as", "of"]
    assert lines[1].split()[:4] == ["hot", "dev", "open", "the"]
    assert lines[1].endswith("2026-07-01")
    assert lines[2] == "  !! BLOCKED: key rotation"  # loud, its own line, whole
    assert lines[3].split() == ["calm", "—", "—", "—"]
    assert "! stale: hot (as_of 2026-07-01 < last_updated 2026-07-10)" in result.stdout
    assert "! contract-flags: calm: no-contract-source" in result.stdout
    assert "2 project(s) · 2 edge(s)" in result.stdout
    assert not (body.parent / "aggregate").exists()  # status writes nothing


def test_status_marks_the_recognised_blocked_wording_loudly(body: Path) -> None:
    write_k6(body.parent / "hot", holdup="BLOCKED on the key rotation")
    assert "!! BLOCKED on the key rotation" in runner.invoke(app, ["status"]).stdout


def test_status_prints_a_prose_holdup_quietly(body: Path) -> None:
    write_k6(body.parent / "hot", holdup="waiting on the schema ruling")
    assert "! holdup: waiting on the schema ruling" in runner.invoke(app, ["status"]).stdout


def test_status_rows_a_project_before_its_first_refresh(here: Path) -> None:
    make_project(here, "lantern")
    _manifest(here, "path: lantern")
    result = runner.invoke(app, ["status"])
    assert result.stdout.splitlines()[1].split()[:3] == ["lantern", "dev", "more"]
    assert "! missing-state-file: lantern" in result.stdout


def test_a_project_without_a_readme_is_flagged_until_it_has_one(here: Path) -> None:
    from dashboard_kit import client

    runner.invoke(app, ["init"])
    root = make_project(here, "unnamed")
    (root / "README.md").unlink()
    git(root, "commit", "-qam", "no readme")
    assert runner.invoke(app, ["add", "unnamed"]).exit_code == 0
    assert runner.invoke(app, ["refresh"]).exit_code == 0

    status = runner.invoke(app, ["status"])
    assert "contract-flags: unnamed: readme-missing" in status.stdout
    assert "1 drift item(s)" in status.stdout
    stored = json.loads(state_file_path(root).read_text(encoding="utf-8"))
    assert stored["works"][0]["_keisaku"]["contract_issues"] == ["readme-missing"]
    page = client(here / MANIFEST_FILENAME).get("/")
    assert page.status_code == 200 and "readme-missing" in page.text  # beside the row

    (root / "README.md").write_text("# Unnamed\n", encoding="utf-8")
    git(root, "add", "README.md")
    git(root, "commit", "-qm", "a readme")
    assert runner.invoke(app, ["refresh"]).exit_code == 0
    status = runner.invoke(app, ["status"])
    assert "readme-missing" not in status.stdout and "0 drift item(s)" in status.stdout


def test_status_clips_a_long_headline(here: Path) -> None:
    root = here / "long"
    write_k6(root, next_text="x" * 80 + ".")
    _manifest(here, "path: long")
    row = runner.invoke(app, ["status"]).stdout.splitlines()[1]
    assert "x" * 55 + "…" in row and "x" * 56 not in row


def test_status_over_an_empty_manifest(here: Path) -> None:
    _manifest(here)
    result = runner.invoke(app, ["status"])
    assert result.exit_code == 0
    assert "0 project(s)" in result.stdout


# ── aggregate ────────────────────────────────────────────────────────────────


def test_aggregate_writes_three_projections_beside_the_manifest(body: Path) -> None:
    result = runner.invoke(app, ["aggregate"])
    assert result.exit_code == 0, result.output
    out = body.parent / "aggregate"
    wrote = [line for line in result.stdout.splitlines() if line.startswith("wrote ")]
    assert [Path(line.removeprefix("wrote ")) for line in wrote] == [
        out / name for name in _JSON_FILES
    ]
    assert "2 record(s) · 2 edge(s) (1 inferred)" in result.stdout
    assert "2 status row(s)" in result.stdout
    full = json.loads((out / "full.json").read_text(encoding="utf-8"))
    assert full["works"][0]["state"]["holdup"].startswith("BLOCKED:")
    assert full["works"][0]["blocked"] is True
    public = json.loads((out / "public.json").read_text(encoding="utf-8"))
    assert public["works"] == []  # nothing judged public
    status = json.loads((out / "status.json").read_text(encoding="utf-8"))
    assert [row["id"] for row in status["works"]] == ["hot", "calm"]


def test_aggregate_takes_an_output_folder_and_refuses_a_read_only_one(
    body: Path, tmp_path: Path
) -> None:
    out = tmp_path / "elsewhere" / "out"
    assert runner.invoke(app, ["aggregate", "--out", str(out)]).exit_code == 0
    assert sorted(p.name for p in out.iterdir()) == _JSON_FILES

    vendored = make_project(body.parent, "vendored")
    _manifest(body.parent, "path: hot", "path: vendored\n    read_only: true")
    result = runner.invoke(app, ["aggregate", "--out", str(vendored / "aggregate")])
    assert result.exit_code == 1 and "read-only" in result.stderr


def test_aggregate_writes_exactly_what_the_emit_function_writes(
    body: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The command is a pass-through to `emit_projections`; the clock is fixed
    # so `generated_at` agrees.
    monkeypatch.setenv("KEISAKU_NOW", datetime.now().replace(microsecond=0).isoformat())
    verb, direct = tmp_path / "verb", tmp_path / "direct"
    assert runner.invoke(app, ["aggregate", "--out", str(verb)]).exit_code == 0
    emit_projections(load_manifest(body), direct)
    for name in _JSON_FILES:
        assert (verb / name).read_bytes() == (direct / name).read_bytes(), name


# ── set ──────────────────────────────────────────────────────────────────────


def test_set_writes_a_judgment_that_survives_a_refresh(here: Path) -> None:
    lantern = make_project(here, "lantern")
    _manifest(here, "path: lantern")
    runner.invoke(app, ["refresh"])
    result = runner.invoke(app, ["set", "lantern", "importance", "7"])
    assert result.exit_code == 0, result.output
    assert result.stdout == "Set importance on lantern: 7\n"
    runner.invoke(app, ["refresh"])
    assert json.loads(state_file_path(lantern).read_text("utf-8"))["works"][0]["importance"] == 7

    assert runner.invoke(app, ["set", "lantern", "hero", "A light to read by."]).exit_code == 0
    assert runner.invoke(app, ["set", "lantern", "types", '["tool"]']).exit_code == 0
    work = json.loads(state_file_path(lantern).read_text("utf-8"))["works"][0]
    assert (work["hero"], work["types"]) == ("A light to read by.", ["tool"])

    result = runner.invoke(app, ["set", "lantern", "importance", "null"])
    assert result.stdout == "Withdrew importance on lantern.\n"
    assert "importance" not in json.loads(state_file_path(lantern).read_text("utf-8"))["works"][0]


def test_set_refuses_a_derived_field_an_unknown_project_and_a_bad_value(here: Path) -> None:
    lantern = make_project(here, "lantern")
    _manifest(here, "path: lantern")
    runner.invoke(app, ["refresh"])
    before = state_file_path(lantern).read_bytes()
    for args, message in (
        (["set", "lantern", "repo", "x"], "'repo' is derived"),
        (["set", "nowhere", "importance", "7"], "no state file carries 'nowhere'"),
        (["set", "lantern", "importance", "15"], "invalid value for 'importance'"),
        (["set", "lantern", "vibes", "1"], "unknown field 'vibes'"),
    ):
        result = runner.invoke(app, args)
        assert result.exit_code == 1, args
        assert message in result.stderr, args
    assert state_file_path(lantern).read_bytes() == before


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("7", 7),
        ("true", True),
        ("null", None),
        ('["a", "b"]', ["a", "b"]),
        ('{"k": 1}', {"k": 1}),
        ("plain words", "plain words"),
        ('"7"', "7"),
    ],
)
def test_parse_value(text: str, value: object) -> None:
    assert parse_value(text) == value


# ── mcp ──────────────────────────────────────────────────────────────────────


def test_mcp_finds_the_manifest_configures_and_serves(
    here: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from keisaku import mcp_server

    manifest = _manifest(here)
    served: list[bool] = []
    monkeypatch.setattr(mcp_server.server, "run", lambda: served.append(True))
    monkeypatch.setattr(mcp_server, "_manifest_override", None)

    result = runner.invoke(app, ["mcp"])
    assert result.exit_code == 0, result.output
    assert served == [True]
    assert mcp_server._manifest_override == manifest


def test_mcp_without_a_manifest_fails_before_serving(
    here: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from keisaku import mcp_server

    monkeypatch.setattr(mcp_server.server, "run", lambda: pytest.fail("must not serve"))
    result = runner.invoke(app, ["mcp"])
    assert result.exit_code == 1 and "keisaku init" in result.stderr


# ── a missing extra ──────────────────────────────────────────────────────────


def test_serve_without_the_extra_says_how_to_add_it_both_ways(
    here: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _manifest(here)
    monkeypatch.setitem(sys.modules, "uvicorn", None)  # an import of it now fails
    result = runner.invoke(app, ["serve"])
    assert result.exit_code == 1
    assert "the dashboard needs the 'server' extra" in result.stderr
    assert "uv sync --extra server" in result.stderr  # a checkout
    assert TOOL_INSTALL in result.stderr  # a tool install
    assert "keisaku[server,watch]" in TOOL_INSTALL and '--python ">=3.11"' in TOOL_INSTALL


def test_the_tool_install_line_is_the_readmes() -> None:
    readme = (Path(__file__).resolve().parents[1] / "README.md").read_text(encoding="utf-8")
    assert TOOL_INSTALL in readme
