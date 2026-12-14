"""One folder, one lock, however the path to it is spelled.

Every writer locks the real folder its file lives in (symbolic links
resolved), and a writer that already holds a folder's lock does not take
it a second time, so a manifest reached through a link inside the project
it edits, or a link outside it to a manifest inside the project, neither
deadlocks a judgment nor lets it skip the lock another process holds.
The judgments run as child processes with a time limit, so a wait that
never ends fails the test instead of hanging the suite. The write goes to
the real file, and the link is left a link.
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from conftest import make_project
from keisaku.manifest import load_manifest
from keisaku.refresh import refresh_all
from keisaku.statefile import state_edit

LIMIT = 60


def _set(manifest: Path, value: str) -> "subprocess.Popen[bytes]":
    env = {k: v for k, v in os.environ.items() if not k.startswith("KEISAKU_")}
    return subprocess.Popen(
        [
            sys.executable,
            "-m",
            "keisaku.cli",
            "set",
            "alder",
            "importance",
            value,
            "--manifest",
            str(manifest),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
    )


def _finish(child: "subprocess.Popen[bytes]") -> tuple[int, bytes]:
    try:
        _, err = child.communicate(timeout=LIMIT)
    except subprocess.TimeoutExpired:
        child.kill()
        child.communicate()
        pytest.fail("the judgment did not finish: a lock was waited on forever")
    return child.returncode, err


def _layout(tmp_path: Path, where: str) -> tuple[Path, Path, Path]:
    """`alder` registered by absolute path, refreshed. `outside`: the real
    manifest beside the project and a link to it inside the project.
    `inside`: the real manifest inside the project and a link to it
    outside. Returns the project, the real manifest, and the link."""
    alder = make_project(tmp_path, "alder")
    text = f"version: 1\nprojects:\n  - path: {alder}\n"
    if where == "outside":
        real, link = tmp_path / "keisaku.yaml", alder / "keisaku.yaml"
    else:
        real, link = alder / "keisaku.yaml", tmp_path / "link.yaml"
    real.write_text(text, "utf-8")
    link.symlink_to(real)
    refresh_all(load_manifest(real))
    return alder, real, link


def _importance(alder: Path) -> int:
    value: int = json.loads((alder / ".keisaku.json").read_text("utf-8"))["works"][0]["importance"]
    return value


@pytest.mark.parametrize("where", ["outside", "inside"])
def test_a_judgment_through_a_linked_manifest_completes(tmp_path: Path, where: str) -> None:
    alder, real, link = _layout(tmp_path, where)
    for manifest, value in ((real, "4"), (link, "5")):
        code, err = _finish(_set(manifest, value))
        assert code == 0, err.decode()
        assert _importance(alder) == int(value)
    assert link.is_symlink() and link.resolve() == real.resolve()


@pytest.mark.parametrize("where", ["outside", "inside"])
def test_a_judgment_through_a_linked_manifest_still_waits_for_the_lock(
    tmp_path: Path, where: str
) -> None:
    """While another holder keeps the project's folder locked, the judgment
    waits; when it lets go, the judgment lands."""
    alder, _, link = _layout(tmp_path, where)
    with state_edit(alder / ".keisaku.json"):
        child = _set(link, "6")
        time.sleep(1.5)
        assert child.poll() is None, "the judgment did not wait for the folder's lock"
    code, err = _finish(child)
    assert code == 0, err.decode()
    assert _importance(alder) == 6


def test_a_lock_through_a_link_is_the_lock_on_the_real_folder(tmp_path: Path) -> None:
    real = tmp_path / "real"
    real.mkdir()
    (tmp_path / "alias").symlink_to(real)
    with state_edit(real / "file"):
        child = subprocess.Popen(
            [
                sys.executable,
                "-c",
                "import sys; from pathlib import Path; from keisaku.statefile import state_edit\n"
                "with state_edit(Path(sys.argv[1]) / 'file'): pass",
                str(tmp_path / "alias"),
            ]
        )
        time.sleep(1.0)
        assert child.poll() is None
    assert child.wait(timeout=LIMIT) == 0
