"""The repo ingest (cold): the derived cold fields.

Identity from the directory and remote, `name` from the README H1 (cleaned),
`created` and `last_updated` from git history, `license` from the LICENSE
file, `tech_stack` and seeded `tags` from the declared runtime dependencies of
the project's manifests, `links` from marker-gated README links. Every
derivation degrades per source: a missing artifact yields None or empty, never
a guess and never an exception. The ingest flags; it never invents.
"""

import json
import re
import subprocess
import tomllib
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from keisaku.ingest.addresses import without_secret_addresses
from keisaku.ingest.closeout import without_state_summary
from keisaku.models import Link

_H1 = re.compile(r"^#\s+(.*\S)\s*$", re.MULTILINE)

# Markdown noise stripped from an H1 before it becomes a name: images first
# (so a badge's alt text does not survive as prose), then links (keep the
# text), then emphasis and inline-code markers.
_MD_IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_MD_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_MD_MARKS = re.compile(r"[*_`]")


def kebab(name: str) -> str:
    """Name to kebab-case id. A default: an id that should read differently
    (a transliteration, a shorter form) is a judgment, not derivation's job."""
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def _read_text(path: Path) -> str | None:
    """A cold source's text, or None when absent, unreadable, or not UTF-8:
    sources degrade, never raise. Every field this ingest derives is public,
    so two things are taken out first: any state-summary block, which is
    private wherever it is kept, and any address with credentials
    (`without_secret_addresses`)."""
    try:
        return without_secret_addresses(without_state_summary(path.read_text(encoding="utf-8")))
    except (OSError, UnicodeDecodeError):
        return None


# ── name: README H1, cleaned ─────────────────────────────────────────────────


def _clean_h1(h1: str) -> str:
    """Minimal deterministic cleaning: strip markdown markup, split at the
    first em dash (or spaced hyphen), and keep the title side. Splitting a
    native-script name from its Latin form is judgment, which the override owns.
    """
    text = _MD_IMAGE.sub("", h1)
    text = _MD_LINK.sub(r"\1", text)
    text = _MD_MARKS.sub("", text)
    for separator in ("—", " - "):
        if separator in text:
            text = text.split(separator, 1)[0]
            break
    return text.strip()


def _readme_h1(repo_root: Path) -> str | None:
    """The first H1 in README.md, cleaned. None if absent."""
    readme = _read_text(repo_root / "README.md")
    if readme is None:
        return None
    match = _H1.search(readme)
    return _clean_h1(match.group(1)) if match else None


def readme_issue(repo_root: Path) -> str | None:
    """Why the name fell back to the folder's name, or None when the README
    gave it: `readme-missing` (no README.md), `readme-unreadable` (one that
    cannot be read as UTF-8 text), or `readme-no-heading` (no `# ` heading,
    or one with nothing left after cleaning)."""
    readme = repo_root / "README.md"
    if not readme.is_file():
        return "readme-missing"
    if _read_text(readme) is None:
        return "readme-unreadable"
    return None if _readme_h1(repo_root) else "readme-no-heading"


def repo_issues(repo_root: Path) -> list[str]:
    """This ingest's flags: why the name fell back to the folder's name
    (`readme_issue`), and `history-shallow` when the repository is a shallow
    clone, which leaves `created` absent rather than dated at the cut."""
    issues = [issue] if (issue := readme_issue(repo_root)) is not None else []
    if _is_shallow(repo_root):
        issues.append("history-shallow")
    return issues


# ── git-derived dates and identity ───────────────────────────────────────────


def _git(repo_root: Path, *args: str) -> str | None:
    """Run a git command in the project; return stdout stripped, or None on any failure."""
    try:
        result = subprocess.run(
            ["git", *args],
            cwd=repo_root,
            capture_output=True,
            text=True,
            errors="replace",
            check=True,
        )
    except (subprocess.CalledProcessError, OSError):  # no git, or a folder git cannot enter
        return None
    out = result.stdout.strip()
    return out or None


def _is_shallow(repo_root: Path) -> bool:
    """Whether the repository holds only part of its history."""
    return _git(repo_root, "rev-parse", "--is-shallow-repository") == "true"


def _first_commit(repo_root: Path) -> str | None:
    """The first commit's date: the single deterministic source for `created`.
    A different meaning (first public release, say) is a judgment the override
    holds.
    """
    # A shallow clone's oldest commit is where the clone was cut, not where
    # the project began.
    if _is_shallow(repo_root):
        return None
    # Scoped to the subtree (`-- .`): for a project that lives in a
    # subdirectory of a larger repository, `created` means when that
    # subdirectory first existed, not when the repository was born. At a
    # repository root the pathspec changes nothing.
    dates = _git(repo_root, "log", "--reverse", "--format=%cs", "--", ".")
    return dates.splitlines()[0].strip() if dates else None


# ── license: recognize or stay silent ────────────────────────────────────────

_LICENSE_FILENAMES = ("LICENSE", "LICENSE.md", "LICENSE.txt")


def _version(number: str) -> str:
    """A pattern for one licence version stated as a whole number: `3`,
    `3.0` and `3.0.0` are the same version, so trailing `.0` parts are
    allowed; anything more is another version (`3.1`, `3.0.1`) or a
    suffixed one (`3rc1`, `3a`, `3-beta`), so a letter, a digit, or a `.`,
    `-` or `+` followed by one may not come next. A full stop or comma that
    ends the sentence may."""
    whole = number.removesuffix(".0")
    return re.escape(whole) + r"(?:\.0)*(?!\w)(?![.+-]\w)"


# Pattern to SPDX id, matched against the head of the license file. A
# recognized licence emits its identifier; an unrecognized one emits None,
# because prose in an identifier field is invention. A versioned family is
# recognized only with the version the file states (`_version`): a licence
# whose version the file does not establish emits None rather than a guessed
# version.
_LICENSE_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"MIT License", re.IGNORECASE), "MIT"),
    (
        re.compile(rf"Apache License,?\s+Version {_version('2.0')}", re.IGNORECASE),
        "Apache-2.0",
    ),
    (
        re.compile(rf"GNU GENERAL PUBLIC LICENSE\s+Version {_version('3')}", re.IGNORECASE),
        "GPL-3.0",
    ),
    (
        re.compile(rf"GNU GENERAL PUBLIC LICENSE\s+Version {_version('2')}", re.IGNORECASE),
        "GPL-2.0",
    ),
    (
        re.compile(rf"GNU LESSER GENERAL PUBLIC LICENSE\s+Version {_version('3')}", re.IGNORECASE),
        "LGPL-3.0",
    ),
    (
        re.compile(
            rf"GNU LESSER GENERAL PUBLIC LICENSE\s+Version {_version('2.1')}", re.IGNORECASE
        ),
        "LGPL-2.1",
    ),
    (
        re.compile(
            r"BSD 3-Clause|Redistribution and use.*three conditions", re.IGNORECASE | re.DOTALL
        ),
        "BSD-3-Clause",
    ),
    (re.compile(r"BSD 2-Clause", re.IGNORECASE), "BSD-2-Clause"),
    (
        re.compile(rf"Mozilla Public License,?\s+(?:Version\s+)?{_version('2.0')}", re.IGNORECASE),
        "MPL-2.0",
    ),
    (re.compile(r"ISC License", re.IGNORECASE), "ISC"),
    # Creative Commons 4.0, by the licence's own name. Each name is matched
    # whole (`Attribution` alone is never read off `Attribution-ShareAlike`).
    *(
        (re.compile(rf"\b{name}\s+{_version('4.0')}\s+International", re.IGNORECASE), spdx)
        for name, spdx in (
            ("Attribution-NonCommercial-NoDerivatives", "CC-BY-NC-ND-4.0"),
            ("Attribution-NonCommercial-ShareAlike", "CC-BY-NC-SA-4.0"),
            ("Attribution-NonCommercial", "CC-BY-NC-4.0"),
            ("Attribution-NoDerivatives", "CC-BY-ND-4.0"),
            ("Attribution-ShareAlike", "CC-BY-SA-4.0"),
            ("Attribution", "CC-BY-4.0"),
        )
    ),
    (re.compile(rf"\bCC0\s+{_version('1.0')}\s+Universal", re.IGNORECASE), "CC0-1.0"),
    (re.compile(r"This is free and unencumbered software", re.IGNORECASE), "Unlicense"),
)


def _detect_license(repo_root: Path) -> str | None:
    """SPDX id from the LICENSE file's head, or None (absent or unrecognized)."""
    for filename in _LICENSE_FILENAMES:
        text = _read_text(repo_root / filename)
        if text is None:
            continue
        head = text[:2048]
        for pattern, spdx in _LICENSE_PATTERNS:
            if pattern.search(head):
                return spdx
        return None  # present but unrecognized: flag by absence, don't invent
    return None


# ── tech_stack and tags: declared runtime dependencies, declared order ───────

_DEP_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*")


def _dep_name(spec: str) -> str | None:
    """A dependency specifier's bare name, extras and version pins stripped."""
    match = _DEP_NAME.match(spec.strip())
    return match.group(0) if match else None


def _pyproject_deps(repo_root: Path) -> list[str] | None:
    text = _read_text(repo_root / "pyproject.toml")
    if text is None:
        return None
    try:
        data = tomllib.loads(text)
    except (ValueError, RecursionError):  # malformed, or a value past a limit
        return None
    project = data.get("project", {})
    specs = project.get("dependencies", []) if isinstance(project, dict) else []
    if not isinstance(specs, list):
        return []  # a manifest of the wrong shape declares nothing readable
    return [name for spec in specs if isinstance(spec, str) and (name := _dep_name(spec))]


def _requirements_deps(repo_root: Path) -> list[str] | None:
    """requirements.txt, the older Python manifest.

    Declared lines only: comments and `-r`, `-e` and other flag lines skipped,
    inline comments stripped. Reads requirements.txt alone; split variants
    (requirements-base, -dev) are that file's own includes.
    """
    text = _read_text(repo_root / "requirements.txt")
    if text is None:
        return None
    deps: list[str] = []
    for line in text.splitlines():
        spec = line.split("#", 1)[0].strip()
        if not spec or spec.startswith("-"):
            continue
        if name := _dep_name(spec):
            deps.append(name)
    return deps


def _python_deps(repo_root: Path) -> list[str] | None:
    """Python's declared runtime dependencies: pyproject
    `[project.dependencies]` first; requirements.txt as the fallback when
    pyproject declares nothing, since some projects keep their dependencies
    there and use pyproject only for tool configuration.
    """
    pyproject = _pyproject_deps(repo_root)
    if pyproject:
        return pyproject
    requirements = _requirements_deps(repo_root)
    if requirements is not None:
        return requirements
    return pyproject  # [] (pyproject present, nothing declared) or None (no manifest)


def _package_json_deps(repo_root: Path) -> list[str] | None:
    text = _read_text(repo_root / "package.json")
    if text is None:
        return None
    try:
        data = json.loads(text)
    except (ValueError, RecursionError):  # malformed, or a value past a limit
        return None
    if not isinstance(data, dict):
        return []  # valid JSON of the wrong shape declares nothing readable
    return _named(data.get("dependencies", {}))


def _named(deps: object) -> list[str]:
    """A dependency table's names, in declared order. A name left empty
    (an address dropped from it) names nothing."""
    return [name for name in deps if name] if isinstance(deps, dict) else []


def _cargo_deps(repo_root: Path) -> list[str] | None:
    text = _read_text(repo_root / "Cargo.toml")
    if text is None:
        return None
    try:
        data = tomllib.loads(text)
    except (ValueError, RecursionError):  # malformed, or a value past a limit
        return None
    return _named(data.get("dependencies", {}))


def _swift_manifest(repo_root: Path) -> list[str] | None:
    """Package.swift signals Swift; its dependency DSL is not parsed."""
    return [] if (repo_root / "Package.swift").exists() else None


# Fixed manifest order: several stacks in one project join deterministically.
_MANIFESTS = (
    ("Python", _python_deps),
    ("JavaScript", _package_json_deps),
    ("Rust", _cargo_deps),
    ("Swift", _swift_manifest),
)


def derive_tech(repo_root: Path) -> tuple[str | None, list[str]]:
    """(`tech_stack` one-liner, seeded `tags`) from the project's manifests.

    Declared runtime dependencies in declared order, uncapped: a "top N" cap
    would smuggle a relevance judgment into a derived field. No manifest
    gives (None, []), flagged by absence.
    """
    parts: list[str] = []
    tags: list[str] = []
    for language, extract in _MANIFESTS:
        deps = extract(repo_root)
        if deps is None:
            continue
        parts.append(f"{language} ({', '.join(deps)})" if deps else language)
        for tag in [language.lower(), *(kebab(dep) for dep in deps)]:
            if tag and tag not in tags:
                tags.append(tag)
    return ("; ".join(parts) if parts else None), tags


# ── links: marker-gated README links only ────────────────────────────────────

_MD_LINK_FULL = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")

# A README link derives a `links` entry only when its text, or the segment of
# its line since the previous link, carries one of these markers. Gating on the
# whole line would let one marker qualify every link beside it
# ("**Live Demo:** [site] · see [Issues]"); scoping to the segment keeps the
# marker attached to its own link.
_DEPLOY_MARKERS = re.compile(
    r"\blive\b|\bdemo\b|\bdeployed\b|hosted at|running at|try it", re.IGNORECASE
)
_BADGE_HOSTS = re.compile(r"shields\.io|badge", re.IGNORECASE)


def _public_link_url(url: str) -> str | None:
    """A README link's address as a derived link may carry it, or None when
    it cannot be carried. The README's text has already lost every address
    with credentials (`without_secret_addresses`); this applies the same
    rule to the destination as the link pattern reads it, which can run
    past where that rule ends an address (a `]` inside it). User
    information is dropped and the host and path kept. A query, or a
    fragment shaped like one (`#access_token=...`), cannot be told apart
    from a key, so a link that carries one is not derived at all: the
    operator can still author it as a judgment.
    """
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    if not parts.hostname or parts.query or "=" in parts.fragment or "?" in url:
        return None
    host = parts.netloc.rpartition("@")[2]
    return urlunsplit((parts.scheme, host, parts.path, "", parts.fragment))


def _links(repo_root: Path) -> list[Link]:
    """Marker-gated README links, in README order, the first canonical. Bare
    URLs, documentation links, and badges derive nothing: a wrong link in a
    public feed is worse than an absent one. The label and the destination
    come from README text that has lost every address with credentials, so
    a label that shows an address shows it clean, and a label that was only
    an address with a query is empty and derives no link. Each destination
    then passes through `_public_link_url` before it is kept.
    """
    readme = _read_text(repo_root / "README.md")
    if readme is None:
        return []
    found: list[Link] = []
    for line in readme.splitlines():
        segment_start = 0
        for match in _MD_LINK_FULL.finditer(line):
            text, url = match.group(1), match.group(2)
            preceding = line[segment_start : match.start()]
            segment_start = match.end()
            if _BADGE_HOSTS.search(url):
                continue
            if not (_DEPLOY_MARKERS.search(text) or _DEPLOY_MARKERS.search(preceding)):
                continue
            address = _public_link_url(url)
            if address is not None and all(entry.url != address for entry in found):
                found.append(Link(label=_MD_MARKS.sub("", text).strip(), url=address))
    return found


# ── the assembled cold pass ──────────────────────────────────────────────────


# Pathspecs `last_updated` never counts: keisaku's state file, the description
# contract's file, and the Ho process trees. They are bookkeeping, so `stale`
# means the product moved after the state-summary block did. Relative to the
# project's directory, so a project in a subdirectory excludes its own.
BOOKKEEPING = (
    ":(exclude).keisaku.json",
    ":(exclude)metadata/description.md",
    ":(exclude)ho-process",
    ":(exclude)ho-process-private",
)


# ── repo: the public address of the git remote ───────────────────────────────
# `repo` is derived and public. A remote may use an SSH host alias (an entry in
# the user's ~/.ssh/config, often one per GitHub account) that resolves only on
# that user's machines, so a remote that plainly names GitHub is normalised to
# the address anyone can follow. An alias plainly names GitHub when it is
# `github` or `github.com` followed by `-` or `_` and a suffix with no dots
# (`github-work`, `github.com_personal`); a dotted name is a real host and is
# recorded as written. The alias names the account key, never the owner: the
# owner is always the path's first segment.
_GITHUB_HOST = r"(?i:github\.com|github(?:\.com)?[-_][A-Za-z0-9_-]+)"
_OWNER_REPO = r"(?P<owner>[^/\s]+)/(?P<name>[^/\s]+?)(?:\.git)?/?"
_GITHUB_REMOTE = re.compile(
    rf"^(?:[^@/\s]+@(?:{_GITHUB_HOST}):"  # scp-style: git@host:owner/repo
    rf"|ssh://(?:[^@/\s]+@)?(?:{_GITHUB_HOST})(?::\d+)?/"  # ssh://git@host[:port]/
    rf"|https?://(?:[^@/\s]+@)?(?i:github\.com)/)"  # http(s)://[userinfo@]github.com/
    rf"{_OWNER_REPO}$"
)


def _without_secrets(remote: str) -> str | None:
    """A URL-form remote (`scheme://...`) without the parts that can carry a
    secret: the query and the fragment always (a repository's address is
    its host and path), the user information of an http(s) address (a token
    often stands there alone), and the password of any other. Any other
    remote form (scp-style, a local path) has no slot for a secret and is
    returned as written. None when a URL-form remote cannot be read as one.
    """
    if "://" not in remote:
        return remote
    try:
        parts = urlsplit(remote)
    except ValueError:
        return None
    userinfo, at, host = parts.netloc.rpartition("@")
    if at and parts.scheme in {"http", "https"}:
        netloc = host
    elif at:
        netloc = f"{userinfo.partition(':')[0]}@{host}"
    else:
        netloc = host
    return urlunsplit((parts.scheme, netloc, parts.path, "", ""))


def public_repo_url(remote: str | None) -> str | None:
    """The public address for a git remote: `https://github.com/<owner>/<repo>`.

    The remote first loses every part that can carry a secret
    (`_without_secrets`): a token in a remote must never reach a state file
    or the feed. A GitHub remote in any form (an alias that plainly names
    GitHub, scp-style, ssh://, http(s)) then normalises to the https shape,
    without `.git`. Anything else is recorded as it then stands.
    """
    if remote is None:
        return None
    cleaned = _without_secrets(remote)
    if cleaned is None:
        return None
    match = _GITHUB_REMOTE.match(cleaned)
    if match:
        return f"https://github.com/{match['owner']}/{match['name']}"
    return cleaned


def derive_repo_fields(repo_root: Path) -> dict[str, object]:
    """Derive the cold field set for a project root.

    Degrades per source: a missing README falls back to the directory name
    for `name`; absent git history yields None for the dates and remote, and
    a shallow clone None for `created`; absent manifests or LICENSE yield
    None or empty. Nothing here raises on a missing source. `repo_issues`
    flags the fallbacks.
    """
    dir_name = repo_root.resolve().name
    tech_stack, tags = derive_tech(repo_root)
    return {
        "id": kebab(dir_name),
        "name": _readme_h1(repo_root) or dir_name,
        "repo": public_repo_url(_git(repo_root, "remote", "get-url", "origin")),
        "created": _first_commit(repo_root),
        # `last_updated` means the work moved. Keisaku's own state-file
        # commits, a description edit, and process-document commits are
        # bookkeeping and never count.
        "last_updated": _git(repo_root, "log", "-1", "--format=%cs", "--", ".", *BOOKKEEPING),
        "license": _detect_license(repo_root),
        "tech_stack": tech_stack,
        "tags": tags,
        "links": _links(repo_root),
    }
