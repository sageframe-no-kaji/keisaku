"""Every relative link and image in the repository's own Markdown resolves.

The documents a reader meets first (the Markdown files at the repository's
root and under `docs/`) link to each other, to source files, and to images.
A renamed file breaks those links without breaking any code, so this test
reads every link and image reference in them and checks that each relative
target exists inside the repository. Addresses with a scheme (`https:`,
`mailto:`) and links to an anchor in the same file are not followed.
"""

import re
from pathlib import Path
from urllib.parse import unquote

import pytest

ROOT = Path(__file__).resolve().parent.parent

# `[text](target)` and `![alt](target)`, with an optional title after the target.
_MARKDOWN_LINK = re.compile(r"!?\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
# `src="..."` and `href="..."` in inline HTML.
_HTML_LINK = re.compile(r"\b(?:src|href)=\"([^\"]+)\"")
# A reference-style definition: `[label]: target`.
_REFERENCE = re.compile(r"^\s{0,3}\[[^\]]+\]:\s*<?(\S+?)>?(?:\s|$)", re.MULTILINE)
_FENCE = re.compile(r"^\s*(```|~~~)")
_CODE_SPAN = re.compile(r"`[^`]*`")
_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")


def documents() -> list[Path]:
    """The Markdown files at the root and under `docs/`, in a stable order."""
    return sorted([*ROOT.glob("*.md"), *(ROOT / "docs").rglob("*.md")])


def prose(text: str) -> str:
    """The text with fenced code blocks and code spans removed: an example
    inside code is not a link."""
    kept: list[str] = []
    fenced = False
    for line in text.splitlines():
        if _FENCE.match(line):
            fenced = not fenced
            continue
        if not fenced:
            kept.append(_CODE_SPAN.sub("", line))
    return "\n".join(kept)


def relative_targets(text: str) -> list[str]:
    """Every link and image target in the text that names a file in the
    repository: no scheme, not only an anchor."""
    body = prose(text)
    found = [
        *_MARKDOWN_LINK.findall(body),
        *_HTML_LINK.findall(body),
        *_REFERENCE.findall(body),
    ]
    return [t for t in found if not _SCHEME.match(t) and not t.startswith("#")]


def resolve(document: Path, target: str) -> Path:
    """The path a relative target names, its anchor and query removed."""
    path = unquote(target.split("#", 1)[0].split("?", 1)[0])
    return (document.parent / path).resolve()


def test_the_documents_are_found() -> None:
    names = {path.relative_to(ROOT).as_posix() for path in documents()}
    assert {"README.md", "APPROACH.md", "docs/portfolio-feed.md"} <= names


def test_the_readme_links_are_read() -> None:
    targets = relative_targets((ROOT / "README.md").read_text(encoding="utf-8"))
    images = [t for t in targets if t.startswith("docs/images/")]
    assert len(images) >= 6, targets
    assert "APPROACH.md" in targets and "LICENSE" in targets


@pytest.mark.parametrize("document", documents(), ids=lambda p: p.relative_to(ROOT).as_posix())
def test_every_relative_link_resolves(document: Path) -> None:
    broken: list[str] = []
    for target in relative_targets(document.read_text(encoding="utf-8")):
        path = resolve(document, target)
        if not path.is_relative_to(ROOT) or not path.exists():
            broken.append(target)
    assert not broken, f"{document.relative_to(ROOT)}: {broken}"


def test_the_reader_ignores_code_addresses_and_anchors(tmp_path: Path) -> None:
    text = (
        "See [the feed](docs/feed.md#works) and ![a picture](img/a.png).\n"
        '<img src="img/b.png" alt="b">\n'
        "[ref]: other.md\n"
        "Not these: [site](https://example.org), [top](#top), `[x](code.md)`.\n"
        "```\n[inside](fenced.md)\n```\n"
    )
    assert relative_targets(text) == ["docs/feed.md#works", "img/a.png", "img/b.png", "other.md"]
    assert resolve(tmp_path / "README.md", "docs/a%20b.md#x") == tmp_path / "docs" / "a b.md"
