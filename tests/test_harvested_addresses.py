"""Addresses the harvesters pick up on their own: the git remote and the
marked README links. Either can carry credentials as written (a token in
the URL's user information, a key in its query), and both reach the state
file, the recorded defaults, and, through a public project or a companion's
link on its parent or family, the portfolio feed. Each test here harvests a
real project, refreshes it, and emits the projections: the secret must be
in none of the files keisaku writes, and an ordinary public address must
still come through.
"""

import json
from pathlib import Path

import pytest

from conftest import git, make_project
from keisaku.editorial import write_editorial
from keisaku.emit import emit_projections
from keisaku.ingest.repo import derive_repo_fields, public_repo_url
from keisaku.manifest import load_manifest, projections_dir
from keisaku.models import Link
from keisaku.refresh import refresh_all

SECRET = "s3cret-zq"


def _readme(root: Path, *lines: str) -> None:
    (root / "README.md").write_text(f"# {root.name.title()}\n\n" + "\n".join(lines) + "\n", "utf-8")


@pytest.mark.parametrize(
    ("written", "harvested"),
    [
        # User information is credentials by definition: the address keeps
        # its host and path, without them.
        (f"https://user:{SECRET}@demo.example/app", "https://demo.example/app"),
        (f"https://{SECRET}@demo.example/", "https://demo.example/"),
        # A query cannot be told from a key, so a link that carries one is
        # not harvested at all; a parameter-shaped fragment is a query.
        (f"https://demo.example/app?token={SECRET}", None),
        (f"https://demo.example/app?{SECRET}", None),
        (f"https://demo.example/app#access_token={SECRET}", None),
        # An address the URL parser rejects is not derived.
        ("https://[unclosed/app", None),
        # Ordinary public addresses still come through unchanged.
        ("https://demo.example/app", "https://demo.example/app"),
        ("https://demo.example/app#usage", "https://demo.example/app#usage"),
        ("http://demo.example:8080/", "http://demo.example:8080/"),
    ],
)
def test_a_readme_link_is_harvested_without_credentials(
    tmp_path: Path, written: str, harvested: str | None
) -> None:
    _readme(tmp_path, f"Live demo: [demo]({written})")
    expected = [] if harvested is None else [Link(label="demo", url=harvested)]
    assert derive_repo_fields(tmp_path)["links"] == expected


@pytest.mark.parametrize(
    ("remote", "recorded"),
    [
        (
            f"https://gitlab.example.org/team/x.git?private_token={SECRET}",
            "https://gitlab.example.org/team/x.git",
        ),
        (f"https://github.com/example/x.git?token={SECRET}", "https://github.com/example/x"),
        (f"https://github.com/example/x#{SECRET}", "https://github.com/example/x"),
        (
            f"ssh://deploy:{SECRET}@git.example.org/team/x.git",
            "ssh://deploy@git.example.org/team/x.git",
        ),
        (f"https://user:{SECRET}@git.example.org/x.git", "https://git.example.org/x.git"),
        # Ordinary remotes are unchanged.
        ("https://git.example.org/team/x.git", "https://git.example.org/team/x.git"),
        ("ssh://git@git.example.org/team/x.git", "ssh://git@git.example.org/team/x.git"),
        ("git@git.example.org:team/x.git", "git@git.example.org:team/x.git"),
    ],
)
def test_a_remote_is_recorded_without_credentials(remote: str, recorded: str) -> None:
    assert public_repo_url(remote) == recorded


def test_a_remote_that_cannot_be_read_as_an_address_is_not_recorded() -> None:
    assert public_repo_url("https://[unclosed/team/x.git") is None


# ── through refresh, the state file, and every projection ───────────────────

MANIFEST = """\
version: 1
projects:
  - path: lantern
  - path: lantern-site
    companion_of: lantern
    role: sales
  - path: lamps-site
    companion_of: family:lamps
    role: informational
families:
  - id: lamps
    name: The Lamps
    members: [lantern]
"""


@pytest.fixture
def body(tmp_path: Path) -> Path:
    lantern = make_project(tmp_path, "lantern")
    git(
        lantern,
        "remote",
        "set-url",
        "origin",
        f"https://ci:{SECRET}@git.example.org/team/lantern.git?private_token={SECRET}",
    )
    _readme(
        lantern,
        f"Live demo: [demo](https://deploy:{SECRET}@demo.example/lantern)",
        f"Try it: [signed](https://demo.example/lantern?sig={SECRET})",
    )
    _readme(make_project(tmp_path, "lantern-site"), f"Live: [shop](https://{SECRET}@shop.example)")
    _readme(
        make_project(tmp_path, "lamps-site"),
        f"Live: [about](https://about.example/?key={SECRET})",
        f"Hosted at [about](https://admin:{SECRET}@about.example/lamps)",
    )
    path = tmp_path / "keisaku.yaml"
    path.write_text(MANIFEST, "utf-8")
    manifest = load_manifest(path)
    assert not refresh_all(manifest).failed
    write_editorial(manifest, "lantern", "visibility", "public")
    emit_projections(load_manifest(path), projections_dir(path))
    return tmp_path


def test_no_credential_reaches_a_state_file_or_a_projection(body: Path) -> None:
    written = [
        *(body / name / ".keisaku.json" for name in ("lantern", "lantern-site", "lamps-site")),
        *(projections_dir(body / "keisaku.yaml") / f"{n}.json" for n in ("full", "public")),
    ]
    for path in written:
        assert SECRET not in path.read_text("utf-8"), path


def test_the_public_addresses_still_reach_the_feed(body: Path) -> None:
    public = json.loads((projections_dir(body / "keisaku.yaml") / "public.json").read_text())
    lantern = public["works"][0]
    assert lantern["repo"] == "https://git.example.org/team/lantern.git"
    assert lantern["links"] == [
        {"label": "demo", "url": "https://demo.example/lantern"},
        {"label": "Lantern-Site", "url": "https://shop.example", "role": "sales"},
    ]
    assert public["families"][0]["links"] == [
        {"label": "Lamps-Site", "url": "https://about.example/lamps", "role": "informational"}
    ]
