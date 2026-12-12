"""Test isolation: every test's git runs in its own temporary repository,
whatever environment the suite was launched from, including a pytest
pre-commit hook, where git exports this repository's commit index.
"""

import os
import subprocess
from pathlib import Path

import pytest

from conftest import git_local_env_vars, scrub_git_env


def _fixture_repo(root: Path) -> None:
    """What every fixture repository in the suite does: init, write, add."""
    root.mkdir()
    (root / "README.md").write_text("# Fixture\n", encoding="utf-8")
    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
    subprocess.run(["git", "add", "."], cwd=root, check=True, capture_output=True)


def test_no_repository_local_git_variable_reaches_a_test() -> None:
    present = [name for name in git_local_env_vars() if name in os.environ]
    assert present == []
    assert "GIT_INDEX_FILE" in git_local_env_vars()  # git's list names the one that matters


def test_an_inherited_index_captures_a_fixture_repos_add_until_scrubbed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The hazard, reproduced: an absolute GIT_INDEX_FILE (what a hook inherits
    # under `git commit -- <paths>`) makes a fixture repository's `git add`
    # write into THAT index, not its own.
    caller_index = tmp_path / "caller-next-index.lock"
    monkeypatch.setenv("GIT_INDEX_FILE", str(caller_index))
    _fixture_repo(tmp_path / "leaky")
    assert caller_index.is_file()
    staged = subprocess.run(
        ["git", "ls-files"], cwd=tmp_path / "leaky", check=True, capture_output=True, text=True
    )
    assert staged.stdout.split() == ["README.md"]  # read back through the same leaked index

    # The suite's protection: scrubbed, the next repository stages into its own index.
    before = caller_index.read_bytes()
    assert scrub_git_env() == {"GIT_INDEX_FILE": str(caller_index)}
    _fixture_repo(tmp_path / "sealed")
    assert caller_index.read_bytes() == before
    assert (tmp_path / "sealed" / ".git" / "index").is_file()
