"""The repo ingest: the derived cold fields, presence and absence per source."""

import subprocess
from pathlib import Path

import pytest

from conftest import commit_at, git
from keisaku.ingest.repo import (
    derive_repo_fields,
    derive_tech,
    public_repo_url,
    readme_issue,
    repo_issues,
)

MIT_TEXT = "MIT License\n\nCopyright (c) 2026\n\nPermission is hereby granted..."


# ── identity, README, git ────────────────────────────────────────────────────


def test_derives_identity_from_readme_and_git(repo: Path) -> None:
    fields = derive_repo_fields(repo)
    assert fields["id"] == repo.resolve().name.lower().replace("_", "-")
    assert fields["name"] == "Fixture Project"
    assert fields["repo"] == "https://github.com/example/fixture"
    # `git log --format=%cs` is an ISO date (YYYY-MM-DD).
    last = fields["last_updated"]
    assert isinstance(last, str) and len(last) == 10 and last[4] == "-"


def test_missing_readme_falls_back_to_dir_name(repo: Path) -> None:
    (repo / "README.md").unlink()
    fields = derive_repo_fields(repo)
    assert fields["name"] == repo.resolve().name


@pytest.mark.parametrize(
    ("content", "issue"),
    [
        (None, "readme-missing"),
        (b"\xff\xfe not text", "readme-unreadable"),
        (b"Some words and no heading.\n## A second-level one\n", "readme-no-heading"),
        (b"# ![logo](logo.png)\n", "readme-no-heading"),  # nothing left after cleaning
        (b"# Fixture Project\n", None),
    ],
)
def test_a_name_that_fell_back_to_the_folder_says_why(
    repo: Path, content: bytes | None, issue: str | None
) -> None:
    readme = repo / "README.md"
    readme.unlink()
    if content is not None:
        readme.write_bytes(content)
    assert readme_issue(repo) == issue
    fields = derive_repo_fields(repo)
    assert (fields["name"] == repo.resolve().name) is (issue is not None)


def test_a_folder_named_readme_is_no_readme(repo: Path) -> None:
    (repo / "README.md").unlink()
    (repo / "README.md").mkdir()
    assert readme_issue(repo) == "readme-missing"


def test_non_git_directory_degrades(tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text("# Bare\n", encoding="utf-8")
    fields = derive_repo_fields(tmp_path)
    assert fields["name"] == "Bare"
    assert fields["repo"] is None
    assert fields["last_updated"] is None
    assert fields["created"] is None


def test_kebab_lowercases_and_hyphenates(tmp_path: Path) -> None:
    weird = tmp_path / "My_Weird Name"
    weird.mkdir()
    fields = derive_repo_fields(weird)
    assert fields["id"] == "my-weird-name"


# ── name cleaning ────────────────────────────────────────────────────────────


def test_h1_tagline_splits_on_em_dash(repo: Path) -> None:
    (repo / "README.md").write_text("# 灯 Lantern — a small reading lamp\n", encoding="utf-8")
    assert derive_repo_fields(repo)["name"] == "灯 Lantern"


def test_h1_tagline_splits_on_spaced_hyphen(repo: Path) -> None:
    (repo / "README.md").write_text("# thing - does stuff\n", encoding="utf-8")
    assert derive_repo_fields(repo)["name"] == "thing"


def test_h1_markdown_markup_is_stripped(repo: Path) -> None:
    (repo / "README.md").write_text(
        "# ![badge](https://img.shields.io/x) **Bold** [Linked](https://a.b) `code`\n",
        encoding="utf-8",
    )
    assert derive_repo_fields(repo)["name"] == "Bold Linked code"


def test_unspaced_hyphen_survives(repo: Path) -> None:
    (repo / "README.md").write_text("# tile-maker\n", encoding="utf-8")
    assert derive_repo_fields(repo)["name"] == "tile-maker"


# ── created: first commit only ───────────────────────────────────────────────


def test_created_is_the_first_commit_date(repo: Path) -> None:
    fields = derive_repo_fields(repo)
    created = fields["created"]
    assert isinstance(created, str) and len(created) == 10
    # Single-commit fixture: first and last coincide.
    assert created == fields["last_updated"]


def test_a_shallow_clone_leaves_created_absent_and_says_so(repo: Path, tmp_path: Path) -> None:
    (repo / "notes.md").write_text("one\n", encoding="utf-8")
    commit_at(repo, "2026-03-01T12:00:00", "notes.md")
    (repo / "notes.md").write_text("two\n", encoding="utf-8")
    commit_at(repo, "2026-04-01T12:00:00", "notes.md")
    full = tmp_path / "full"
    shallow = tmp_path / "shallow"
    subprocess.run(["git", "clone", "-q", f"file://{repo}", str(full)], check=True)
    subprocess.run(
        ["git", "clone", "-q", "--depth", "1", f"file://{repo}", str(shallow)], check=True
    )

    assert derive_repo_fields(full)["created"] == derive_repo_fields(repo)["created"]
    assert "history-shallow" not in repo_issues(full)
    fields = derive_repo_fields(shallow)
    assert fields["created"] is None  # the cut, 2026-04-01, is not when the project began
    assert fields["last_updated"] == "2026-04-01"  # the newest commits are all there
    assert repo_issues(shallow) == ["history-shallow"]


def test_created_stays_first_as_history_grows(repo: Path) -> None:
    before = derive_repo_fields(repo)["created"]
    (repo / "later.txt").write_text("later\n", encoding="utf-8")
    commit_at(repo, "2030-01-01T12:00:00", "later.txt")
    fields = derive_repo_fields(repo)
    assert fields["created"] == before  # still the earliest
    assert fields["last_updated"] == "2030-01-01"


def test_state_file_commits_do_not_advance_last_updated(repo: Path) -> None:
    # `last_updated` means the work moved: keisaku's own state-file commits
    # must not read as the project moving.
    before = derive_repo_fields(repo)["last_updated"]
    (repo / ".keisaku.json").write_text('{"keisaku": 1, "works": []}\n', encoding="utf-8")
    commit_at(repo, "2030-01-01T12:00:00", ".keisaku.json")
    fields = derive_repo_fields(repo)
    assert fields["last_updated"] == before  # not 2030-01-01
    assert fields["created"] == before  # first commit untouched by the exclude


# ── license: recognize or stay silent ────────────────────────────────────────


def test_mit_license_detected(repo: Path) -> None:
    (repo / "LICENSE").write_text(MIT_TEXT, encoding="utf-8")
    assert derive_repo_fields(repo)["license"] == "MIT"


def test_apache_license_detected_in_md_variant(repo: Path) -> None:
    (repo / "LICENSE.md").write_text(
        "Apache License, Version 2.0, January 2004\n", encoding="utf-8"
    )
    assert derive_repo_fields(repo)["license"] == "Apache-2.0"


def test_gpl3_license_detected(repo: Path) -> None:
    (repo / "LICENSE.txt").write_text(
        "GNU GENERAL PUBLIC LICENSE\n   Version 3, 29 June 2007\n", encoding="utf-8"
    )
    assert derive_repo_fields(repo)["license"] == "GPL-3.0"


@pytest.mark.parametrize(
    ("head", "expected"),
    [
        ("GNU LESSER GENERAL PUBLIC LICENSE\n   Version 2.1, February 1999\n", "LGPL-2.1"),
        ("GNU LESSER GENERAL PUBLIC LICENSE\n   Version 3, 29 June 2007\n", "LGPL-3.0"),
        # No version stated: the identifier would be a guess, so there is none.
        ("GNU LESSER GENERAL PUBLIC LICENSE\n\nSee the terms below.\n", None),
        ("GNU LESSER GENERAL PUBLIC LICENSE\n   Version 2, June 1991\n", None),
    ],
)
def test_lgpl_is_identified_only_with_its_stated_version(
    repo: Path, head: str, expected: str | None
) -> None:
    (repo / "LICENSE").write_text(head + "\nPreamble.\n", encoding="utf-8")
    assert derive_repo_fields(repo)["license"] == expected


# Each versioned family with every spelling of its own version, a different
# version, and a suffixed one. A version is matched as a whole number: `3`,
# `3.0` and `3.0.0` are one version; `3.1`, `3rc1` and `3.0.1` are others.
_VERSIONED = [
    ("GNU GENERAL PUBLIC LICENSE", "3", "GPL-3.0"),
    ("GNU GENERAL PUBLIC LICENSE", "2", "GPL-2.0"),
    ("GNU LESSER GENERAL PUBLIC LICENSE", "3", "LGPL-3.0"),
    ("GNU LESSER GENERAL PUBLIC LICENSE", "2.1", "LGPL-2.1"),
    ("Apache License,", "2.0", "Apache-2.0"),
    ("Mozilla Public License", "2.0", "MPL-2.0"),
]


def _spellings(version: str) -> list[str]:
    """The equivalent spellings of a version: `3`, `3.0`, `3.0.0`."""
    whole = version.removesuffix(".0")
    return [whole, f"{whole}.0", f"{whole}.0.0"]


@pytest.mark.parametrize(
    ("title", "stated", "expected"),
    [
        *(
            (title, spelling + tail, spdx)
            for title, version, spdx in _VERSIONED
            for spelling in _spellings(version)
            for tail in (", June 2007", ".", "\n")
        ),
        *(
            (title, wrong, None)
            for title, version, _ in _VERSIONED
            for wrong in (
                f"{version}.1",  # a later point release
                f"{version}rc1",  # a suffix: a different version
                f"{version}a",
                f"{version}-beta",
                f"{_spellings(version)[1]}.1",  # 3.0.1, 2.1.0.1
                f"{_spellings(version)[1]}rc1",
                f"1{version}",  # 13, 12.1: not the same number
                "9",
            )
        ),
    ],
)
def test_a_versioned_licence_matches_its_whole_version(
    repo: Path, title: str, stated: str, expected: str | None
) -> None:
    (repo / "LICENSE").write_text(f"{title}\n   Version {stated} terms\n", encoding="utf-8")
    assert derive_repo_fields(repo)["license"] == expected


@pytest.mark.parametrize(
    ("text", "spdx"),
    [
        (
            "This work is licensed under the Creative Commons "
            "Attribution-NonCommercial-NoDerivatives 4.0 International License.",
            "CC-BY-NC-ND-4.0",
        ),
        ("Attribution-NonCommercial-ShareAlike 4.0 International\n\n=====\n", "CC-BY-NC-SA-4.0"),
        ("Creative Commons Attribution-NonCommercial 4.0 International", "CC-BY-NC-4.0"),
        ("Creative Commons Attribution-NoDerivatives 4.0 International", "CC-BY-ND-4.0"),
        ("Licensed under Attribution-ShareAlike 4.0 International.", "CC-BY-SA-4.0"),
        ("Creative Commons Attribution 4.0 International Public License", "CC-BY-4.0"),
        ("CC0 1.0 Universal\n\nStatement of Purpose", "CC0-1.0"),
        ("Creative Commons Attribution-ShareAlike 3.0 Unported", None),  # another version
        ("Creative Commons Attribution-ShareAlike 4.0.1 International", None),
        ("Creative Commons Attribution-Sharealike-Plus 4.0 International", None),
    ],
)
def test_creative_commons_licences_by_their_full_name(
    repo: Path, text: str, spdx: str | None
) -> None:
    (repo / "LICENSE").write_text(f"# License\n\n(c) 2026 A. Writer\n\n{text}\n", "utf-8")
    assert derive_repo_fields(repo)["license"] == spdx


def test_unrecognized_license_stays_silent(repo: Path) -> None:
    (repo / "LICENSE").write_text("Bespoke terms: be excellent.\n", encoding="utf-8")
    assert derive_repo_fields(repo)["license"] is None  # flag by absence, no prose


def test_absent_license_is_none(repo: Path) -> None:
    assert derive_repo_fields(repo)["license"] is None


# ── tech_stack and tags: declared dependencies, declared order ───────────────


def test_pyproject_deps_in_declared_order(repo: Path) -> None:
    (repo / "pyproject.toml").write_text(
        '[project]\nname = "x"\ndependencies = ["typer>=0.12", "pydantic[email]>=2", "pyyaml"]\n',
        encoding="utf-8",
    )
    tech, tags = derive_tech(repo)
    assert tech == "Python (typer, pydantic, pyyaml)"  # pins and extras stripped
    assert tags == ["python", "typer", "pydantic", "pyyaml"]


def test_package_json_deps(repo: Path) -> None:
    (repo / "package.json").write_text(
        '{"dependencies": {"@11ty/eleventy": "^2.0", "htmx.org": "^1.9"}}',
        encoding="utf-8",
    )
    tech, tags = derive_tech(repo)
    assert tech == "JavaScript (@11ty/eleventy, htmx.org)"
    assert "javascript" in tags and "htmx-org" in tags


def test_cargo_deps(repo: Path) -> None:
    (repo / "Cargo.toml").write_text(
        '[package]\nname = "x"\n[dependencies]\nserde = "1"\n', encoding="utf-8"
    )
    tech, _tags = derive_tech(repo)
    assert tech == "Rust (serde)"


def test_swift_manifest_signals_language_only(repo: Path) -> None:
    (repo / "Package.swift").write_text("// swift-tools-version:5.9\n", encoding="utf-8")
    tech, tags = derive_tech(repo)
    assert tech == "Swift"
    assert tags == ["swift"]


def test_multiple_manifests_join_in_fixed_order(repo: Path) -> None:
    (repo / "pyproject.toml").write_text(
        '[project]\nname = "x"\ndependencies = ["fastapi"]\n', encoding="utf-8"
    )
    (repo / "package.json").write_text('{"dependencies": {"tailwindcss": "^3"}}', encoding="utf-8")
    tech, _tags = derive_tech(repo)
    assert tech == "Python (fastapi); JavaScript (tailwindcss)"


def test_language_without_deps_is_just_the_language(repo: Path) -> None:
    (repo / "pyproject.toml").write_text('[project]\nname = "x"\n', encoding="utf-8")
    tech, tags = derive_tech(repo)
    assert tech == "Python"
    assert tags == ["python"]


def test_no_manifest_derives_nothing(repo: Path) -> None:
    tech, tags = derive_tech(repo)
    assert tech is None  # flagged by absence, never guessed from file extensions
    assert tags == []


def test_broken_manifest_degrades(repo: Path) -> None:
    (repo / "pyproject.toml").write_text("not [ valid toml", encoding="utf-8")
    tech, tags = derive_tech(repo)
    assert tech is None
    assert tags == []


def test_broken_package_json_degrades(repo: Path) -> None:
    (repo / "package.json").write_text("{not json", encoding="utf-8")
    tech, tags = derive_tech(repo)
    assert tech is None
    assert tags == []


def test_broken_cargo_toml_degrades(repo: Path) -> None:
    (repo / "Cargo.toml").write_text("not [ valid", encoding="utf-8")
    tech, tags = derive_tech(repo)
    assert tech is None
    assert tags == []


def test_dep_that_kebabs_to_nothing_seeds_no_tag(repo: Path) -> None:
    # A dependency name of pure punctuation produces an empty kebab: skipped,
    # never an empty-string tag.
    (repo / "package.json").write_text('{"dependencies": {"@--": "1"}}', encoding="utf-8")
    _tech, tags = derive_tech(repo)
    assert tags == ["javascript"]


# ── requirements.txt: the older Python manifest ──────────────────────────────


def test_requirements_txt_is_the_python_fallback(repo: Path) -> None:
    (repo / "requirements.txt").write_text(
        "# Core\nloguru==0.7.2  # logging\npyyaml>=6.0\n\n-r requirements-base.txt\n",
        encoding="utf-8",
    )
    tech, tags = derive_tech(repo)
    assert tech == "Python (loguru, pyyaml)"  # comments, blanks, -r lines skipped
    assert tags == ["python", "loguru", "pyyaml"]


def test_empty_pyproject_falls_back_to_requirements(repo: Path) -> None:
    # A pyproject used only for tool configuration, dependencies in
    # requirements.txt.
    (repo / "pyproject.toml").write_text("[tool.ruff]\nline-length = 100\n", encoding="utf-8")
    (repo / "requirements.txt").write_text("opencv-python-headless==4.8\n", encoding="utf-8")
    tech, _tags = derive_tech(repo)
    assert tech == "Python (opencv-python-headless)"


def test_declared_pyproject_deps_outrank_requirements(repo: Path) -> None:
    (repo / "pyproject.toml").write_text(
        '[project]\nname = "x"\ndependencies = ["typer"]\n', encoding="utf-8"
    )
    (repo / "requirements.txt").write_text("stale-pin==1\n", encoding="utf-8")
    tech, _tags = derive_tech(repo)
    assert tech == "Python (typer)"


def test_pyproject_without_deps_and_no_requirements_is_bare_python(repo: Path) -> None:
    (repo / "pyproject.toml").write_text('[project]\nname = "x"\n', encoding="utf-8")
    tech, tags = derive_tech(repo)
    assert tech == "Python"
    assert tags == ["python"]


def test_requirements_line_without_a_name_is_skipped(repo: Path) -> None:
    (repo / "requirements.txt").write_text("./local-editable-path\nloguru\n", encoding="utf-8")
    tech, _tags = derive_tech(repo)
    assert tech == "Python (loguru)"


# ── links: marker-gated README links only ────────────────────────────────────


def test_marker_in_link_text_derives_a_link(repo: Path) -> None:
    (repo / "README.md").write_text(
        "# X\n\nSee the [live demo](https://x.example.com).\n", encoding="utf-8"
    )
    links = derive_repo_fields(repo)["links"]
    assert isinstance(links, list) and len(links) == 1
    assert links[0].label == "live demo"
    assert links[0].url == "https://x.example.com"
    assert links[0].role is None  # a role is a judgment


def test_marker_on_the_line_qualifies_the_link(repo: Path) -> None:
    (repo / "README.md").write_text(
        "# X\n\nDeployed at [x.example.com](https://x.example.com).\n", encoding="utf-8"
    )
    links = derive_repo_fields(repo)["links"]
    assert isinstance(links, list) and len(links) == 1


def test_unmarked_links_derive_nothing(repo: Path) -> None:
    (repo / "README.md").write_text(
        "# X\n\nRead the [docs](https://docs.example.com) and the"
        " [source](https://github.com/example/x).\n",
        encoding="utf-8",
    )
    assert derive_repo_fields(repo)["links"] == []


def test_badges_are_excluded_even_with_markers(repo: Path) -> None:
    (repo / "README.md").write_text(
        "# X\n\nlive build: [status](https://img.shields.io/badge/live-up-green)\n",
        encoding="utf-8",
    )
    assert derive_repo_fields(repo)["links"] == []


def test_a_repeated_url_derives_one_link(repo: Path) -> None:
    (repo / "README.md").write_text(
        "# X\n\n[Live](https://x.example.com)\n\nTry it: [here](https://x.example.com)\n",
        encoding="utf-8",
    )
    links = derive_repo_fields(repo)["links"]
    assert isinstance(links, list) and len(links) == 1


def test_no_readme_derives_no_links(repo: Path) -> None:
    (repo / "README.md").unlink()
    assert derive_repo_fields(repo)["links"] == []


def test_marker_does_not_bleed_onto_neighbor_links(repo: Path) -> None:
    # One line, a marked link and an unmarked neighbour. Segment scoping
    # derives exactly the marked one.
    (repo / "README.md").write_text(
        "# X\n\n**Live Demo:** [x.example.com](https://x.example.com) · "
        "see [Issues](https://github.com/e/x/issues).\n",
        encoding="utf-8",
    )
    links = derive_repo_fields(repo)["links"]
    assert isinstance(links, list) and len(links) == 1
    assert links[0].url == "https://x.example.com"


# ── a project in a subdirectory of a larger repository ───────────────────────


def test_subpath_work_derives_from_its_own_subtree(repo: Path) -> None:
    # The remote is the enclosing repository's; the dates scope to the
    # subdirectory, so `created` is when that tree first existed.
    app = repo / "apps" / "diary"
    app.mkdir(parents=True)
    (app / "README.md").write_text("# Diary App\n", encoding="utf-8")
    (app / "package.json").write_text(
        '{"name": "diary", "dependencies": {"svelte": "^4.0.0"}}\n', encoding="utf-8"
    )
    commit_at(repo, "2026-06-01T12:00:00", ".")

    fields = derive_repo_fields(app)
    repo_fields = derive_repo_fields(repo)
    assert fields["name"] == "Diary App"  # the app's own README
    assert fields["repo"] == repo_fields["repo"]  # the enclosing repository's remote
    assert fields["created"] == "2026-06-01"  # subtree-scoped
    assert repo_fields["created"] != "2026-06-01"  # the root still sees its own first commit
    assert fields["tech_stack"] and "svelte" in str(fields["tech_stack"]).lower()


# ── bookkeeping never moves last_updated ─────────────────────────────────────


def test_bookkeeping_commits_do_not_advance_last_updated(repo: Path) -> None:
    before = derive_repo_fields(repo)["last_updated"]
    (repo / "metadata").mkdir()
    (repo / "metadata" / "description.md").write_text("One line.\n", encoding="utf-8")
    commit_at(repo, "2030-01-01T12:00:00", "metadata/description.md")
    k6 = next((repo / "ho-process").glob("kamae-6-*"))
    k6.write_text(k6.read_text(encoding="utf-8") + "\nmore.\n", encoding="utf-8")
    (repo / "ho-process" / "hos").mkdir()
    (repo / "ho-process" / "hos" / "ho-01.md").write_text("# ho-01\n", encoding="utf-8")
    commit_at(repo, "2030-02-01T12:00:00", "ho-process")
    (repo / "ho-process-private").mkdir()
    (repo / "ho-process-private" / "notes.md").write_text("private.\n", encoding="utf-8")
    commit_at(repo, "2030-02-15T12:00:00", "ho-process-private")
    assert derive_repo_fields(repo)["last_updated"] == before  # not 2030

    (repo / "metadata" / "notes.md").write_text("product-adjacent.\n", encoding="utf-8")
    commit_at(repo, "2030-03-01T12:00:00", "metadata/notes.md")
    assert derive_repo_fields(repo)["last_updated"] == "2030-03-01"  # only the named file


def test_a_subpath_work_excludes_its_own_bookkeeping(repo: Path) -> None:
    app = repo / "apps" / "diary"
    (app / "metadata").mkdir(parents=True)
    (app / "README.md").write_text("# Diary\n", encoding="utf-8")
    commit_at(repo, "2030-01-01T12:00:00", "apps/diary/README.md")
    (app / "metadata" / "description.md").write_text("One line.\n", encoding="utf-8")
    commit_at(repo, "2030-02-01T12:00:00", "apps/diary/metadata/description.md")
    assert derive_repo_fields(app)["last_updated"] == "2030-01-01"


def test_a_history_of_only_bookkeeping_derives_no_last_updated(tmp_path: Path) -> None:
    (tmp_path / "ho-process").mkdir()
    (tmp_path / "ho-process" / "kamae-1-x-seed.md").write_text("# seed\n", encoding="utf-8")
    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    commit_at(tmp_path, "2026-05-01T12:00:00", "ho-process")
    fields = derive_repo_fields(tmp_path)
    assert fields["created"] == "2026-05-01"  # git answered
    assert fields["last_updated"] is None  # and nothing but bookkeeping ever landed


# ── repo: the public address ─────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("remote", "expected"),
    [
        # Host aliases that plainly name GitHub normalise.
        ("git@github-work:example-org/lantern.git", "https://github.com/example-org/lantern"),
        ("git@github_personal:someone/notes.site.git", "https://github.com/someone/notes.site"),
        ("git@github.com-work:example-org/lantern.git", "https://github.com/example-org/lantern"),
        ("git@GitHub-Work:example-org/lantern.git", "https://github.com/example-org/lantern"),
        # The alias names the key, never the owner: the owner comes from the path.
        ("git@github-work:another-org/tool.git", "https://github.com/another-org/tool"),
        ("git@github.com:example/fixture.git", "https://github.com/example/fixture"),
        ("git@github.com:example/fixture", "https://github.com/example/fixture"),
        ("ssh://git@github.com/example/fixture.git", "https://github.com/example/fixture"),
        (
            "ssh://git@github-personal:22/someone/vault.git",
            "https://github.com/someone/vault",
        ),
        ("https://github.com/example-org/lantern.git", "https://github.com/example-org/lantern"),
        ("https://github.com/example-org/lantern/", "https://github.com/example-org/lantern"),
        ("http://github.com/example/fixture", "https://github.com/example/fixture"),
    ],
)
def test_github_remotes_derive_the_public_https_address(remote: str, expected: str) -> None:
    assert public_repo_url(remote) == expected


@pytest.mark.parametrize(
    "remote",
    [
        "git@gitlab.example.org:a/b.git",  # another forge
        "git@work-host:a/b.git",  # an alias that does not name GitHub
        "git@githubby:a/b.git",  # `github` must stand as its own word
        "git@github-corp.example.com:a/b.git",  # a dotted name is a real host
        "ssh://git@git.example.org/a/b.git",
        "/srv/git/local.git",
    ],
)
def test_other_remotes_are_recorded_as_written(remote: str) -> None:
    assert public_repo_url(remote) == remote


def test_credentials_in_a_github_remote_never_survive() -> None:
    derived = public_repo_url("https://x-access-token:ghp_secret@github.com/example/fixture.git")
    assert derived == "https://github.com/example/fixture"


def test_non_github_remote_loses_its_credentials() -> None:
    assert (
        public_repo_url("https://user:pw@gitlab.example.org/a/b.git")
        == "https://gitlab.example.org/a/b.git"
    )


def test_no_remote_is_none() -> None:
    assert public_repo_url(None) is None


def test_an_alias_remote_derives_the_public_address(repo: Path) -> None:
    git(repo, "remote", "set-url", "origin", "git@github-work:example/fixture.git")
    assert derive_repo_fields(repo)["repo"] == "https://github.com/example/fixture"


def test_an_unrecognised_alias_is_recorded_as_written(repo: Path) -> None:
    git(repo, "remote", "set-url", "origin", "git@forge-home:example/fixture.git")
    assert derive_repo_fields(repo)["repo"] == "git@forge-home:example/fixture.git"
