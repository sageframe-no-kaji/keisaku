"""The Kamae chain of one project: its documents, its hos, and their agent tasks.

A Ho project keeps its planning in a process folder: the seed (Kamae 1), the
system design (2), the ho overview (4), the State Memory (6), one document per
ho under `hos/` (or, in an older layout, at the top of the folder), and agent
task specs under `agent-tasks/`. The README is
Kamae 3. `read_chain` inventories that folder for the dashboard's chain pane
and returns paths relative to the project's root, never absolute ones, so the
inventory can be written into a projection without naming a machine.

The process folder is `ho-process-private/` when the project keeps one, as the
closeout ingest reads it, and `ho-process/` otherwise. A project that uses the
nested-private posture but whose private folder is absent from this checkout
(it is gitignored, or the project's instructions name it the canonical root)
is reported as unknown rather than read from its public `ho-process/`, which
is a derivative and may be stale.

Every document's text loses its state-summary blocks before anything is read
from it, as every reader of project files does.

The ho overview may list its hos in a structured `roadmap:` in its front
matter. Without one, the overview's `### ho-NN — Title` headings under
`## Phase N` headings are read instead, with any `**Status:**` line beneath.
Ho documents supply the title, status, commit range, phase and tasks of the
hos they describe; agent task files add or name tasks. Anything that cannot
be read becomes an issue line, never an exception.
"""

import re
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from keisaku.ingest.closeout import PROCESS_ROOTS, without_state_summary
from keisaku.manifest import ProjectEntry

# A ho address: `07`, `7.2`, `07.10`, and the `x` suffix of a review ho.
_ADDRESS = r"[0-9]+(?:\.[0-9]+)*x?"
_HO_FILE = re.compile(rf"ho-({_ADDRESS})(?:-|\.md$)", re.I)
_TASK_FILE = re.compile(rf"ho-({_ADDRESS})-at-([0-9]+)(?:-|\.md$)", re.I)
_TASK_ADDRESS = re.compile(rf"ho-({_ADDRESS})-at-([0-9]+)", re.I)
_PLAN_HEADING = re.compile(rf"^### [Hh]o-({_ADDRESS})\s*[—\u2013:]\s*(.+)$")
_INLINE_TASK = re.compile(
    rf"^(?:#{{2,5}}\s+|\d+\.\s+\*\*\[?)(?:Ho-({_ADDRESS})-)?AT-(\d+)"
    r"(?:\]\([^)]*\))?\s*[—\u2013:]\s*(.+?)(?:\*\*.*|$)",
    re.I,
)
_TASK_AFTER_TITLE = re.compile(rf"^#{{2,5}} (.+?) \(ho-({_ADDRESS})-AT-(\d+)\)", re.I)
_FRONT = re.compile(r"\A---[ \t]*\n(.*?)\n---[ \t]*(?:\n|$)", re.S)
_TITLE_PREFIX = re.compile(rf"^ho-({_ADDRESS})(?:-AT-\d+)?\s*[—\u2013:-]\s*", re.I)
_PRIVATE_DECLARED = re.compile(
    r"(?im)^(?:canonical (?:ho documents|process root).*?ho-process-private/"
    r"|.*?ho-process-private/`? is (?:the )?canonical (?:nested )?private)"
)

# The Kamae documents found by filename inside the process folder. Kamae 3 is
# the README at the project's root.
_SLOTS = {
    "K1": "kamae-1-*-seed.md",
    "K2": "kamae-2-*-system-design.md",
    "K4": "kamae-4-*-ho-overview.md",
    "K6": "kamae-6-*-state-memory.md",
}
SLOT_ORDER = ("K1", "K2", "K3", "K4", "K6")

_PRIVATE, _PUBLIC = PROCESS_ROOTS


def _key(addr: str) -> tuple[tuple[int, ...], bool]:
    """A ho address as a sort key: numerically, part by part, with an `x`
    review ho after the ho it reviews."""
    return tuple(map(int, addr.rstrip("x").split("."))), addr.endswith("x")


def _local(root: Path, path: Path) -> bool:
    """Whether `path`, symlinks resolved, lies inside the project's root."""
    try:
        return path.resolve().is_relative_to(root)
    except (OSError, RuntimeError):
        return False


def _files(root: Path, directory: Path, pattern: str) -> list[Path]:
    if not _local(root, directory):
        return []
    return sorted(p for p in directory.glob(pattern) if p.is_file() and _local(root, p))


def _relative(root: Path, path: Path | None) -> str | None:
    if path is None or not _local(root, path) or not path.is_file():
        return None
    return str(path.relative_to(root))


def _declares_private(root: Path) -> bool:
    """Whether the project uses the nested-private posture: its `.gitignore`
    lists the private folder, or its agent instructions name it canonical."""
    ignore = root / ".gitignore"
    if ignore.is_file() and _local(root, ignore):
        lines = ignore.read_text(encoding="utf-8", errors="replace").splitlines()
        if any(line.strip().strip("/") == _PRIVATE for line in lines):
            return True
    for name in ("AGENTS.md", "CLAUDE.md"):
        instructions = root / name
        if instructions.is_file() and _local(root, instructions):
            text = instructions.read_text(encoding="utf-8", errors="replace")
            if _PRIVATE_DECLARED.search(text):
                return True
    return False


def process_root(root: Path, entry: ProjectEntry) -> Path:
    """The project's process folder. A `contract_path` inside one of the two
    process folders names it; otherwise the private folder when it exists or
    is declared, else `ho-process/`."""
    contract = entry.contract_path
    if contract is not None and not contract.is_absolute() and ".." not in contract.parts:
        parts = contract.parts
        for index, part in enumerate(parts):
            if part in PROCESS_ROOTS:
                return root.joinpath(*parts[: index + 1])
    private = root / _PRIVATE
    if private.exists() or _declares_private(root):
        return private
    return root / _PUBLIC


def _documents(
    root: Path, process: Path, entry: ProjectEntry, issues: list[str]
) -> dict[str, str | None]:
    docs: dict[str, str | None] = {}
    for slot, pattern in _SLOTS.items():
        if slot == "K6" and entry.contract_path is not None:
            docs[slot] = _relative(root, root / entry.contract_path)
            continue
        matches = _files(root, process, pattern)
        if slot == "K1" and not matches and process.name != _PRIVATE:
            # A seed kept at the root, named for the project.
            matches = _files(root, root, "*-seed.md")
        if len(matches) > 1:
            issues.append(f"Several documents match {slot}.")
        docs[slot] = _relative(root, matches[0]) if len(matches) == 1 else None
    docs["K3"] = _relative(root, root / "README.md")
    return {slot: docs[slot] for slot in SLOT_ORDER}


def parse_document(path: Path) -> tuple[dict[str, Any], str]:
    """A document's front matter and its body, the body without any
    state-summary block. Cached on the file's identity and times, so an
    unchanged file is parsed once."""
    info = path.stat()
    return _cached_parse(path, info.st_mtime_ns, info.st_ctime_ns, info.st_size)


@lru_cache(maxsize=2048)
def _cached_parse(path: Path, mtime: int, ctime: int, size: int) -> tuple[dict[str, Any], str]:
    text = path.read_text(encoding="utf-8")
    match = _FRONT.match(text)
    if not match:
        return {}, without_state_summary(text)
    try:
        # BaseLoader keeps every scalar a string, so an unquoted `07.10`
        # stays the address it was written as rather than becoming 7.1.
        data = yaml.load(match[1], Loader=yaml.BaseLoader)
    except (yaml.YAMLError, RecursionError):
        # Front matter with an unquoted colon in some prose field does not
        # parse. Recover only the scalar keys the chain reads.
        found = dict(
            re.findall(r"^(ho|type|title|status|commit|phase):[ \t]*(.*)$", match[1], re.M)
        )
        data = {k: v.strip().strip("\"'") for k, v in found.items()}
    meta = data if isinstance(data, dict) else {}
    return meta, without_state_summary(text[match.end() :])


def _scalar(meta: dict[str, Any], key: str) -> str | None:
    value = meta.get(key)
    return value.strip() if isinstance(value, str) and value.strip() else None


def _title(meta: dict[str, Any], body: str, fallback: str) -> str:
    title = meta.get("title")
    if not isinstance(title, str) or not title.strip():
        header = re.search(r"^# (.+)$", body, re.M)
        title = header[1] if header else fallback
    return _TITLE_PREFIX.sub("", title).strip()


def _slot(address: str, title: str, status: str, **values: Any) -> dict[str, Any]:
    return {
        "id": address,
        "title": title,
        "status": status,
        "path": None,
        "plan": None,
        "commit": None,
        "phase": None,
        "tasks": [],
        **values,
    }


def _roadmap(
    meta: dict[str, Any], body: str, path: str, issues: list[str]
) -> tuple[list[dict[str, Any]], bool]:
    """The hos the overview plans, and whether they came from a structured
    roadmap that read cleanly."""
    result: list[dict[str, Any]] = []
    roadmap = meta.get("roadmap")
    if isinstance(roadmap, list):
        valid = True
        for row in roadmap:
            if (
                not isinstance(row, dict)
                or not all(
                    isinstance(row.get(k), str) and row[k].strip() for k in ("ho", "title", "phase")
                )
                or not re.fullmatch(_ADDRESS, row["ho"])
            ):
                valid = False
                continue
            disposition = row.get("disposition") or "planned"
            if disposition not in ("split", "abandoned", "planned"):
                valid = False
                disposition = "disposition unrecorded"
            result.append(
                _slot(row["ho"], row["title"], disposition, phase=row["phase"], plan=path)
            )
        if not valid:
            issues.append("Some structured roadmap entries could not be read.")
        return result, valid
    # Without a structured roadmap, only numbered, titled ho headings under a
    # `## Phase N` heading count as planned hos; mentions in prose, build
    # records and examples elsewhere in the overview do not.
    phase: str | None = None
    current: dict[str, Any] | None = None
    for line in body.splitlines():
        if line.startswith("## "):
            phase = line[3:] if re.match(r"^## Phase [0-9]", line, re.I) else None
            current = None
        if line.startswith("### "):
            current = None
            heading = _PLAN_HEADING.match(line)
            if phase and heading:
                current = _slot(heading[1], heading[2], "planned", phase=phase, plan=path)
                result.append(current)
        if current and (
            status := re.match(
                r"^\*\*Status:\*\*\s+(abandoned|split|superseded|complete|closed|done)\b",
                line,
                re.I,
            )
        ):
            word = status[1].lower()
            current["status"] = word + " (K4)" if word in {"complete", "closed", "done"} else word
    return result, False


def _tasks(body: str, parent: str, path: str) -> list[dict[str, Any]]:
    """The agent tasks a ho document specifies inside itself."""
    result: dict[int, dict[str, Any]] = {}
    for line in body.splitlines():
        if match := _INLINE_TASK.match(line):
            addr, num, title = match.groups()
        elif match := _TASK_AFTER_TITLE.match(line):
            title, addr, num = match.groups()
        else:
            continue
        if not addr or _key(addr) == _key(parent):
            result[int(num)] = {
                "n": num.zfill(2),
                "title": title.strip(" *."),
                "path": path,
                "inside": True,
            }
    return list(result.values())


_Slots = dict[tuple[tuple[int, ...], bool], dict[str, Any]]


def _read_hos(root: Path, process: Path, slots: _Slots, issues: list[str]) -> None:
    # `hos/` is where ho documents live; a project laid out before that kept
    # them at the top of the process folder, and both are read.
    for path in [*_files(root, process / "hos", "*.md"), *_files(root, process, "ho-*.md")]:
        name = _HO_FILE.match(path.name)
        if not name:
            continue
        relative = str(path.relative_to(root))
        try:
            meta, body = parse_document(path)
        except (OSError, UnicodeError, ValueError):
            issues.append(f"Could not inspect {relative}.")
            continue
        if meta.get("type") not in (None, "ho-document", "ho"):
            continue  # findings, reviews and other documents kept beside the hos
        # `ho: ho-02` names the same ho as `ho: "02"`.
        addr = str(meta.get("ho") or name[1]).lower().removeprefix("ho-")
        if not re.fullmatch(_ADDRESS, addr):
            issues.append(f"Unrecognized ho identifier in {relative}.")
            continue
        row = slots.setdefault(_key(addr), _slot(addr, "", ""))
        if row["path"]:
            issues.append(f"Several ho documents identify ho-{addr}. Additional file: {relative}.")
            continue
        row.update(
            id=addr,
            title=_title(meta, body, row["title"] or "Title unrecorded"),
            status=_scalar(meta, "status") or "status unrecorded",
            path=relative,
            commit=_scalar(meta, "commit"),
            phase=_scalar(meta, "phase") or row["phase"],
            tasks=_tasks(body, addr, relative),
        )


def _read_tasks(root: Path, process: Path, slots: _Slots, issues: list[str]) -> None:
    for path in _files(root, process / "agent-tasks", "*.md"):
        match = _TASK_FILE.match(path.name)
        relative = str(path.relative_to(root))
        try:
            meta, body = parse_document(path)
        except (OSError, UnicodeError, ValueError):
            issues.append(f"Could not inspect {relative}.")
            continue
        declared_parent = _scalar(meta, "parent-ho")
        if declared_parent:
            declared_parent = declared_parent.lower().removeprefix("ho-")
        declared_number = _scalar(meta, "task")
        whole = _TASK_ADDRESS.fullmatch(declared_number or "")
        if whole:
            # `task:` holding the whole address (`Ho-02-AT-01`) rather than
            # the number alone declares the parent as well.
            if declared_parent and (
                not re.fullmatch(_ADDRESS, declared_parent)
                or _key(declared_parent) != _key(whole[1].lower())
            ):
                issues.append(f"Conflicting parent for {relative}.")
                continue
            declared_parent, declared_number = whole[1].lower(), whole[2]
        if match:
            addr, num = match.groups()
            if declared_parent and (
                not re.fullmatch(_ADDRESS, declared_parent)
                or _key(declared_parent) != _key(addr.lower())
            ):
                issues.append(f"Conflicting parent for {relative}.")
                continue
            if declared_number and (
                not declared_number.isascii()
                or not declared_number.isdigit()
                or int(declared_number) != int(num)
            ):
                issues.append(f"Conflicting task number for {relative}.")
                continue
        elif (
            declared_parent
            and re.fullmatch(_ADDRESS, declared_parent)
            and declared_number
            and re.fullmatch(r"[0-9]+", declared_number)
        ):
            addr, num = declared_parent, declared_number
        else:
            continue
        parent = slots.get(_key(addr.lower()))
        if parent is None:
            issues.append(f"No recorded parent for {relative}.")
            continue
        known = {int(task["n"]): task for task in parent["tasks"]}
        prior = known.get(int(num), {})
        if prior and not prior["inside"]:
            issues.append(f"Duplicate task number for {relative}.")
            continue
        known[int(num)] = {
            "n": num.zfill(2),
            "title": _title(meta, body, prior.get("title") or "Title unrecorded"),
            "path": relative,
            "inside": False,
        }
        parent["tasks"] = list(known.values())


def read_chain(entry: ProjectEntry) -> dict[str, Any]:
    """One project's chain inventory: `docs` (each Kamae slot's relative
    path, or None), `hos` (in address order, each with its tasks),
    `process` (the process folder, relative to the root), `roadmap_known`,
    `source_known`, and `issues`. Only relative paths appear."""
    root = entry.root().resolve()
    process = root / _PUBLIC
    issues: list[str] = []
    slots: _Slots = {}
    docs: dict[str, str | None] = dict.fromkeys(SLOT_ORDER)
    source_known = roadmap_known = False
    try:
        process = process_root(root, entry)
        source_known = _local(root, process) and process.is_dir()
        if process.name == _PRIVATE and not process.exists() and (root / _PUBLIC).is_dir():
            issues.append(
                f"This project keeps its process documents in {_PRIVATE}/, which this copy "
                f"does not have. Its {_PUBLIC}/ is a published derivative and is not read "
                "as the chain."
            )
        docs = _documents(root, process, entry, issues)
        plan = docs["K4"]
        if plan:
            try:
                meta, body = parse_document(root / plan)
                planned, roadmap_known = _roadmap(meta, body, plan, issues)
            except (OSError, UnicodeError, ValueError):
                planned = []
                issues.append(f"Could not inspect {plan}.")
            for row in planned:
                key = _key(row["id"])
                if key in slots:
                    roadmap_known = False
                    issues.append(f"Duplicate roadmap slot ho-{row['id']}.")
                    continue
                slots[key] = row
        _read_hos(root, process, slots, issues)
        _read_tasks(root, process, slots, issues)
    except (OSError, UnicodeError, ValueError):
        source_known = False
        issues.append("Part of the project's process folder could not be read.")
    for row in slots.values():
        row["tasks"].sort(key=lambda task: int(task["n"]))
    return {
        "docs": docs,
        "hos": [slots[k] for k in sorted(slots)],
        "process": str(process.relative_to(root)),
        "roadmap_known": roadmap_known,
        "source_known": source_known,
        "issues": issues,
    }
