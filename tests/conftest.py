"""Shared fixtures. The `repo` fixture builds a throwaway git repository with a
README and a Kamae 6 state-summary block, so tests run against a controlled
slice rather than any real project's state.

Git isolation. Git exports repository-local variables to its hooks, above all
`GIT_INDEX_FILE`. Under `git commit -a` or `git commit -- <paths>` that is an
absolute path to this repository's temporary commit index, and a pytest
pre-commit hook passes it to every `git` a test spawns: a fixture repository's
`git add` would then stage its files into this repository's commit. So the
suite strips every repository-local variable (`git rev-parse --local-env-vars`,
git's own list) from its environment before any test runs, and a session guard
fails the run if the caller's index changes anyway.
"""

import hashlib
import json
import os
import subprocess
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest


def git_local_env_vars() -> list[str]:
    """The variables that point git at a repository: git's own list."""
    listed = subprocess.run(
        ["git", "rev-parse", "--local-env-vars"], check=True, capture_output=True, text=True
    )
    return listed.stdout.split()


def scrub_git_env() -> dict[str, str]:
    """Remove every repository-local git variable from this process's
    environment (so from every subprocess it spawns); return what was there."""
    return {name: os.environ.pop(name) for name in git_local_env_vars() if name in os.environ}


# At import, before collection: nothing in the suite may inherit the caller's repository.
INHERITED_GIT_ENV = scrub_git_env()


def _index_digest(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


@pytest.fixture(autouse=True)
def no_keisaku_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """No test reads the developer's own keisaku settings: every `KEISAKU_*`
    variable (a manifest, a root map, a watch command) is removed for the
    test's duration."""
    for name in [name for name in os.environ if name.startswith("KEISAKU_")]:
        monkeypatch.delenv(name)


@pytest.fixture(scope="session", autouse=True)
def callers_index_untouched() -> Iterator[None]:
    """When the suite runs under a git hook, the index git handed it must be
    byte-identical when the suite ends: no test's git may reach it."""
    inherited = INHERITED_GIT_ENV.get("GIT_INDEX_FILE")
    index = Path(inherited).resolve() if inherited else None
    before = _index_digest(index) if index else None
    yield
    if index is not None and before is not None:
        assert _index_digest(index) == before, (
            f"the caller's git index {index} changed during the test session: a test's git "
            "reached outside its tmp_path"
        )


_K6_BLOCK = """---
kamae: 6
---

# fixture — State Memory

**STATE-SUMMARY**
- **COMPLETED** — the fixture repo was built for tests.
- **NEXT** — run the walking skeleton against it.
- **ACTION ITEMS / BLOCKS** — none blocking.
- **PROJECT LIFECYCLE** — dev (mid-build).

## Sealed decisions
(none)
"""


def git(repo: Path, *args: str, env: dict[str, str] | None = None) -> None:
    """Run git in a fixture repository with a throwaway identity."""
    subprocess.run(
        ["git", "-c", "user.email=t@example.com", "-c", "user.name=Test", *args],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
        env=env,
    )


def commit_at(root: Path, when: str, *paths: str) -> None:
    """Stage `paths` and commit them with author and committer dates `when`."""
    env = {**os.environ, "GIT_COMMITTER_DATE": when, "GIT_AUTHOR_DATE": when}
    git(root, "add", *paths, env=env)
    git(root, "commit", "-m", f"touch {' '.join(paths)}", env=env)


_PROJECT_K6 = """---
kamae: 6
---

# {name} — State Memory

**STATE-SUMMARY**
- **COMPLETED** — fixture work.
- **NEXT** — more fixture work.
- **ACTION ITEMS / BLOCKS** — none blocking.
- **PROJECT LIFECYCLE** — dev.
"""


def make_project(base: Path, name: str) -> Path:
    """A minimal derivable Ho project under `base`: a README heading, a
    Kamae 6 block, a remote, and one commit."""
    root = base / name
    root.mkdir(parents=True)
    (root / "README.md").write_text(f"# {name.title()}\n\nA test project.\n", encoding="utf-8")
    (root / "ho-process").mkdir()
    (root / "ho-process" / f"kamae-6-{name}-state-memory.md").write_text(
        _PROJECT_K6.format(name=name), encoding="utf-8"
    )
    git(root, "init")
    git(root, "remote", "add", "origin", f"git@github.com:example/{name}.git")
    git(root, "add", ".")
    git(root, "commit", "-m", "fixture")
    return root


def write_state(root: Path, *works: dict[str, Any]) -> Path:
    """Plant a state file at `root` holding `works` as written."""
    path = root / ".keisaku.json"
    path.write_text(json.dumps({"keisaku": 1, "works": list(works)}, indent=2) + "\n", "utf-8")
    return path


def snapshot(root: Path) -> dict[str, bytes]:
    """Every file under `root`, by relative path, with its bytes."""
    return {
        str(path.relative_to(root)): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A minimal git repository: README H1, a remote, and a Kamae 6 block."""
    (tmp_path / "README.md").write_text("# Fixture Project\n\nA test repo.\n", encoding="utf-8")
    k6_dir = tmp_path / "ho-process"
    k6_dir.mkdir()
    (k6_dir / "kamae-6-fixture-state-memory.md").write_text(_K6_BLOCK, encoding="utf-8")

    git(tmp_path, "init")
    git(tmp_path, "remote", "add", "origin", "git@github.com:example/fixture.git")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-m", "fixture")
    return tmp_path
