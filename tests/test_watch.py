"""keisaku watch: the regeneration, the command and its environment, `--once`,
`--refresh`, the watch set and the hot-source rule, and the loop on a virtual
clock."""

import hashlib
import json
import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from datetime import date
from pathlib import Path

import pytest
from typer.testing import CliRunner

from keisaku import watch
from keisaku.cli import AFTER_ENV, TOOL_INSTALL, app
from keisaku.editorial import write_editorial
from keisaku.emit import Emission, emit_projections
from keisaku.manifest import MANIFEST_FILENAME, KeisakuManifest, ProjectEntry, load_manifest
from keisaku.refresh import refresh_all
from keisaku.statefile import state_file_path
from keisaku.tracking import stop_tracking

runner = CliRunner()

_JSON_FILES = ["full.json", "public.json", "status.json"]

_K6 = """---
kamae: 6
---

# {name} — State Memory

**STATE-SUMMARY**
- **COMPLETED** — fixture work.
- **NEXT** — more fixture work.
- **ACTION ITEMS / BLOCKS** — none blocking.
- **PROJECT LIFECYCLE** — dev.
"""

_OLD = "2026-01-01T12:00:00"


def _git(root: Path, *args: str, when: str | None = None) -> None:
    env = {**os.environ}
    if when is not None:
        env |= {"GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when}
    subprocess.run(
        ["git", "-c", "user.email=t@example.com", "-c", "user.name=Test", *args],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
        env=env,
    )


def make_repo(base: Path, name: str, *, k6: bool = True) -> Path:
    """A derivable git repository committed on an old date: a README heading
    and, by default, a Kamae 6 under ho-process/."""
    root = base / name
    root.mkdir(parents=True)
    (root / "README.md").write_text(f"# {name.title()}\n\nA test repo.\n", encoding="utf-8")
    if k6:
        (root / "ho-process").mkdir()
        (root / "ho-process" / f"kamae-6-{name}-state-memory.md").write_text(
            _K6.format(name=name), encoding="utf-8"
        )
    _git(root, "init")
    _git(root, "add", ".")
    _git(root, "commit", "-m", "fixture", when=_OLD)
    return root


def write_manifest(path: Path, *entries: str) -> Path:
    """`entries` are raw YAML project-entry bodies (`path: ...` and any extras)."""
    body = "".join(f"  - {entry}\n" for entry in entries)
    path.write_text(f"version: 1\nprojects:\n{body}" if entries else "version: 1\n", "utf-8")
    return path


@pytest.fixture
def corpus(tmp_path: Path) -> tuple[Path, Path]:
    """One project with a Kamae 6 and a manifest naming it: (manifest, project)."""
    repo = make_repo(tmp_path / "code", "alpha")
    return write_manifest(tmp_path / MANIFEST_FILENAME, f"path: {repo}"), repo


@pytest.fixture
def logs(capsys: pytest.CaptureFixture[str]) -> Iterator[pytest.CaptureFixture[str]]:
    """The watch's stderr sink at DEBUG, captured."""
    watch.configure_logging("DEBUG")
    yield capsys


# ── the command and its environment ─────────────────────────────────────────


def test_after_env_adds_the_three_variables_to_the_parent_environment(
    tmp_path: Path, corpus: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("KEISAKU_PARENT_MARK", "inherited")
    out = tmp_path / "out"
    emission: Emission = emit_projections(load_manifest(corpus[0]), out)
    env = watch.after_env(emission, out)
    assert env["KEISAKU_STATUS_PATH"] == str(out.resolve() / "status.json")
    assert env["KEISAKU_AGGREGATE_DIR"] == str(out.resolve())
    assert env["KEISAKU_GENERATED_AT"] == emission.status.generated_at
    assert env["KEISAKU_PARENT_MARK"] == "inherited"


def test_run_after_without_a_command_spawns_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    def no_spawn(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("no subprocess may be spawned")

    monkeypatch.setattr(watch, "_spawn", no_spawn)
    assert watch.run_after(None, {}, 1.0) is None
    assert watch.run_after("", {}, 1.0) is None


def test_run_after_reports_the_exit_code_and_logs_failure(
    logs: pytest.CaptureFixture[str],
) -> None:
    assert watch.run_after("exit 0", dict(os.environ), 5.0) == 0
    assert watch.run_after("exit 7", dict(os.environ), 5.0) == 7
    err = logs.readouterr().err
    assert "after-command exited 0" in err
    assert "ERROR" in err and "after-command exited 7" in err


def test_run_after_kills_a_command_past_its_timeout(logs: pytest.CaptureFixture[str]) -> None:
    started = time.perf_counter()
    assert watch.run_after("sleep 5", dict(os.environ), 0.1) == watch.TIMEOUT_CODE
    assert time.perf_counter() - started < 2.0
    assert "timed out after 0.1s and was killed" in logs.readouterr().err


def test_run_after_reports_a_spawn_failure(
    monkeypatch: pytest.MonkeyPatch, logs: pytest.CaptureFixture[str]
) -> None:
    def cannot_spawn(*_args: object, **_kwargs: object) -> None:
        raise OSError("no /bin/sh here")

    monkeypatch.setattr(watch, "_spawn", cannot_spawn)
    assert watch.run_after("echo hi", {}, 1.0) == watch.SPAWN_FAILED_CODE
    assert "could not start: no /bin/sh here" in logs.readouterr().err


def test_configure_logging_reads_the_level_from_the_environment(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from loguru import logger

    monkeypatch.setenv("KEISAKU_LOG_LEVEL", "warning")
    watch.configure_logging()
    logger.info("quiet line")
    logger.warning("loud line")
    err = capsys.readouterr().err
    assert "quiet line" not in err and "WARNING | loud line" in err
    monkeypatch.setenv("KEISAKU_LOG_LEVEL", "NOPE")
    with pytest.raises(ValueError):
        watch.configure_logging()
    watch.configure_logging("DEBUG")


# ── the regeneration ────────────────────────────────────────────────────────


def test_regenerate_emits_three_json_files_and_reports_what_happened(
    tmp_path: Path, corpus: tuple[Path, Path], logs: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    result = watch.regenerate(corpus[0], out, None, 5.0)
    assert [p.name for p in result.paths] == _JSON_FILES
    assert sorted(p.name for p in out.iterdir()) == _JSON_FILES
    assert result.after_code is None and result.ok
    # One status row (its hot layer read live from the Kamae 6) and no
    # persisted record: the fixture has no state file, and full.json reads
    # only state files.
    assert result.rows == 1 and result.records == 0 and result.refreshed == []
    status = json.loads((out / "status.json").read_text(encoding="utf-8"))
    assert status["generated_at"] == result.generated_at
    assert "regenerated 1 status rows, 0 records" in logs.readouterr().err


def test_regeneration_ok_tracks_the_command(tmp_path: Path, corpus: tuple[Path, Path]) -> None:
    assert watch.regenerate(corpus[0], tmp_path / "o", "true", 5.0).ok
    failed = watch.regenerate(corpus[0], tmp_path / "o", "false", 5.0)
    assert failed.after_code == 1 and not failed.ok


def test_run_once_logs_a_raising_regeneration_and_returns_false(
    tmp_path: Path, logs: pytest.CaptureFixture[str]
) -> None:
    assert watch.run_once(tmp_path / "absent.yaml", tmp_path / "out", None, 5.0, False) is False
    err = logs.readouterr().err
    assert "regeneration failed" in err and "Traceback" in err
    assert "manifest not found" in err


# ── the command line: --once ────────────────────────────────────────────────


def test_once_writes_three_json_files_and_exits_zero(
    tmp_path: Path, corpus: tuple[Path, Path]
) -> None:
    out = tmp_path / "out"
    result = runner.invoke(
        app, ["watch", "--once", "--manifest", str(corpus[0]), "--out", str(out)]
    )
    assert result.exit_code == 0, result.output
    assert sorted(p.name for p in out.iterdir()) == _JSON_FILES
    assert "watch: regenerated" in result.stderr


def test_once_writes_beside_the_manifest_by_default(
    tmp_path: Path, corpus: tuple[Path, Path]
) -> None:
    result = runner.invoke(app, ["watch", "--once", "--manifest", str(corpus[0])])
    assert result.exit_code == 0, result.output
    assert sorted(p.name for p in (tmp_path / "aggregate").iterdir()) == _JSON_FILES


def test_once_hands_the_command_the_three_variables(
    tmp_path: Path, corpus: tuple[Path, Path]
) -> None:
    out, seen = tmp_path / "out", tmp_path / "env.txt"
    result = runner.invoke(
        app,
        [
            "watch",
            "--once",
            "--manifest",
            str(corpus[0]),
            "--out",
            str(out),
            "--after",
            f"env | grep '^KEISAKU_' > {seen}; echo $KEISAKU_STATUS_PATH >> {seen}",
        ],
    )
    assert result.exit_code == 0, result.output
    lines = seen.read_text(encoding="utf-8").splitlines()
    env = dict(line.split("=", 1) for line in lines if "=" in line)
    status_path = out.resolve() / "status.json"
    assert env["KEISAKU_STATUS_PATH"] == str(status_path)
    assert Path(env["KEISAKU_STATUS_PATH"]).is_absolute()
    assert env["KEISAKU_AGGREGATE_DIR"] == str(out.resolve())
    status = json.loads(status_path.read_text(encoding="utf-8"))
    assert env["KEISAKU_GENERATED_AT"] == status["generated_at"]
    assert lines[-1] == str(status_path)  # the shell expanded the variable


def test_the_flag_wins_over_the_environment_variable(
    tmp_path: Path, corpus: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    from_env, from_flag = tmp_path / "env-ran", tmp_path / "flag-ran"
    monkeypatch.setenv(AFTER_ENV, f"touch {from_env}")
    args = ["watch", "--once", "--manifest", str(corpus[0]), "--out", str(tmp_path / "out")]
    assert runner.invoke(app, [*args, "--after", f"touch {from_flag}"]).exit_code == 0
    assert from_flag.exists() and not from_env.exists()
    assert runner.invoke(app, args).exit_code == 0  # the flag absent: the variable runs
    assert from_env.exists()


def test_an_empty_flag_switches_the_variable_off(
    tmp_path: Path, corpus: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(AFTER_ENV, "exit 9")
    args = ["watch", "--once", "--manifest", str(corpus[0]), "--out", str(tmp_path / "out")]
    assert runner.invoke(app, [*args, "--after", ""]).exit_code == 0


def test_no_flag_and_no_variable_spawns_nothing(
    tmp_path: Path, corpus: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_spawn(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("no subprocess may be spawned")

    monkeypatch.setattr(watch, "_spawn", no_spawn)
    args = ["watch", "--once", "--manifest", str(corpus[0]), "--out", str(tmp_path / "out")]
    assert runner.invoke(app, args).exit_code == 0


def test_a_failing_command_is_logged_and_once_exits_one(
    tmp_path: Path, corpus: tuple[Path, Path]
) -> None:
    out = tmp_path / "out"
    args = ["watch", "--once", "--manifest", str(corpus[0]), "--out", str(out)]
    result = runner.invoke(app, [*args, "--after", "exit 7"])
    assert result.exit_code == 1
    assert "after-command exited 7" in result.stderr
    assert sorted(p.name for p in out.iterdir()) == _JSON_FILES  # the projections are whole
    json.loads((out / "status.json").read_text(encoding="utf-8"))


def test_a_command_past_its_timeout_is_killed_and_once_exits_one(
    tmp_path: Path, corpus: tuple[Path, Path]
) -> None:
    args = ["watch", "--once", "--manifest", str(corpus[0]), "--out", str(tmp_path / "out")]
    result = runner.invoke(app, [*args, "--after", "sleep 5", "--after-timeout", "0.1"])
    assert result.exit_code == 1
    assert "timed out" in result.stderr


def test_a_raising_regeneration_leaves_the_files_whole_and_exits_one(
    tmp_path: Path, corpus: tuple[Path, Path]
) -> None:
    manifest, _ = corpus
    out = tmp_path / "out"
    args = ["watch", "--once", "--manifest", str(manifest), "--out", str(out)]
    assert runner.invoke(app, args).exit_code == 0
    before = {name: (out / name).read_bytes() for name in _JSON_FILES}

    # An output folder the regeneration cannot write into makes it raise.
    # (A project's malformed source never does: it degrades and is flagged.)
    out.chmod(0o555)
    try:
        result = runner.invoke(app, args)
    finally:
        out.chmod(0o755)
    assert result.exit_code == 1
    assert "regeneration failed" in result.stderr and "Traceback" in result.stderr
    assert {name: (out / name).read_bytes() for name in _JSON_FILES} == before
    assert sorted(p.name for p in out.iterdir()) == _JSON_FILES  # no temporary file left


def test_a_bad_log_level_is_a_configuration_error(
    corpus: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("KEISAKU_LOG_LEVEL", "LOUDEST")
    result = runner.invoke(app, ["watch", "--once", "--manifest", str(corpus[0])])
    assert result.exit_code == 1
    assert "bad log level" in result.stderr


def test_watch_without_a_manifest_says_where_it_looked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["watch", "--once"])
    assert result.exit_code == 1
    assert "no manifest found" in result.stderr and "keisaku init" in result.stderr


def test_watch_without_the_extra_names_it_and_exits_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(sys.modules, "keisaku.watch", None)
    result = runner.invoke(app, ["watch", "--once"])
    assert result.exit_code == 1
    assert "watch needs the 'watch' extra" in result.stderr
    assert "uv sync --extra watch" in result.stderr  # a checkout
    assert TOOL_INSTALL in result.stderr  # a tool install
    assert runner.invoke(app, ["--help"]).exit_code == 0


def test_keisaku_imports_with_the_extra_hidden() -> None:
    code = (
        "import sys\n"
        "for name in ('watchdog', 'loguru', 'keisaku.watch'):\n"
        "    sys.modules[name] = None\n"
        "import keisaku, keisaku.cli\n"
        "print('ok')\n"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "ok"


# ── --refresh ───────────────────────────────────────────────────────────────


@pytest.fixture
def refreshed_corpus(tmp_path: Path) -> tuple[Path, Path]:
    """A manifest whose project already carries a written state file (an old
    commit date) with an authored judgment, plus an entry whose folder is
    gone."""
    manifest, repo = (
        write_manifest(
            tmp_path / MANIFEST_FILENAME,
            f"path: {tmp_path / 'code' / 'alpha'}",
            f"path: {tmp_path / 'code' / 'gone'}",
        ),
        make_repo(tmp_path / "code", "alpha"),
    )
    assert refresh_all(load_manifest(manifest)).written == [state_file_path(repo.resolve())]
    path = state_file_path(repo)
    envelope = json.loads(path.read_text(encoding="utf-8"))
    assert envelope["works"][0]["last_updated"] == "2026-01-01"
    envelope["works"][0]["importance"] = 9  # an authored judgment
    path.write_text(json.dumps(envelope, indent=2) + "\n", encoding="utf-8")
    return manifest, repo


def _new_work(repo: Path) -> None:
    """A commit dated now that touches a file (an empty commit matches no
    pathspec, so it never moves `last_updated`)."""
    (repo / "notes.txt").write_text("new work\n", encoding="utf-8")
    _git(repo, "add", "notes.txt")
    _git(repo, "commit", "-m", "new work")


def _stamp(path: Path) -> tuple[bytes, int]:
    return path.read_bytes(), path.stat().st_mtime_ns


def test_once_without_refresh_never_touches_a_state_file(
    tmp_path: Path, refreshed_corpus: tuple[Path, Path]
) -> None:
    manifest, repo = refreshed_corpus
    _new_work(repo)
    before = _stamp(state_file_path(repo))
    args = ["watch", "--once", "--manifest", str(manifest), "--out", str(tmp_path / "out")]
    assert runner.invoke(app, args).exit_code == 0
    assert _stamp(state_file_path(repo)) == before
    status = json.loads((tmp_path / "out" / "status.json").read_text(encoding="utf-8"))
    assert status["works"][0]["last_updated"] == "2026-01-01"  # cold facts as persisted


def test_once_refresh_moves_cold_facts_and_keeps_judgments(
    tmp_path: Path, refreshed_corpus: tuple[Path, Path]
) -> None:
    manifest, repo = refreshed_corpus
    _new_work(repo)
    out = tmp_path / "out"
    args = ["watch", "--once", "--refresh", "--manifest", str(manifest), "--out", str(out)]
    result = runner.invoke(app, args)
    assert result.exit_code == 0, result.output
    assert "refreshed 1 state file(s)" in result.stderr

    today = date.today().isoformat()
    record = json.loads(state_file_path(repo).read_text(encoding="utf-8"))["works"][0]
    assert record["last_updated"] == today
    assert record["importance"] == 9  # the judgment survived the refresh
    status = json.loads((out / "status.json").read_text(encoding="utf-8"))
    assert status["works"][0]["last_updated"] == today
    assert not (tmp_path / "code" / "gone").exists()  # skipped, not raised

    # A second refresh with no source change writes nothing.
    before = _stamp(state_file_path(repo))
    second = runner.invoke(app, args)
    assert second.exit_code == 0
    assert "refreshed 0 state file(s)" in second.stderr
    assert _stamp(state_file_path(repo)) == before


def test_once_refresh_logs_a_corrupt_project_and_still_emits(
    tmp_path: Path, refreshed_corpus: tuple[Path, Path]
) -> None:
    manifest, repo = refreshed_corpus
    other = make_repo(tmp_path / "code", "beta")
    plain = tmp_path / "code" / "plain"
    plain.mkdir()
    write_manifest(manifest, f"path: {repo}", f"path: {other}", f"path: {plain}")
    state_file_path(other).write_text("{torn", encoding="utf-8")
    out = tmp_path / "out"
    args = ["watch", "--once", "--refresh", "--manifest", str(manifest), "--out", str(out)]
    result = runner.invoke(app, args)
    assert result.exit_code == 0, result.output
    assert f"refresh failed for {state_file_path(other.resolve())}" in result.stderr
    assert "refresh skipped 1 entr(ies) with no git repository" in result.stderr
    assert sorted(p.name for p in out.iterdir()) == _JSON_FILES


# ── the watch set and the hot-source rule ───────────────────────────────────


@pytest.fixture
def tree(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Four entries' worth of shapes under a root reached through
    KEISAKU_ROOT_MAP: `alpha` (a Kamae 6), `beta` (a declared contract
    file), `gamma` (a project with no ho-process/), and `delta` (named,
    never created)."""
    root = tmp_path / "code"
    monkeypatch.setenv("KEISAKU_ROOT_MAP", f"~/projects={root}")
    make_repo(root / "dev", "alpha")
    beta = make_repo(root / "dev", "beta", k6=False)
    (beta / "notes").mkdir()
    (beta / "notes" / "state.md").write_text(_K6.format(name="beta"), encoding="utf-8")
    make_repo(root / "dev", "gamma", k6=False)
    write_manifest(
        tmp_path / MANIFEST_FILENAME,
        "path: ~/projects/dev/alpha",
        "path: ~/projects/dev/beta\n    contract_path: notes/state.md",
        "path: ~/projects/dev/gamma",
        "path: ~/projects/dev/delta",
    )
    return root


def _resolve(tmp_path: Path) -> watch.WatchSet:
    manifest = tmp_path / MANIFEST_FILENAME
    return watch.resolve_watch_set(load_manifest(manifest), manifest)


def test_the_watch_set_holds_each_projects_folders_and_the_manifests(
    tmp_path: Path, tree: Path
) -> None:
    ws = _resolve(tmp_path)
    dev = (tree / "dev").resolve()
    assert ws.directories == {
        dev / "alpha" / "ho-process",
        dev / "alpha",
        dev / "beta" / "notes",
        dev / "beta",
        dev / "gamma",  # no ho-process/ yet: the project folder stands in
        tmp_path.resolve(),  # the manifest's folder
    }
    assert ws.skipped == [tree / "dev" / "delta"]
    assert ws.manifest == tmp_path.resolve() / MANIFEST_FILENAME
    assert ws.contract_files == {
        dev / "alpha" / "ho-process" / "kamae-6-alpha-state-memory.md",
        dev / "beta" / "notes" / "state.md",
    }
    assert ws.k6_dirs == {
        dev / name / folder
        for name in ("alpha", "gamma")
        for folder in ("ho-process", "ho-process-private")
    }
    assert ws.pending() == {
        dev / "alpha" / "ho-process-private",
        dev / "gamma" / "ho-process",
        dev / "gamma" / "ho-process-private",
    }
    assert ws.editorial_files == {
        dev / name / ".keisaku.json" for name in ("alpha", "beta", "gamma")
    }


def test_two_entries_in_one_project_share_one_folder(tmp_path: Path, tree: Path) -> None:
    alpha = Path("~/projects/dev/alpha")
    manifest = KeisakuManifest(projects=[ProjectEntry(path=alpha), ProjectEntry(path=alpha)])
    ws = watch.resolve_watch_set(manifest, tmp_path / MANIFEST_FILENAME)
    assert len(ws.directories) == 3  # alpha, its ho-process once, and the manifest's folder


def test_a_read_only_projects_state_file_is_not_watched(tmp_path: Path, tree: Path) -> None:
    entry = ProjectEntry(path=Path("~/projects/dev/alpha"), read_only=True)
    ws = watch.resolve_watch_set(KeisakuManifest(projects=[entry]), tmp_path / MANIFEST_FILENAME)
    alpha = (tree / "dev" / "alpha").resolve()
    assert ws.editorial_files == set()
    assert not watch.is_hot_source(alpha / ".keisaku.json", ws)
    assert watch.is_hot_source(alpha / "ho-process" / "kamae-6-alpha-state-memory.md", ws)


def test_a_missing_holder_falls_back_to_its_nearest_existing_ancestor(
    tmp_path: Path, tree: Path
) -> None:
    entry = ProjectEntry(path=Path("~/projects/dev/beta"), contract_path=Path("deep/er/state.md"))
    ws = watch.resolve_watch_set(KeisakuManifest(projects=[entry]), tmp_path / MANIFEST_FILENAME)
    beta = (tree / "dev" / "beta").resolve()
    assert beta in ws.directories
    assert watch.is_hot_source(beta / "deep", ws)  # its creation is news
    assert watch.is_hot_source(beta / "deep" / "er", ws)
    assert not watch.is_hot_source(beta / "README.md", ws)


@pytest.mark.parametrize(
    ("relative", "hot"),
    [
        ("dev/alpha/ho-process/kamae-6-alpha-state-memory.md", True),  # the existing Kamae 6
        ("dev/beta/notes/state.md", True),  # the declared contract file
        ("dev/alpha/ho-process/kamae-6-x-state-memory.md", True),  # a Kamae 6 appearing
        ("dev/alpha/ho-process-private", True),  # the private process folder appearing
        ("dev/alpha/ho-process-private/kamae-6-alpha-state-memory.md", True),
        ("dev/gamma/ho-process", True),  # a holder folder appearing
        ("dev/gamma/ho-process/kamae-6-gamma-state-memory.md", True),
        ("dev/alpha/ho-process/kamae-4-x-ho-overview.md", False),
        ("dev/alpha/ho-process", False),  # a watched folder's own event
        ("dev/beta/notes/other.md", False),
        ("dev/gamma/README.md", False),
        ("dev/alpha/.keisaku.json", True),
        ("dev/alpha/.keisaku.json.tmp", False),
        ("elsewhere/.keisaku.json", False),
        ("elsewhere/ho-process/kamae-6-x-state-memory.md", False),  # not a project's folder
        (
            "dev/alpha/ho-process/kamae-6-x-state-memory.sync-conflict-20261109-120000-ABCDEF.md",
            False,
        ),
        ("dev/alpha/ho-process/.kamae-6-x-state-memory.md.tmp", False),
        ("dev/beta/notes/.state.md.swp", False),
    ],
)
def test_the_hot_source_rule(tmp_path: Path, tree: Path, relative: str, hot: bool) -> None:
    ws = _resolve(tmp_path)
    assert watch.is_hot_source(tree / relative, ws) is hot


def test_the_manifest_itself_is_hot_and_its_neighbours_are_not(tmp_path: Path, tree: Path) -> None:
    ws = _resolve(tmp_path)
    assert watch.is_hot_source(tmp_path / MANIFEST_FILENAME, ws)
    assert not watch.is_hot_source(tmp_path / "README.md", ws)


def test_is_ignored_name() -> None:
    assert watch.is_ignored_name("kamae-6-x-state-memory.sync-conflict-20261109-1-AB.md")
    assert watch.is_ignored_name(".keisaku.yaml.tmp")
    assert not watch.is_ignored_name("kamae-6-x-state-memory.md")


def test_poll_snapshot_tracks_appearance_and_mtime(tmp_path: Path, tree: Path) -> None:
    ws = _resolve(tmp_path)
    dev = (tree / "dev").resolve()
    alpha_k6 = dev / "alpha" / "ho-process" / "kamae-6-alpha-state-memory.md"
    first = watch.poll_snapshot(ws)
    assert set(first) == {alpha_k6, dev / "beta" / "notes" / "state.md", ws.manifest}
    assert first[alpha_k6] == alpha_k6.stat().st_mtime_ns

    # A Kamae 6 appearing in a project that had no ho-process/ adds a key ...
    (dev / "gamma" / "ho-process").mkdir()
    gamma_k6 = dev / "gamma" / "ho-process" / "kamae-6-gamma-state-memory.md"
    gamma_k6.write_text(_K6.format(name="gamma"), encoding="utf-8")
    # ... a conflict copy beside it does not ...
    (gamma_k6.parent / "kamae-6-gamma-state-memory.sync-conflict-1-2-AB.md").write_text("x")
    # ... and neither does a state file until it exists, when it does.
    second = watch.poll_snapshot(ws)
    assert set(second) == {*first, gamma_k6}
    (dev / "alpha" / ".keisaku.json").write_text("{}", encoding="utf-8")
    assert dev / "alpha" / ".keisaku.json" in watch.poll_snapshot(ws)

    # A touch moves a value, and a declared file that is deleted drops out.
    os.utime(alpha_k6, ns=(1, first[alpha_k6] + 1_000_000_000))
    (dev / "beta" / "notes" / "state.md").unlink()
    third = watch.poll_snapshot(ws)
    assert third[alpha_k6] != first[alpha_k6]
    assert dev / "beta" / "notes" / "state.md" not in third


def test_resolving_again_follows_the_manifest(tmp_path: Path, tree: Path) -> None:
    before = _resolve(tmp_path)
    epsilon = make_repo(tree / "dev", "epsilon")
    write_manifest(
        tmp_path / MANIFEST_FILENAME, "path: ~/projects/dev/alpha", "path: ~/projects/dev/epsilon"
    )
    after = _resolve(tmp_path)
    assert epsilon.resolve() / "ho-process" in after.directories - before.directories
    assert (tree / "dev" / "beta").resolve() / "notes" in before.directories - after.directories
    assert after.skipped == []


def test_a_dotfile_contract_is_ignored_by_the_rule_and_the_poll(tmp_path: Path, tree: Path) -> None:
    # The ignore rule wins everywhere, a declared path included: one rule,
    # applied the same at event time and at snapshot time.
    beta = tree / "dev" / "beta"
    (beta / ".hidden-state.md").write_text("x", encoding="utf-8")
    entry = ProjectEntry(
        path=Path("~/projects/dev/beta"), contract_path=Path(".hidden-state.md"), read_only=True
    )
    ws = watch.resolve_watch_set(KeisakuManifest(projects=[entry]), tmp_path / MANIFEST_FILENAME)
    assert not watch.is_hot_source(beta / ".hidden-state.md", ws)
    assert set(watch.poll_snapshot(ws)) == {ws.manifest}


def test_a_watched_root_event_counts_once_its_missing_holder_appears(
    tmp_path: Path, tree: Path
) -> None:
    # On macOS the event backend reports only the project folder as modified
    # when ho-process/ is created under a non-recursive watch on it; that
    # event must count then, and not before.
    ws = _resolve(tmp_path)
    gamma = (tree / "dev" / "gamma").resolve()
    alpha = (tree / "dev" / "alpha").resolve()
    assert not watch.is_hot_source(gamma, ws)
    (gamma / "ho-process").mkdir()
    assert watch.is_hot_source(gamma, ws)
    assert not watch.is_hot_source(alpha / "ho-process", ws)  # watched, no pending holder
    assert not watch.is_hot_source(alpha, ws)  # its private process folder is still absent


# ── the loop: debounce, sources, signals ────────────────────────────────────


def test_debouncer_fires_once_after_quiet_and_never_without_dirty() -> None:
    now = [0.0]
    debouncer = watch.Debouncer(1.0, lambda: now[0])
    assert not debouncer.dirty and not debouncer.due()
    assert debouncer.wait(5.0) == 5.0
    debouncer.touch()
    now[0] = 0.6
    debouncer.touch()  # reset: the window restarts at the latest event
    now[0] = 1.5
    assert debouncer.dirty and not debouncer.due()
    assert debouncer.wait(5.0) == pytest.approx(0.1)
    now[0] = 1.6
    assert debouncer.due()
    assert not debouncer.due() and not debouncer.dirty  # fired once, cleared


class FakeTime:
    """A virtual clock the loop sleeps on: `sleep` advances it, runs the
    actions scripted for the moments it passes, and sets `stop` at the
    horizon. The loop runs in microseconds of real time."""

    def __init__(self, horizon: float) -> None:
        self.now = 0.0
        self.horizon = horizon
        self.stop = threading.Event()
        self._script: list[tuple[float, Callable[[], object]]] = []

    def at(self, moment: float, action: Callable[[], object]) -> None:
        self._script.append((moment, action))

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += max(seconds, 1e-3)
        ready = [item for item in self._script if item[0] <= self.now]
        self._script = [item for item in self._script if item[0] > self.now]
        for _, action in sorted(ready, key=lambda item: item[0]):
            action()
        if self.now >= self.horizon:
            self.stop.set()


_CURRENT_TIME: list[FakeTime] = []


@pytest.fixture
def counted(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Patch `watch.regenerate` to record the virtual moment of each call,
    then run the real one."""
    calls: list[float] = []
    real = watch.regenerate

    def counting(*args: object, **kwargs: object) -> watch.Regeneration:
        calls.append(_CURRENT_TIME[0].now if _CURRENT_TIME else -1.0)
        return real(*args, **kwargs)  # type: ignore[arg-type]  # a pass-through of regenerate's own arguments

    monkeypatch.setattr(watch, "regenerate", counting)
    return calls


def _run(
    manifest: Path,
    out: Path,
    ft: FakeTime,
    *,
    after: str | None = None,
    debounce: float = 0.2,
    source: watch.ChangeSource | None = None,
    refresh: bool = False,
) -> None:
    _CURRENT_TIME[:] = [ft]
    watch.run_watch(
        manifest,
        out,
        after=after,
        timeout=5.0,
        debounce=debounce,
        poll=0.05,
        refresh=refresh,
        stop=ft.stop,
        clock=ft.clock,
        sleep=ft.sleep,
        source=source,
    )


def _touch(path: Path, at_ns: int) -> Callable[[], None]:
    def action() -> None:
        os.utime(path, ns=(at_ns, at_ns))

    return action


def _k6(repo: Path) -> Path:
    return repo / "ho-process" / f"kamae-6-{repo.name}-state-memory.md"


_BASE_NS = 1_700_000_000 * 10**9


def test_startup_regenerates_once_before_any_change(
    tmp_path: Path, corpus: tuple[Path, Path], counted: list[float]
) -> None:
    out = tmp_path / "out"
    _run(corpus[0], out, FakeTime(horizon=1.0))
    assert counted == [0.0]
    assert sorted(p.name for p in out.iterdir()) == _JSON_FILES
    assert json.loads((out / "status.json").read_text(encoding="utf-8"))["generated_at"]


def test_one_edit_triggers_exactly_one_regeneration_after_the_window(
    tmp_path: Path, corpus: tuple[Path, Path], counted: list[float]
) -> None:
    ft = FakeTime(horizon=3.0)
    ft.at(1.0, _touch(_k6(corpus[1]), _BASE_NS))
    _run(corpus[0], tmp_path / "out", ft)
    assert len(counted) == 2
    assert 1.2 <= counted[1] <= 1.2 + 1.0  # within the debounce plus a second of the edit


def test_a_manifest_edit_triggers_a_regeneration(
    tmp_path: Path, corpus: tuple[Path, Path], counted: list[float]
) -> None:
    manifest, repo = corpus
    beta = make_repo(tmp_path / "code", "beta")
    out = tmp_path / "out"
    ft = FakeTime(horizon=3.0)
    ft.at(1.0, lambda: write_manifest(manifest, f"path: {repo}", f"path: {beta}"))
    _run(manifest, out, ft)
    assert len(counted) == 2
    status = json.loads((out / "status.json").read_text(encoding="utf-8"))
    assert [row["id"] for row in status["works"]] == ["alpha", "beta"]


def test_a_burst_inside_the_window_coalesces_to_one(
    tmp_path: Path, corpus: tuple[Path, Path], counted: list[float]
) -> None:
    ft = FakeTime(horizon=3.0)
    for n in range(5):
        ft.at(1.0 + n * 0.1, _touch(_k6(corpus[1]), _BASE_NS + n * 10**9))
    _run(corpus[0], tmp_path / "out", ft)
    assert len(counted) == 2
    assert counted[1] >= 1.4 + 0.2  # after the last event settled


def test_an_edit_during_a_regeneration_is_served_by_exactly_one_more(
    tmp_path: Path, corpus: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[float] = []
    real = watch.regenerate
    k6 = _k6(corpus[1])
    ft = FakeTime(horizon=4.0)

    def editing(*args: object, **kwargs: object) -> watch.Regeneration:
        calls.append(ft.now)
        if len(calls) == 2:  # an edit lands while this regeneration runs
            os.utime(k6, ns=(_BASE_NS + 5 * 10**9,) * 2)
        return real(*args, **kwargs)  # type: ignore[arg-type]  # a pass-through of regenerate's own arguments

    monkeypatch.setattr(watch, "regenerate", editing)
    ft.at(1.0, _touch(k6, _BASE_NS))
    _run(corpus[0], tmp_path / "out", ft)
    assert len(calls) == 3


def test_a_conflict_sibling_triggers_nothing(
    tmp_path: Path, corpus: tuple[Path, Path], counted: list[float]
) -> None:
    conflict = _k6(corpus[1]).with_name(
        "kamae-6-alpha-state-memory.sync-conflict-20261109-000000-TEST.md"
    )
    ft = FakeTime(horizon=1.0 + 2 * 0.2 + 0.5)
    ft.at(1.0, lambda: conflict.write_text("someone else's copy", encoding="utf-8"))
    _run(corpus[0], tmp_path / "out", ft)
    assert counted == [0.0]


def test_a_raising_regeneration_is_logged_and_the_loop_continues(
    tmp_path: Path,
    corpus: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    logs: pytest.CaptureFixture[str],
) -> None:
    calls: list[int] = []
    real = watch.regenerate

    def flaky(*args: object, **kwargs: object) -> watch.Regeneration:
        calls.append(len(calls))
        if len(calls) == 2:
            raise RuntimeError("disk full")
        return real(*args, **kwargs)  # type: ignore[arg-type]  # a pass-through of regenerate's own arguments

    monkeypatch.setattr(watch, "regenerate", flaky)
    k6 = _k6(corpus[1])
    ft = FakeTime(horizon=3.0)
    ft.at(1.0, _touch(k6, _BASE_NS))
    ft.at(2.0, _touch(k6, _BASE_NS + 10**9))
    _run(corpus[0], tmp_path / "out", ft)
    assert len(calls) == 3  # startup, the raise, the next edit
    err = logs.readouterr().err
    assert "regeneration failed" in err and "RuntimeError: disk full" in err


def test_a_failing_command_leaves_the_loop_running_and_the_files_whole(
    tmp_path: Path, corpus: tuple[Path, Path], counted: list[float]
) -> None:
    k6, out = _k6(corpus[1]), tmp_path / "out"
    ft = FakeTime(horizon=3.0)
    ft.at(1.0, _touch(k6, _BASE_NS))
    ft.at(2.0, _touch(k6, _BASE_NS + 10**9))
    _run(corpus[0], out, ft, after="exit 3")
    assert len(counted) == 3
    assert sorted(p.name for p in out.iterdir()) == _JSON_FILES
    json.loads((out / "status.json").read_text(encoding="utf-8"))


def test_a_broken_manifest_keeps_the_prior_set_until_a_valid_save(
    tmp_path: Path,
    corpus: tuple[Path, Path],
    counted: list[float],
    logs: pytest.CaptureFixture[str],
) -> None:
    manifest, repo = corpus
    beta = make_repo(tmp_path / "code", "beta")
    source = watch.PollSource(
        watch.resolve_watch_set(load_manifest(manifest), manifest), 0.05, lambda: ft.now
    )
    prior = source.watch_set
    ft = FakeTime(horizon=3.0)
    ft.at(1.0, lambda: manifest.write_text("projects: [unclosed\n", encoding="utf-8"))
    ft.at(
        2.0,
        lambda: write_manifest(manifest, f"path: {repo}", f"path: {beta}", "path: /nowhere/gone"),
    )
    _run(manifest, tmp_path / "out", ft, source=source)

    err = logs.readouterr().err
    assert "manifest failed to load; keeping the previous watch set" in err
    assert len(counted) == 2  # startup, then the valid save; the broken one skipped
    assert counted[1] >= 2.0
    assert beta.resolve() / "ho-process" in source.watch_set.directories
    assert source.watch_set.directories > prior.directories
    assert "watch set re-resolved" in err and "root missing /nowhere/gone" in err


def test_setting_stop_ends_the_loop_within_one_poll_interval(
    tmp_path: Path, corpus: tuple[Path, Path], logs: pytest.CaptureFixture[str]
) -> None:
    ft = FakeTime(horizon=100.0)
    ft.at(1.0, ft.stop.set)
    _run(corpus[0], tmp_path / "out", ft)
    assert ft.now <= 1.0 + 0.05 + 1e-6
    assert "watch: stopped" in logs.readouterr().err


def test_a_stop_during_the_command_waits_for_it(tmp_path: Path, corpus: tuple[Path, Path]) -> None:
    marker = tmp_path / "pushed"
    ft = FakeTime(horizon=100.0)
    # The stop lands (in real time) while the startup command is still running.
    timer = threading.Timer(0.05, ft.stop.set)
    timer.start()
    _run(corpus[0], tmp_path / "out", ft, after=f"sleep 0.2; touch {marker}")
    timer.join()
    assert marker.exists()  # the command finished; it was not cut off
    assert ft.now == 0.0  # and nothing else ran after the stop


def test_configuration_errors_raise_before_the_first_regeneration(
    tmp_path: Path, corpus: tuple[Path, Path], counted: list[float]
) -> None:
    ft = FakeTime(horizon=1.0)
    with pytest.raises(watch.WatchConfigError, match="manifest not found"):
        _run(tmp_path / "absent.yaml", tmp_path / "out", ft)
    blocker = tmp_path / "a-file"
    blocker.write_text("not a directory", encoding="utf-8")
    with pytest.raises(watch.WatchConfigError):
        _run(corpus[0], blocker / "out", ft)
    assert counted == []


def test_without_an_injected_source_the_mode_picks_the_mechanism(
    tmp_path: Path, corpus: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    picked: list[str] = []

    class Spy:
        def __init__(self, *_args: object) -> None:
            picked.append(type(self).__name__)

        def start(self) -> None: ...
        def stop(self) -> None: ...
        def drain(self) -> bool:
            return False

        def retarget(self, watch_set: watch.WatchSet) -> None: ...

    class PollSource(Spy): ...

    class WatchdogSource(Spy): ...

    monkeypatch.setattr(watch, "PollSource", PollSource)
    monkeypatch.setattr(watch, "WatchdogSource", WatchdogSource)
    stop = threading.Event()
    stop.set()
    for poll in (0.5, None):
        watch.run_watch(
            corpus[0],
            tmp_path / "out",
            after=None,
            timeout=1.0,
            debounce=0.1,
            poll=poll,
            refresh=False,
            stop=stop,
        )
    assert picked == ["PollSource", "WatchdogSource"]


def test_a_missing_root_is_logged_once_across_resolutions(
    tmp_path: Path,
    corpus: tuple[Path, Path],
    counted: list[float],
    logs: pytest.CaptureFixture[str],
) -> None:
    manifest, repo = corpus
    write_manifest(manifest, f"path: {repo}", "path: /nowhere/gone")
    ft = FakeTime(horizon=3.0)
    ft.at(1.0, _touch(_k6(repo), _BASE_NS))
    _run(manifest, tmp_path / "out", ft)
    assert len(counted) == 2  # the edit resolved the set again and regenerated
    assert logs.readouterr().err.count("root missing /nowhere/gone") == 1


def test_an_unreadable_manifest_keeps_the_prior_set(
    tmp_path: Path,
    corpus: tuple[Path, Path],
    counted: list[float],
    logs: pytest.CaptureFixture[str],
) -> None:
    manifest, repo = corpus

    def lock() -> None:
        write_manifest(manifest, f"path: {repo}", "path: /nowhere/else")  # moves the mtime
        manifest.chmod(0o000)

    ft = FakeTime(horizon=2.0)
    ft.at(1.0, lock)
    try:
        _run(manifest, tmp_path / "out", ft)
    finally:
        manifest.chmod(0o644)
    assert counted == [0.0]  # the watch lived; the regeneration was skipped
    assert "manifest failed to load; keeping the previous watch set" in logs.readouterr().err


def test_an_emptied_manifest_after_a_populated_one_is_refused(
    tmp_path: Path,
    corpus: tuple[Path, Path],
    counted: list[float],
    logs: pytest.CaptureFixture[str],
) -> None:
    manifest, repo = corpus
    out = tmp_path / "out"
    ft = FakeTime(horizon=3.0)
    ft.at(1.0, lambda: manifest.write_bytes(b""))  # a zero-byte save
    ft.at(2.0, lambda: write_manifest(manifest, f"path: {repo}"))
    _run(manifest, out, ft)
    assert len(counted) == 2  # startup and the restored save; never the empty one
    assert "manifest has no project entries (was 1)" in logs.readouterr().err
    assert len(json.loads((out / "status.json").read_text(encoding="utf-8"))["works"]) == 1


def test_stopping_the_last_registration_retargets_and_regenerates(
    tmp_path: Path,
    corpus: tuple[Path, Path],
    counted: list[float],
) -> None:
    manifest, repo = corpus
    out = tmp_path / "out"
    ft = FakeTime(horizon=3.0)

    def stop_last() -> None:
        revision = hashlib.sha256(manifest.read_bytes()).hexdigest()
        stop_tracking(manifest, "alpha", revision, str(repo))

    ft.at(1.0, stop_last)
    ft.at(2.0, lambda: _k6(repo).touch())
    _run(manifest, out, ft)
    assert len(counted) == 2  # startup and the removal; the old Kamae 6 is no longer watched
    assert json.loads((out / "status.json").read_text())["works"] == []


def test_poll_refresh_ignores_its_own_write_but_sees_the_next_judgment(
    tmp_path: Path, corpus: tuple[Path, Path], counted: list[float]
) -> None:
    manifest, _ = corpus
    out = tmp_path / "out"
    ft = FakeTime(horizon=3.0)
    ft.at(1.0, lambda: write_editorial(load_manifest(manifest), "alpha", "visibility", "public"))
    _run(manifest, out, ft, refresh=True)
    assert len(counted) == 2  # startup wrote alpha's state file; then the judgment changed it
    assert [w["id"] for w in json.loads((out / "public.json").read_text())["works"]] == ["alpha"]


# ── the watchdog source ─────────────────────────────────────────────────────


def test_the_handler_reads_both_ends_of_a_move_and_ignores_reads(
    tmp_path: Path, corpus: tuple[Path, Path]
) -> None:
    from watchdog.events import FileMovedEvent, FileOpenedEvent

    ws = watch.resolve_watch_set(load_manifest(corpus[0]), corpus[0])
    source = watch.WatchdogSource(ws)
    handler = watch._Handler(source)
    k6 = str(_k6(corpus[1]))
    handler.on_any_event(FileOpenedEvent(k6))  # a read is not a change
    assert not source.drain()
    handler.on_any_event(FileMovedEvent(k6 + ".tmp", k6))  # write-then-rename
    assert source.drain() and not source.drain()
    handler.on_any_event(FileMovedEvent(k6 + ".tmp", str(tmp_path / "elsewhere.md")))
    assert not source.drain()


def test_event_source_ignores_only_the_state_version_its_own_refresh_wrote(
    tmp_path: Path, corpus: tuple[Path, Path]
) -> None:
    manifest, repo = corpus
    ws = watch.resolve_watch_set(load_manifest(manifest), manifest)
    source = watch.WatchdogSource(ws)
    state = state_file_path(repo.resolve())
    result = watch.regenerate(manifest, tmp_path / "out", None, 1.0, refresh=True)
    source.consider(state)  # the writer's rename, seen before the loop had its result
    source.accept_refresh(result.refreshed_mtimes)
    assert not source.drain()
    source.consider(state)  # a late attribute change from the same write
    assert not source.drain()
    os.utime(state, ns=(_BASE_NS, _BASE_NS))
    source.consider(state)  # an outside save, even while the emit or its command ran
    assert source.drain()


class _StubObserver:
    """Stands in for watchdog's observer: records schedules, can be told to fail."""

    def __init__(self) -> None:
        self.scheduled: list[str] = []
        self.fail_schedule: set[str] = set()
        self.fail_unschedule = False

    def schedule(self, _handler: object, path: str, *, recursive: bool) -> str:
        assert recursive is False
        if path in self.fail_schedule:
            raise OSError("vanished")
        self.scheduled.append(path)
        return path

    def unschedule(self, watch_: str) -> None:
        if self.fail_unschedule:
            raise KeyError(watch_)
        self.scheduled.remove(watch_)

    def start(self) -> None: ...
    def stop(self) -> None: ...
    def join(self, timeout: float) -> None: ...


def test_retarget_schedules_new_folders_and_drops_old_ones(
    tmp_path: Path, logs: pytest.CaptureFixture[str]
) -> None:
    a, b, c = (tmp_path / name for name in "abc")
    for d in (a, b, c):
        d.mkdir()
    stub = _StubObserver()
    ws = watch.WatchSet({a, b}, set(), set(), tmp_path / MANIFEST_FILENAME)
    source = watch.WatchdogSource(ws, observer=stub)  # type: ignore[arg-type]  # a duck-typed stand-in
    source.start()
    assert sorted(stub.scheduled) == [str(a), str(b)]

    stub.fail_schedule = {str(c)}
    source.retarget(watch.WatchSet({b, c}, set(), set(), tmp_path / MANIFEST_FILENAME))
    assert stub.scheduled == [str(b)]  # a dropped; c failed and was logged
    assert "cannot watch" in logs.readouterr().err

    stub.fail_unschedule = True
    source.retarget(watch.WatchSet(set(), set(), set(), tmp_path / MANIFEST_FILENAME))
    assert "could not unwatch" in logs.readouterr().err
    source.stop()


def test_real_filesystem_events_flag_a_k6_and_ignore_a_conflict_copy(
    tmp_path: Path, corpus: tuple[Path, Path]
) -> None:
    """The one integration test on the native event backend."""
    from loguru import logger

    seen: list[str] = []
    arrived = threading.Condition()

    def sink(message: object) -> None:
        with arrived:
            seen.append(str(message))
            arrived.notify_all()

    sink_id = logger.add(sink, level="DEBUG", format="{message}")
    ws = watch.resolve_watch_set(load_manifest(corpus[0]), corpus[0])
    source = watch.WatchdogSource(ws)

    def wait_for(fragment: str) -> bool:
        with arrived:
            return arrived.wait_for(lambda: any(fragment in line for line in seen), timeout=2.0)

    k6 = _k6(corpus[1])
    try:
        source.start()
        # Prove the stream is live: write the Kamae 6 until its change arrives.
        k6.write_text(_K6.format(name="alpha") + "\nedit one\n", encoding="utf-8")
        assert wait_for(f"change {k6.resolve()}")
        assert source.drain()

        conflict = k6.with_name("kamae-6-alpha-state-memory.sync-conflict-20261116-1-T.md")
        conflict.write_text("a copy nobody chose", encoding="utf-8")
        assert wait_for("ignored conflict file")  # delivered ...
        # ... and rejected: no change line ever names it. (drain() is not the
        # probe: the backend can deliver a late second event for the edit.)
        assert not any("change" in line and "sync-conflict" in line for line in seen)
    finally:
        source.stop()
        logger.remove(sink_id)


@pytest.mark.skipif(sys.platform != "darwin", reason="the FSEvents backend is macOS-only")
def test_real_fsevents_discover_a_ho_process_that_appears_later(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A project with no ho-process/ at startup, the real watchdog source,
    and the real loop on the real clock."""
    repo = make_repo(tmp_path / "code", "late", k6=False)
    manifest = write_manifest(tmp_path / MANIFEST_FILENAME, f"path: {repo}")
    calls: list[float] = []
    arrived = threading.Condition()
    real = watch.regenerate

    def counting(*args: object, **kwargs: object) -> watch.Regeneration:
        result = real(*args, **kwargs)  # type: ignore[arg-type]  # a pass-through of regenerate's own arguments
        with arrived:
            calls.append(time.monotonic())
            arrived.notify_all()
        return result

    monkeypatch.setattr(watch, "regenerate", counting)
    monkeypatch.setattr(watch, "IDLE_TICK", 0.05)
    stop = threading.Event()
    loop = threading.Thread(
        target=watch.run_watch,
        args=(manifest, tmp_path / "out"),
        kwargs={
            "after": None,
            "timeout": 5.0,
            "debounce": 0.2,
            "poll": None,
            "refresh": False,
            "stop": stop,
        },
    )

    def wait_for(n: int) -> bool:
        with arrived:
            return arrived.wait_for(lambda: len(calls) >= n, timeout=5.0)

    loop.start()
    try:
        assert wait_for(1)  # startup
        # The backend may replay the fixture's own fresh writes (the manifest
        # is hot) once the stream opens; let that settle and count from there.
        time.sleep(0.6)
        base = len(calls)
        created = time.monotonic()
        (repo / "ho-process").mkdir()
        _k6(repo).write_text(_K6.format(name="late"), encoding="utf-8")
        assert wait_for(base + 1), "ho-process/ and its Kamae 6 appearing were never seen"
        discovered = calls[base] - created
        time.sleep(0.4)  # let any trailing event for the Kamae 6 write coalesce
        base = len(calls)
        edited = time.monotonic()
        _k6(repo).write_text(_K6.format(name="late") + "\nedit\n", encoding="utf-8")
        assert wait_for(base + 1), "an edit to the newly watched Kamae 6 was missed"
        followed = calls[base] - edited
    finally:
        stop.set()
        loop.join(timeout=5.0)
    assert not loop.is_alive()
    assert discovered > 0 and followed > 0  # each regeneration followed its own change


# ── the command line: signals and configuration errors ──────────────────────


def test_the_command_installs_stop_handlers_and_restores_them(
    tmp_path: Path, corpus: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: dict[str, object] = {}
    before = signal.getsignal(signal.SIGTERM)

    def fake_run_watch(*_args: object, **kwargs: object) -> None:
        stop = kwargs["stop"]
        assert isinstance(stop, watch.StopRequest)
        handler = signal.getsignal(signal.SIGTERM)
        assert handler == stop.handle and signal.getsignal(signal.SIGINT) == handler
        assert callable(handler)
        handler(signal.SIGTERM, None)  # what a service manager's stop delivers
        seen.update(kwargs, stopped=stop.is_set())

    monkeypatch.setattr(watch, "run_watch", fake_run_watch)
    args = ["watch", "--manifest", str(corpus[0]), "--out", str(tmp_path / "out")]
    result = runner.invoke(app, [*args, "--poll", "0.5", "--debounce", "1", "--after", "true"])
    assert result.exit_code == 0, result.output
    assert seen["stopped"] is True
    stop = seen["stop"]
    assert isinstance(stop, watch.StopRequest)
    stop.request()  # closed with the command: a late request writes nothing and raises nothing
    assert seen["poll"] == 0.5 and seen["debounce"] == 1.0 and seen["after"] == "true"
    assert seen["timeout"] == 120.0 and seen["refresh"] is False
    assert signal.getsignal(signal.SIGTERM) is before


def test_the_command_exits_one_on_a_configuration_error(tmp_path: Path) -> None:
    result = runner.invoke(app, ["watch", "--manifest", str(tmp_path / "absent.yaml")])
    assert result.exit_code == 1
    assert "manifest not found" in result.stderr


# ── the stop request: what a signal handler may do ──────────────────────────


def test_a_stop_request_ends_a_wait_and_stays_requested() -> None:
    with watch.StopRequest() as stop:
        started = time.monotonic()
        assert stop.wait(0.05) is False and not stop.is_set()  # nothing asked: a full sleep
        assert time.monotonic() - started >= 0.04
        stop.request()
        assert stop.is_set()
        started = time.monotonic()
        assert stop.wait(5.0) is True and stop.wait(None) is True  # at once, every time
        assert time.monotonic() - started < 1.0


def test_a_request_from_another_thread_wakes_an_unbounded_wait() -> None:
    with watch.StopRequest() as stop:
        timer = threading.Timer(0.05, stop.request)
        timer.start()
        started = time.monotonic()
        assert stop.wait(None) is True
        timer.join()
        assert time.monotonic() - started < 2.0


def test_a_request_never_blocks_on_a_full_pipe_or_fails_after_close() -> None:
    stop = watch.StopRequest()
    for _ in range(100_000):  # far past any pipe's buffer: each write past it is dropped
        stop.request()
    assert stop.wait(None) is True
    stop.close()
    stop.close()  # twice is harmless
    stop.request()  # after close: the flag only, no write to a closed descriptor
    assert stop.is_set() and stop.wait(None) is True


def test_a_signal_during_the_wait_ends_it(monkeypatch: pytest.MonkeyPatch) -> None:
    """A real signal delivered while the main thread sleeps in the wait."""
    with watch.StopRequest() as stop:
        previous = signal.signal(signal.SIGUSR1, stop.handle)
        try:
            timer = threading.Timer(0.1, os.kill, (os.getpid(), signal.SIGUSR1))
            timer.start()
            started = time.monotonic()
            assert stop.wait(5.0) is True
            timer.join()
        finally:
            signal.signal(signal.SIGUSR1, previous)
        assert time.monotonic() - started < 4.0


# A child process that delivers SIGTERM at each line, one line per probe, of a
# wait on a stop object whose handler is installed: the first probe signals on
# the wait's first line, the second on its second, and so on through every
# line the wait and what it calls run, until a probe's wait ends before its
# line comes. A handler that takes a lock the interrupted wait holds never
# returns, and the child never finishes. `signal.raise_signal` runs the
# handler before it returns, so the signal lands exactly on the traced line.
_SIGNAL_SWEEP = """
import signal, sys, threading
from keisaku.watch import StopRequest

def make(kind):
    if kind == "request":
        stop = StopRequest()
        return stop, stop.handle
    stop = threading.Event()  # a handler that sets an Event, for the control
    return stop, lambda _signum, _frame: stop.set()

def probe(kind, n):
    stop, handler = make(kind)
    signal.signal(signal.SIGTERM, handler)
    lines = 0

    def tracer(frame, event, arg):
        nonlocal lines
        if event == "line":
            lines += 1
            if lines == n:
                signal.raise_signal(signal.SIGTERM)
        return tracer

    sys.settrace(tracer)
    try:
        seen = stop.wait(0.05)
    finally:
        sys.settrace(None)
    return lines >= n, seen

kind, n = sys.argv[1], 1
while True:
    print(f"probe {n}", flush=True)
    fired, seen = probe(kind, n)
    if not fired:
        break
    if not seen:
        print(f"missed {n}", flush=True)
        sys.exit(2)
    n += 1
print(f"swept {n - 1}", flush=True)
"""


def _sweep(kind: str, timeout: float) -> tuple[str, bool]:
    """Run the sweep; its output and whether it finished within `timeout`."""
    proc = subprocess.Popen(
        [sys.executable, "-c", _SIGNAL_SWEEP, kind], stdout=subprocess.PIPE, text=True
    )
    try:
        out, _ = proc.communicate(timeout=timeout)
        return out, proc.returncode == 0
    except subprocess.TimeoutExpired:
        proc.kill()
        out, _ = proc.communicate()
        return out, False
    finally:
        _reap(proc)


def test_a_signal_on_any_line_of_the_wait_is_seen_and_never_wedges() -> None:
    out, finished = _sweep("request", timeout=60.0)
    assert finished, out
    swept = int(out.strip().splitlines()[-1].removeprefix("swept "))
    assert swept >= 3, out  # the check, the descriptor test, and the select itself


def test_the_sweep_catches_a_handler_that_takes_the_waits_lock() -> None:
    """The control: the same sweep over an Event set from its handler, the
    shape that wedged a real watch. It must hang, and is killed."""
    out, finished = _sweep("event", timeout=3.0)
    assert not finished, out
    assert out.startswith("probe 1") and "swept" not in out and "missed" not in out, out


def _reap(proc: "subprocess.Popen[str]") -> None:
    """Kill a child still running and wait for it, so a failing test never
    leaves a watch behind. SIGKILL: a wedged process ignores SIGTERM."""
    if proc.poll() is None:
        proc.kill()
    proc.communicate()


def test_sigterm_to_a_real_watch_exits_zero(tmp_path: Path, corpus: tuple[Path, Path]) -> None:
    """The one real-signal test of the loop: a `keisaku watch --poll 0.2`
    subprocess."""
    out = tmp_path / "out"
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "keisaku.cli",
            "watch",
            "--poll",
            "0.2",
            "--manifest",
            str(corpus[0]),
            "--out",
            str(out),
        ],
        stderr=subprocess.PIPE,
        text=True,
    )
    guard = threading.Timer(20.0, proc.kill)  # never hang the suite
    guard.start()
    lines: list[str] = []
    try:
        assert proc.stderr is not None
        for line in proc.stderr:  # blocks on the watch's own output, no sleeps
            lines.append(line)
            if "watch: regenerated" in line:
                break
        proc.send_signal(signal.SIGTERM)
        _, rest = proc.communicate(timeout=15.0)
    finally:
        guard.cancel()
        _reap(proc)
    assert proc.returncode == 0, "".join(lines) + rest
    assert "watch: stopped" in rest
    assert sorted(p.name for p in out.iterdir()) == _JSON_FILES


def test_run_after_abort_skips_an_unstarted_command_and_kills_a_running_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, logs: pytest.CaptureFixture[str]
) -> None:
    abort = threading.Event()
    abort.set()

    def no_spawn(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("an aborted command must not start")

    with monkeypatch.context() as patched:
        patched.setattr(watch, "_spawn", no_spawn)
        assert watch.run_after("true", {}, 5.0, abort) == watch.ABORTED_CODE
    assert "not started" in logs.readouterr().err

    abort.clear()
    marker = tmp_path / "survived"
    timer = threading.Timer(0.1, abort.set)
    timer.start()
    started = time.perf_counter()
    code = watch.run_after(f"sleep 0.4; touch {marker}", dict(os.environ), 5.0, abort)
    timer.join()
    assert code == watch.ABORTED_CODE and time.perf_counter() - started < 0.4
    assert "after-command killed" in logs.readouterr().err
    assert watch.run_after("exit 5", dict(os.environ), 5.0, threading.Event()) == 5
    assert watch.run_after("sleep 5", dict(os.environ), 0.1, threading.Event()) == 124
    time.sleep(0.4)  # the killed shell would have touched the marker by now
    assert not marker.exists()


def test_sigterm_during_once_kills_the_command_and_exits_one(
    tmp_path: Path, corpus: tuple[Path, Path]
) -> None:
    """SIGTERM to `watch --once` while its command runs leaves no orphan."""
    started, pidfile = tmp_path / "started", tmp_path / "pgid"
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "keisaku.cli",
            "watch",
            "--once",
            "--manifest",
            str(corpus[0]),
            "--out",
            str(tmp_path / "out"),
            "--after",
            f"echo $$ > {pidfile}; touch {started}; sleep 30",
        ],
        stderr=subprocess.PIPE,
        text=True,
    )
    guard = threading.Timer(20.0, proc.kill)
    guard.start()
    try:
        assert proc.stderr is not None
        for line in proc.stderr:  # the command starts right after this line
            if "watch: regenerated" in line:
                break
        while not started.exists():  # bounded by the guard; tens of milliseconds
            threading.Event().wait(0.01)
        proc.send_signal(signal.SIGTERM)
        _, rest = proc.communicate(timeout=15.0)
    finally:
        guard.cancel()
        _reap(proc)
    assert proc.returncode == 1, rest
    assert "after-command killed" in rest
    pgid = int(pidfile.read_text(encoding="utf-8"))
    with pytest.raises(ProcessLookupError):
        for _ in range(100):  # the killed group is reaped within moments
            os.killpg(pgid, 0)
            threading.Event().wait(0.01)


# ── the contract document agrees with the command ───────────────────────────

_DOC = Path(__file__).resolve().parents[1] / "docs" / "watch.md"


def _doc_flag_rows() -> dict[str, str]:
    """`docs/watch.md`'s flag table: each flag and its Default cell."""
    rows: dict[str, str] = {}
    for line in _DOC.read_text(encoding="utf-8").splitlines():
        if line.startswith("| `--"):
            cells = [cell.strip() for cell in line.strip("|").split("|")]
            rows[cells[0].strip("`")] = cells[1]
    return rows


def test_the_doc_names_every_flag_with_the_commands_default() -> None:
    import typer.main
    from typer.core import TyperGroup, TyperOption

    # typer carries its own click; its command classes are the surface to read.
    group = typer.main.get_command(app)
    assert isinstance(group, TyperGroup)
    command = group.commands["watch"]
    rows = _doc_flag_rows()
    options = [p for p in command.params if isinstance(p, TyperOption)]
    assert {p.opts[0] for p in options} == set(rows)  # no flag missing, none invented
    for param in options:
        cell = rows[param.opts[0]]
        if param.is_flag:
            assert param.default is False and cell == "off", param.opts[0]
        elif isinstance(param.default, float):
            assert float(cell) == param.default, param.opts[0]
        else:
            assert param.default is None, param.opts[0]  # documented in words


def test_the_doc_carries_every_variable_exit_code_and_ignore_rule() -> None:
    doc = _DOC.read_text(encoding="utf-8")
    for needle in (
        AFTER_ENV,
        watch.LOG_LEVEL_ENV,
        watch.STATUS_PATH_ENV,
        watch.AGGREGATE_DIR_ENV,
        watch.GENERATED_AT_ENV,
        "KEISAKU_ROOT_MAP",
        watch.CONFLICT_MARK,
        watch.K6_PATTERN,
        "ho-process-private",
        "dotfile",
        f"exit code {watch.TIMEOUT_CODE}",
        f"({watch.SPAWN_FAILED_CODE})",
        f"({watch.ABORTED_CODE})",
        "| 0 |",
        "| 1 |",
        "SIGTERM",
        "SIGINT",
        "`watch: stopped`",
        "/bin/sh -c",
        "uv sync --extra watch",
    ):
        assert needle in doc, needle
