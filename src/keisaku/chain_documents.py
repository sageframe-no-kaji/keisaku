"""Document links for the local dashboard's chain pane.

The chain pane names a project's Kamae documents, ho documents and agent
tasks, and the state-summary text it shows can name more. On the machine the
dashboard runs on, each of those names can become a link that opens the file
in the person's default application. The browser never sees a filesystem
path: each openable file gets an opaque key, the hash of its project and
relative path, and the server keeps the allowlist of keys from the page it
last rendered. Opening a key checks the file again at that moment.

A file is openable only when every one of these holds:

- it is a Markdown file (`.md`), a regular file, and not executable;
- it lies inside the project's process folder, or is one of the documents
  the chain itself names (the README, a seed kept at the root, a
  state-summary file declared elsewhere by `contract_path`);
- no part of its path is hidden (starts with `.`) or an application bundle;
- the path, as named, is the file itself: no symlink along the way, so a
  link inside the project cannot reach a file outside it.

Names in prose are found as Markdown links, inline code, or bare `.md`
paths. Web addresses in Markdown links pass through as ordinary links when
they are plain http(s) addresses without credentials.
"""

import hashlib
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from stat import S_ISREG
from typing import Any
from urllib.parse import unquote, urlsplit

# Whole URLs, Markdown links and inline code are consumed before bare
# Markdown paths are looked for, so a target that is not recognized can
# never turn into a shorter local link.
_REFERENCES = re.compile(
    r"\[(?P<label>[^\]\n]+)\]\((?P<url><[^>]+>|[^()\s]+)\)"
    r"|`(?P<code>[^`\n]+)`"
    r"|(?:[\w.+-]+:|//)[^\s<>`\"'\])]+"
    r"|(?<![^\s(\[<{\"'\u201c\u2018])(?P<plain>[~./\w@%+-]+\.md(?:#[\w-]+)?)"
    r"(?=[.,;:!?…]*(?:$|[\s)\]}>\"'\u201d\u2019]))",
    re.IGNORECASE,
)

# A run of display text: plain text, or a (label, href) link.
Segment = str | tuple[str, str]

# The hot-text fields that may carry document names, and the key the pane
# reads each one under.
_FIELDS = (("Next", "next"), ("brief", "headline"), ("Last", "last"), ("Holdup", "holdup"))


@dataclass(frozen=True)
class Document:
    """One openable document, named by the last page the dashboard rendered:
    its project, the project's resolved folder, and its path inside it."""

    work_id: str
    root: Path
    relative: Path

    def current_path(self) -> Path | None:
        """The file, if it is still a regular, non-executable file at exactly
        this place under the same folder; None otherwise."""
        path = self.root / self.relative
        try:
            mode = path.stat().st_mode
            if path.resolve(strict=True) == path and S_ISREG(mode) and not mode & 0o111:
                return path
        except (OSError, RuntimeError):
            pass
        return None


class _Scope:
    """Where one project's openable documents may lie: its process folder,
    and the chain's own named documents."""

    def __init__(self, chain: Mapping[str, Any]) -> None:
        process = chain.get("process")
        self.process = Path(process).parts if isinstance(process, str) and process else None
        self.named = {Path(p) for p in chain["docs"].values() if isinstance(p, str)}

    def allows(self, local: Path) -> bool:
        if local in self.named:
            return True
        if self.process is None:
            return False
        return local.parts[: len(self.process)] == self.process and local.parts != self.process


def _document(root: Path, base: Path, name: str, work_id: str, scope: _Scope) -> Document | None:
    # Never infer a different project, expand a home folder, or hand an
    # executable, a hidden folder or an application bundle to the opener.
    relative = Path(name)
    if relative.is_absolute() or relative.suffix.lower() != ".md":
        return None
    try:
        path = (base / relative).resolve(strict=True)
        local = path.relative_to(root)
        if any(part.startswith(".") or part.lower().endswith(".app") for part in local.parts):
            return None
        if path.suffix.lower() == ".md" and scope.allows(local):
            doc = Document(work_id, root, local)
            if doc.current_path() is not None:
                return doc
    except (OSError, ValueError, RuntimeError):
        pass
    return None


def _inventory_paths(chain: Mapping[str, Any]) -> Iterator[str]:
    yield from (p for p in chain["docs"].values() if isinstance(p, str))
    for ho in chain["hos"]:
        for path in (ho.get("path"), ho.get("plan"), *(t.get("path") for t in ho["tasks"])):
            if isinstance(path, str):
                yield path


class _WorkLinks:
    """One project's link resolver. Relative names in the state-summary text
    resolve against the state-summary file's folder first, then the root."""

    def __init__(
        self,
        work_id: str,
        root: Path,
        chain: Mapping[str, Any],
        targets: dict[str, Document],
    ) -> None:
        state = chain["docs"].get("K6")
        self.work_id = work_id
        self.root = root
        self.scope = _Scope(chain)
        self.source_dir = (root / state).parent if isinstance(state, str) else root
        self.targets = targets

    def local_href(self, base: Path, name: str) -> str | None:
        doc = _document(self.root, base, name, self.work_id, self.scope)
        if doc is None:
            return None
        identity = f"{doc.work_id}\0{doc.root}\0{doc.relative}"
        key = hashlib.sha256(identity.encode()).hexdigest()
        self.targets[key] = doc
        return f"/chain-doc/{key}"

    def href(self, raw: str, *, markdown: bool = False) -> str | None:
        if raw.startswith("//") or any(ord(c) < 32 for c in raw) or "\\" in raw:
            return None
        try:
            url = urlsplit(raw)
            if url.scheme or url.netloc:
                if (
                    markdown
                    and url.scheme in {"http", "https"}
                    and url.hostname
                    and url.username is None
                    and url.password is None
                ):
                    return raw
                return None
            name = unquote(url.path)
        except ValueError:
            return None
        if not name or url.query or any(ord(c) < 32 for c in name):
            return None
        bases = [self.root]
        if self.source_dir != self.root:
            if markdown or name.startswith(("./", "../")):
                bases.insert(0, self.source_dir)
            else:
                bases.append(self.source_dir)
        for base in bases:
            if href := self.local_href(base, name):
                return href
        return None

    def segments(self, text: str) -> list[Segment]:
        """`text` split into plain runs and links; empty when nothing in it
        is a link."""
        runs: list[Segment] = []
        start = 0
        for match in _REFERENCES.finditer(text):
            url, code, plain = match.group("url", "code", "plain")
            if url is not None:
                href = self.href(url.strip("<>"), markdown=True)
                label = match["label"]
            elif code is not None or plain is not None:
                label = code if code is not None else plain
                href = self.href(label)
            else:
                continue
            if href:
                if start < match.start():
                    runs.append(text[start : match.start()])
                runs.append((label, href))
                start = match.end()
        if runs and start < len(text):
            runs.append(text[start:])
        return runs


def document_links(
    envelope: Mapping[str, Any], roots: Mapping[str, Path]
) -> tuple[dict[str, Any], dict[str, Document]]:
    """The links for one page render, and the server's allowlist behind them.

    `envelope` is the status envelope (its rows and chains); `roots` maps a
    project id to its folder. The first result maps a project id to `docs`
    (inventory path to href) and `fields` (a hot-text field's runs); only
    hrefs and relative names cross to the browser. The second maps each key
    to its document."""
    links: dict[str, Any] = {}
    targets: dict[str, Document] = {}
    for row in envelope["works"]:
        work_id = row["id"]
        chain = envelope.get("chains", {}).get(work_id)
        root = roots.get(work_id)
        if chain is None or root is None:
            continue
        resolver = _WorkLinks(work_id, root.resolve(), chain, targets)
        docs = {
            path: href
            for path in set(_inventory_paths(chain))
            if (href := resolver.local_href(resolver.root, path))
        }
        fields: dict[str, list[Segment]] = {}
        for label, key in _FIELDS:
            if runs := resolver.segments(row.get(key) or ""):
                fields[label] = runs
        if docs or fields:
            links[work_id] = {"docs": docs, "fields": fields}
    return links, targets
