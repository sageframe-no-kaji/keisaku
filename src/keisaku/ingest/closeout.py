"""The closeout ingest (hot): the state-summary contract, at full rigor.

Keisaku reads one thing per project for its hot layer: *a state-summary
block at a known path*. The normative contract is
`docs/state-summary-contract.md`; this module implements it, and its
functions cite the contract's clauses. The Kamae 6 State Memory at
`ho-process/kamae-6-<slug>-state-memory.md` is the usual home of the block; a
project that keeps it elsewhere declares the path in its manifest entry (C8).

Everything read here is private-face. Degradation follows C11: never raise,
never invent, always flag. The record still emits, and every degradation lands
in `_keisaku.contract_issues` for the drift report to read.
"""

import re
import subprocess
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from keisaku import clock
from keisaku.models import Stage, StateBlock

_TOKEN = "**STATE-SUMMARY**"
_STAGE_WORDS = re.compile(r"\b(kamae|dev|beta|production)\b")
_BULLET = re.compile(r"^- \*\*(.+?)\*\*\s*—\s*(.*)$")
# C6 clear form: the value's first word is `none` (leading punctuation and
# backticks tolerated).
_CLEAR_LEAD = re.compile(r"^[^A-Za-z0-9]*none\b", re.IGNORECASE)

_CANONICAL_ORDER = ("COMPLETED", "NEXT", "ACTION ITEMS / BLOCKS", "PROJECT LIFECYCLE")

# C11: the closeout ingest's degradation vocabulary. Every reader re-reads the
# block live and replaces exactly these flags on a record, leaving other
# contracts' flags (the description contract's) alone.
CONTRACT_ISSUE_PREFIXES = (
    "token-missing",
    "multiple-blocks",
    "missing-label",
    "labels-out-of-order",
    "contract-file-missing",
    "contract-file-unreadable",
    "no-contract-source",
    "as_of-in-future",
    "blocked-wording",
)

# C6: a hard block is the holdup's first word `BLOCKED`, case-sensitive,
# followed by `:`, whitespace, a dash, or the end. Only `BLOCKED:` is the
# contract's form; the others are recognised and flagged.
_BLOCKED_WORD = re.compile(r"^BLOCKED(?=$|[:\s\u2014-])")
_BLOCKED_FORM = "BLOCKED:"
_WORDING_SAMPLE = 20

# C8: the process roots searched for the Kamae 6, in order. A project using
# the nested-private posture keeps its canonical process documents in
# `ho-process-private/`; any `ho-process/` beside it is a public derivative.
PROCESS_ROOTS = ("ho-process-private", "ho-process")


def is_closeout_issue(flag: str) -> bool:
    """Whether a contract issue belongs to this contract's C11 vocabulary."""
    return flag.startswith(CONTRACT_ISSUE_PREFIXES)


@dataclass(frozen=True)
class ContractParse:
    """One project's closeout result: the block read (None when nothing
    parseable was found), the contract issues (C11), and the file the block
    came from.
    """

    block: StateBlock | None
    issues: list[str]
    source: Path | None


def _run_length(lines: list[str]) -> int:
    """C2: how many of `lines`, the lines after a token's own line, belong to
    the block's bullet run. The run takes bullets, blank lines, and indented
    lines, and ends at the first flush-left line that is not a bullet."""
    for index, line in enumerate(lines):
        if not (_BULLET.match(line) or not line.strip() or line[0] in " \t"):
            return index
    return len(lines)


def without_state_summary(text: str) -> str:
    """`text` with every state-summary block taken out: each token's line and
    the bullet run after it (C2) become one blank line, so the paragraphs on
    either side stay apart. Everything else is returned as written.

    A block is private wherever it is kept, and a project may keep it in a
    file keisaku also reads for public fields: a README or a description
    named as the block's home, or a file that links to the Kamae 6. Every
    such reader takes its text through here, so no part of a block can
    become a name, a link, a description, or a tag.
    """
    if _TOKEN not in text:
        return text
    lines = text.splitlines(keepends=True)
    kept: list[str] = []
    index = 0
    while index < len(lines):
        if _TOKEN in lines[index]:
            after = [line.rstrip("\r\n") for line in lines[index + 1 :]]
            index += 1 + _run_length(after)
            kept.append("\n")
            continue
        kept.append(lines[index])
        index += 1
    return "".join(kept)


def _block_values(text: str) -> tuple[dict[str, str], list[str]] | None:
    """Extract the first block's labeled values per C1 to C3, or None when the
    token is absent. Returns (label to joined value, issues).
    """
    count = text.count(_TOKEN)
    if count == 0:
        return None
    issues: list[str] = []
    if count > 1:
        issues.append(f"multiple-blocks: {count}")

    parts: dict[str, list[str]] = {}
    order_seen: list[str] = []
    current: list[str] | None = None
    # Lines after the token's own line; C2 scopes parsing to this bullet run.
    after = text.split(_TOKEN, 1)[1].splitlines()[1:]
    for line in after[: _run_length(after)]:
        matched = _BULLET.match(line)
        if matched:
            label = matched.group(1).strip()
            current = None
            if label in _CANONICAL_ORDER and label not in parts:
                parts[label] = [matched.group(2).strip()]
                order_seen.append(label)
                current = parts[label]
            continue
        if not line.strip():
            # C2: blank lines within the run are style; they end only a
            # wrapped continuation.
            current = None
            continue
        if current is not None:
            current.append(line.strip())  # C2: wrapped-line continuation

    canonical_positions = [_CANONICAL_ORDER.index(label) for label in order_seen]
    if canonical_positions != sorted(canonical_positions):
        issues.append("labels-out-of-order")
    for label in _CANONICAL_ORDER:
        if label not in parts:
            issues.append(f"missing-label: {label}")

    values = {
        label: " ".join(chunk for chunk in chunks if chunk) for label, chunks in parts.items()
    }
    return values, issues


def _stage(value: str | None) -> Stage | None:
    """C7: the first lifecycle vocabulary word in the value; None without one."""
    if value is None:
        return None
    matched = _STAGE_WORDS.search(value)
    if matched is None:
        return None
    # The regex alternation guarantees one of the four Stage values.
    return Stage(matched.group(1))


def is_blocked(holdup: str | None) -> bool:
    """C6: whether a holdup declares a hard block, its first word `BLOCKED`
    in any recognised form. The one home of the rule."""
    return holdup is not None and _BLOCKED_WORD.match(holdup) is not None


def blocked_wording(holdup: str | None) -> str | None:
    """C11: `blocked-wording: <first 20 chars>` for a recognised block not
    written in the contract's `BLOCKED:` form (`BLOCKED on …`); None otherwise.
    Recognise and flag: the row reads blocked, and the source gets normalised.
    The sample's trailing whitespace is trimmed so the flag never ends in a space."""
    if not is_blocked(holdup) or holdup is None or holdup.startswith(_BLOCKED_FORM):
        return None
    return f"blocked-wording: {holdup[:_WORDING_SAMPLE].rstrip()}"


def _holdup(value: str | None) -> str | None:
    """C6, three shapes, in order: `BLOCKED:` kept from its token; the clear
    form nulled; open-items prose carried whole.
    """
    if value is None:
        return None
    idx = value.find("BLOCKED:")
    if idx != -1:
        return value[idx:].strip()
    if _CLEAR_LEAD.match(value):
        return None
    return value


def parse_state_summary(
    text: str, *, as_of: str | None = None
) -> tuple[StateBlock | None, list[str]]:
    """Parse a state-summary block out of markdown text per the contract.

    Returns (block, issues). With the token absent: (None, ["token-missing"])
    (C1, C11).
    """
    extracted = _block_values(text)
    if extracted is None:
        return None, ["token-missing"]
    values, issues = extracted

    def value(label: str) -> str | None:
        return values.get(label) or None

    holdup = _holdup(value("ACTION ITEMS / BLOCKS"))
    wording = blocked_wording(holdup)
    if wording is not None:
        issues.append(wording)
    block = StateBlock(
        stage=_stage(value("PROJECT LIFECYCLE")),
        last=value("COMPLETED"),
        next=value("NEXT"),
        holdup=holdup,
        as_of=as_of,
    )
    return block, issues


def find_k6(repo_root: Path) -> Path | None:
    """C8's default resolution: the canonical Kamae 6 filename glob, first
    match sorted, in the first process root that holds one."""
    for root in PROCESS_ROOTS:
        matches = sorted((repo_root / root).glob("kamae-6-*-state-memory.md"))
        if matches:
            return matches[0]
    return None


def _last_commit_date(repo_root: Path, file: Path) -> str | None:
    """The date of the last commit touching `file`; None when git has nothing
    (untracked, ignored, no repository, or no git at all)."""
    try:
        result = subprocess.run(
            ["git", "log", "-1", "--format=%cs", "--", str(file.relative_to(repo_root))],
            cwd=repo_root,
            capture_output=True,
            text=True,
            errors="replace",
            check=True,
        )
    except (subprocess.CalledProcessError, FileNotFoundError, ValueError):
        return None
    return result.stdout.strip() or None


def _has_uncommitted_changes(repo_root: Path, file: Path) -> bool:
    """Whether git reports `file` as changed since its last commit. When git
    cannot answer, True: the mtime is then the only evidence of an edit."""
    try:
        result = subprocess.run(
            ["git", "status", "--porcelain", "--", str(file.relative_to(repo_root))],
            cwd=repo_root,
            capture_output=True,
            text=True,
            errors="replace",
            check=True,
        )
    except (subprocess.CalledProcessError, FileNotFoundError, ValueError):
        return True
    return bool(result.stdout.strip())


def _mtime_date(file: Path) -> str | None:
    """The file's filesystem mtime as an ISO date; None when it cannot be stat'd."""
    try:
        return date.fromtimestamp(file.stat().st_mtime).isoformat()
    except OSError:
        return None


def _contract_as_of(repo_root: Path, file: Path) -> tuple[str | None, list[str]]:
    """C9: the contract file's last commit date when git holds the file as
    committed; otherwise the newer of that date and its mtime date, either
    alone when the other is absent, None when both are. A clean file's mtime
    is when it was checked out (a fresh clone dates every file today), so it
    counts only beside uncommitted edits, which are the freshest truth, and
    for ignored files and synced copies, which have no git at all. ISO dates
    compare as strings. Returns (as_of, issues): an mtime that counts and is
    later than today is flagged `as_of-in-future: <date>` (C11: flag, never
    clamp) and still flows.
    """
    committed = _last_commit_date(repo_root, file)
    if committed is not None and not _has_uncommitted_changes(repo_root, file):
        return committed, []
    mtime = _mtime_date(file)
    issues: list[str] = []
    if mtime is not None and mtime > clock.today().isoformat():
        issues.append(f"as_of-in-future: {mtime}")
    dates = [d for d in (committed, mtime) if d is not None]
    return (max(dates) if dates else None), issues


def load_state_block(repo_root: Path, contract_path: Path | None = None) -> ContractParse:
    """Resolve a project's contract file (C8), parse it, and date it (C9).

    Degrades per C11: a missing declared file, a missing Kamae 6, a file
    that cannot be read as UTF-8 text, or a file without the token each
    yield a null block and their flag, never an exception.
    """
    if contract_path is not None:
        file = repo_root / contract_path
        if not file.exists():
            return ContractParse(None, [f"contract-file-missing: {contract_path}"], None)
    else:
        found = find_k6(repo_root)
        if found is None:
            return ContractParse(None, ["no-contract-source"], None)
        file = found
    try:
        text = file.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        reason = (
            "not UTF-8"
            if isinstance(exc, UnicodeDecodeError)
            else exc.strerror or type(exc).__name__
        )
        name = contract_path if contract_path is not None else file.relative_to(repo_root)
        return ContractParse(None, [f"contract-file-unreadable: {name} ({reason})"], None)
    as_of, clock_issues = _contract_as_of(repo_root, file)
    block, issues = parse_state_summary(text, as_of=as_of)
    return ContractParse(block, [*issues, *clock_issues], file)
