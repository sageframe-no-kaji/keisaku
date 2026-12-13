"""Build keisaku's demo workspace: six invented Ho projects and a manifest.

    uv run python scripts/make_demo.py DIR

DIR must be empty or absent. The script writes six projects into it, each a
git repository whose history it commits itself (a README, a licence, a
package manifest, `metadata/description.md`, and a `ho-process/` folder with
the Kamae chain, ho documents and a state memory), then a `keisaku.yaml`
declaring types, themes, two doors, a family and a label. It registers the
projects, refreshes them, and writes a spread of judgments, all through
keisaku's own functions: no state file is written by hand.

Between them the projects show every stage (kamae, dev, beta, production),
one blocked holdup, one stale state memory, one companion site, one family
with a lead and an attached member, and relationships between projects. The
projects' text lives in `scripts/demo_projects.py`.

The workspace is the same on every run, on every machine and on every day:
commits carry a fixed author and fixed dates, git reads no configuration from
the machine, file times are set to their commit's date, and keisaku's clock
is fixed at `DEMO_NOW` through `KEISAKU_NOW`. Serve the workspace with that
same clock to see the ages the screenshots show:

    KEISAKU_NOW=2026-11-20T16:45:00 uv run keisaku serve --manifest DIR/keisaku.yaml
"""

import argparse
import os
import re
import subprocess
import sys
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

from demo_projects import PROJECTS, DemoProject
from keisaku.clock import NOW_ENV
from keisaku.editorial import write_editorial
from keisaku.manifest import MANIFEST_FILENAME, load_manifest
from keisaku.manifest_edit import add_project, set_companion
from keisaku.refresh import refresh_all

# The moment the demo is seen from: every age on the page counts to it.
DEMO_NOW = "2026-11-20T16:45:00"

AUTHOR_NAME = "Demo Author"
AUTHOR_EMAIL = "author@example.org"

_PLACEHOLDER = re.compile(r"<<commit:(\d+)>>")

MANIFEST = """\
# keisaku.yaml for the demo workspace: six invented projects.
#
# The projects are registered below by `keisaku add`. Everything above them
# is kept by hand.

version: 1

projects: []

# The word for a door on this dashboard.
labels:
  door: Section

types:
  library: Library
  cli: CLI
  web-app: Web app
  docs: Docs site
  service: Service

themes:
  maps:
    label: Maps and routes
    description: Getting outside and finding the way back.
  money:
    label: Household money
    description: Keeping a household's accounts honest.
  community:
    label: Community
    description: Tools for groups of neighbours.
  field-science:
    label: Field science
    description: Volunteers counting what lives where.

doors:
  - id: outdoors
    number: 1
    name: Out of doors
    intro: Software for routes, tracks and the people who walk them.
  - id: at-home
    number: 2
    name: At home
    intro: Small tools that keep a household and a neighbourhood running.

# Trackfold and what is built on it. routecut is attached: a tool on the
# library, not a peer of it.
families:
  - id: trackfold
    name: Trackfold
    closeness: close
    lead: trackfold
    members: [trackfold, birdtally]
    attached: [routecut]
"""

# Judgments, written through keisaku's one editorial write path, in order.
JUDGMENTS: tuple[tuple[str, str, Any], ...] = (
    ("trackfold", "visibility", "public"),
    ("trackfold", "importance", 8),
    ("trackfold", "types", ["library"]),
    ("trackfold", "themes", ["maps"]),
    ("trackfold", "door", "outdoors"),
    ("trackfold", "featured", True),
    ("trackfold", "availability", "shipped"),
    ("trackfold", "usage", "others"),
    ("trackfold", "hero", "Every track format, one honest route."),
    ("routecut", "visibility", "public"),
    ("routecut", "importance", 6),
    ("routecut", "types", ["cli"]),
    ("routecut", "themes", ["maps"]),
    ("routecut", "door", "outdoors"),
    ("routecut", "availability", "shipped"),
    ("routecut", "usage", "me"),
    (
        "routecut",
        "relationships",
        [{"target": "trackfold", "type": "integrates"}],
    ),
    ("coop-pantry", "visibility", "public"),
    ("coop-pantry", "importance", 7),
    ("coop-pantry", "types", ["web-app"]),
    ("coop-pantry", "themes", ["community"]),
    ("coop-pantry", "door", "at-home"),
    ("coop-pantry", "availability", "demo"),
    ("coop-pantry", "usage", "none"),
    (
        "coop-pantry",
        "relationships",
        [{"target": "tillroll", "type": "descends_from", "note": "the CSV import"}],
    ),
    ("tillroll", "visibility", "public"),
    ("tillroll", "importance", 9),
    ("tillroll", "types", ["service"]),
    ("tillroll", "themes", ["money"]),
    ("tillroll", "door", "at-home"),
    ("tillroll", "availability", "internal"),
    ("tillroll", "usage", "me"),
    ("birdtally", "importance", 4),
    ("birdtally", "types", ["web-app"]),
    ("birdtally", "themes", ["field-science", "maps"]),
    ("birdtally", "door", "outdoors"),
    (
        "birdtally",
        "relationships",
        [{"target": "trackfold", "type": "integrates"}],
    ),
)


def git_environment() -> dict[str, str]:
    """This process's environment without any of git's own variables, and
    with git reading no configuration from the machine: the same history
    whoever runs the script."""
    env = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    env.update(
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_CONFIG_SYSTEM=os.devnull,
        GIT_CONFIG_NOSYSTEM="1",
        GIT_AUTHOR_NAME=AUTHOR_NAME,
        GIT_AUTHOR_EMAIL=AUTHOR_EMAIL,
        GIT_COMMITTER_NAME=AUTHOR_NAME,
        GIT_COMMITTER_EMAIL=AUTHOR_EMAIL,
        TZ="UTC",
        LC_ALL="C",
    )
    return env


def git(root: Path, *args: str, env: Mapping[str, str]) -> str:
    """Run git in `root` and return what it printed."""
    done = subprocess.run(
        ["git", *args], cwd=root, env=dict(env), check=True, capture_output=True, text=True
    )
    return done.stdout.strip()


def resolve(text: str, hashes: list[str], where: str) -> str:
    """`text` with each `<<commit:N>>` replaced by the N-th commit's short
    hash. A placeholder for a commit not yet made is an error in the demo's
    text, named with its file."""

    def short(match: re.Match[str]) -> str:
        number = int(match[1])
        if not 1 <= number <= len(hashes):
            raise ValueError(f"{where} names commit {number}, which is not made yet")
        return hashes[number - 1]

    return _PLACEHOLDER.sub(short, text)


def local_noon(when: str) -> float:
    """A file time for a commit made at `when`: noon, local time, on the
    commit's own date, so that the file's date reads the same as the
    commit's in every time zone."""
    day = datetime.fromisoformat(when).date()
    return datetime(day.year, day.month, day.day, 12).timestamp()


def build_project(root: Path, project: DemoProject) -> None:
    """One project's folder and its git history."""
    env = git_environment()
    root.mkdir(parents=True)
    git(root, "init", "--quiet", "--initial-branch=main", env=env)
    hashes: list[str] = []
    written: dict[str, str] = {}
    for commit in project.commits:
        for relative, text in commit.files.items():
            path = root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(resolve(text, hashes, f"{project.folder}/{relative}"), "utf-8")
            written[relative] = commit.when
        dated = {**env, "GIT_AUTHOR_DATE": commit.when, "GIT_COMMITTER_DATE": commit.when}
        git(root, "add", "--", *commit.files, env=dated)
        git(root, "commit", "--quiet", "--no-verify", "-m", commit.message, env=dated)
        hashes.append(git(root, "rev-parse", "--short=7", "HEAD", env=env))
    for relative, when in written.items():
        moment = local_noon(when)
        os.utime(root / relative, (moment, moment))


@contextmanager
def demo_clock() -> Iterator[None]:
    """keisaku's clock fixed at `DEMO_NOW` for the duration."""
    before = os.environ.get(NOW_ENV)
    os.environ[NOW_ENV] = DEMO_NOW
    try:
        yield
    finally:
        if before is None:
            del os.environ[NOW_ENV]
        else:
            os.environ[NOW_ENV] = before


def build_demo(directory: Path) -> Path:
    """Build the demo workspace in `directory` (empty or absent) and return
    its manifest's path."""
    directory = directory.expanduser().absolute()
    if directory.exists() and any(directory.iterdir()):
        raise ValueError(f"{directory} is not empty; the demo is built only into an empty folder")
    directory.mkdir(parents=True, exist_ok=True)
    for project in PROJECTS:
        build_project(directory / project.folder, project)
    manifest_path = directory / MANIFEST_FILENAME
    manifest_path.write_text(MANIFEST, encoding="utf-8")
    with demo_clock():
        for project in PROJECTS:
            add_project(manifest_path, project.folder)
        report = refresh_all(load_manifest(manifest_path))
        if report.failed or report.no_git or len(report.written) != len(PROJECTS):
            raise RuntimeError(f"the demo projects did not all refresh: {report}")
        # A companion is found by its id, which its first refresh records.
        manifest = set_companion(manifest_path, "trackfold-docs", "trackfold", "informational")
        for work_id, field, value in JUDGMENTS:
            write_editorial(manifest, work_id, field, value)
    return manifest_path


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build keisaku's demo workspace of six invented Ho projects in DIR.",
        epilog=f"Serve it with the demo's clock: {NOW_ENV}={DEMO_NOW} "
        "uv run keisaku serve --manifest DIR/keisaku.yaml",
    )
    parser.add_argument("directory", metavar="DIR", type=Path, help="an empty or absent folder")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        manifest_path = build_demo(args.directory)
    except (ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"make_demo: {exc}", file=sys.stderr)
        return 1
    print(f"Built {len(PROJECTS)} demo projects and {manifest_path}.")
    print(f"See them: {NOW_ENV}={DEMO_NOW} uv run keisaku status --manifest {manifest_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
