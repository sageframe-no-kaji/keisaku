"""Nothing under a read-only project's folder is created, changed or
removed by any command, on success or on failure.

The protected project holds a git repository, a Kamae 6, and a state file
someone planted by hand. Every command that can write is pointed at it in
every way it accepts (its id, its folder, an output folder inside it, a
manifest inside it), and the whole tree, folders included, is compared
before and after. The long-running watch is run as its own process.
"""

import os
import signal
import subprocess
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from conftest import make_project, write_state
from keisaku.cli import app


def tree(root: Path) -> dict[str, bytes | None]:
    """Every path under `root`, folders included (as None), files with
    their bytes."""
    return {
        str(path.relative_to(root)): (path.read_bytes() if path.is_file() else None)
        for path in sorted(root.rglob("*"))
    }


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    """A writable project `open` and a read-only project `kept`; the
    manifest beside them."""
    make_project(tmp_path, "open")
    kept = make_project(tmp_path, "kept")
    write_state(kept, {"id": "kept", "name": "Kept", "importance": 2})
    path = tmp_path / "keisaku.yaml"
    path.write_text(
        "version: 1\nprojects:\n  - path: open\n  - path: kept\n    read_only: true\n", "utf-8"
    )
    return path


COMMANDS = {
    "refresh": ["refresh"],
    "refresh-the-folder": ["refresh", "{kept}"],
    "refresh-a-folder-inside": ["refresh", "{kept}/ho-process"],
    "set": ["set", "kept", "importance", "5"],
    "aggregate-into-it": ["aggregate", "--out", "{kept}/aggregate"],
    "aggregate-into-a-new-folder-inside": ["aggregate", "--out", "{kept}/new/deeper"],
    "watch-once-into-it": ["watch", "--once", "--out", "{kept}/aggregate"],
    "init-inside": ["init", "{kept}/config"],
    "init-in-it": ["init", "{kept}"],
}


@pytest.mark.parametrize("args", COMMANDS.values(), ids=list(COMMANDS))
def test_no_command_writes_into_a_read_only_project(workspace: Path, args: list[str]) -> None:
    kept = workspace.parent / "kept"
    before = tree(kept)
    argv = [arg.format(kept=kept) for arg in args]
    if argv[0] != "init":
        argv += ["--manifest", str(workspace)]
    result = CliRunner().invoke(app, argv, env={"KEISAKU_MANIFEST": str(workspace)})
    assert tree(kept) == before, result.output


def test_a_refused_output_folder_is_a_configuration_failure(workspace: Path) -> None:
    kept = workspace.parent / "kept"
    result = CliRunner().invoke(
        app, ["aggregate", "--out", str(kept / "new"), "--manifest", str(workspace)]
    )
    assert result.exit_code == 1
    assert "read-only" in result.output


def test_the_running_watch_refuses_an_output_folder_inside_it(workspace: Path) -> None:
    """The real command, as its own process: it must stop at once with a
    configuration error, before it creates anything."""
    kept = workspace.parent / "kept"
    before = tree(kept)
    child = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "keisaku.cli",
            "watch",
            "--manifest",
            str(workspace),
            "--out",
            str(kept / "aggregate"),
            "--poll",
            "0.1",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env={k: v for k, v in os.environ.items() if not k.startswith("KEISAKU_")},
    )
    try:
        _, err = child.communicate(timeout=60)
    except subprocess.TimeoutExpired:
        child.send_signal(signal.SIGKILL)
        child.communicate()
        pytest.fail("the watch kept running with an output folder inside a read-only project")
    assert child.returncode == 1
    assert b"read-only" in err
    assert tree(kept) == before
