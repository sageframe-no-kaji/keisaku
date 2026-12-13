"""The closeout ingest: the state-summary contract at full rigor.

Tests cite the contract's clauses (`docs/state-summary-contract.md`): a
failing test names the clause it guards.
"""

import datetime
import os
import subprocess
from pathlib import Path

import pytest

from keisaku.ingest.closeout import (
    _contract_as_of,
    blocked_wording,
    find_k6,
    is_blocked,
    is_closeout_issue,
    load_state_block,
    parse_state_summary,
    without_state_summary,
)

_WELL_FORMED = """**STATE-SUMMARY**
- **COMPLETED** — did the thing.
- **NEXT** — do the next thing.
- **ACTION ITEMS / BLOCKS** — waiting on the vendor key.
- **PROJECT LIFECYCLE** — kamae (flips to dev when ho-00 opens).
"""


# ── C1: token ─────────────────────────────────────────────────────────────────


def test_c1_absent_token_yields_no_block_and_flag() -> None:
    block, issues = parse_state_summary("# just some markdown, no block here\n")
    assert block is None
    assert issues == ["token-missing"]


def test_c1_first_token_wins_and_extra_tokens_flagged() -> None:
    text = (
        "**STATE-SUMMARY**\n"
        "- **COMPLETED** — the fresh top block.\n"
        "\n"
        "old log entry:\n"
        "**STATE-SUMMARY**\n"
        "- **COMPLETED** — an old block.\n"
        "- **NEXT** — must not bleed into the first.\n"
    )
    block, issues = parse_state_summary(text)
    assert block is not None
    assert block.last == "the fresh top block."
    assert block.next is None  # the second block's NEXT never bleeds in
    assert "multiple-blocks: 2" in issues
    assert "missing-label: NEXT" in issues


# ── C2: block extent and bullet grammar ──────────────────────────────────────


def test_c2_wrapped_bullet_joins_continuation_lines() -> None:
    text = (
        "**STATE-SUMMARY**\n"
        "- **COMPLETED** — a thing.\n"
        "- **ACTION ITEMS / BLOCKS** — Three items remain open: (a) resolve the\n"
        "  lockfile drift; (b) delete the worktree; (c) write the\n"
        "  Reflect.\n"
        "- **PROJECT LIFECYCLE** — dev\n"
    )
    block, _ = parse_state_summary(text)
    assert block is not None
    assert block.holdup == (
        "Three items remain open: (a) resolve the lockfile drift; "
        "(b) delete the worktree; (c) write the Reflect."
    )


def test_c2_blank_separated_bullets_are_one_block() -> None:
    text = (
        "**STATE-SUMMARY**\n"
        "\n"
        "- **COMPLETED** — a thing.\n"
        "\n"
        "- **NEXT** — the next thing.\n"
        "\n"
        "- **ACTION ITEMS / BLOCKS** — Three items remain open.\n"
        "\n"
        "- **PROJECT LIFECYCLE** — dev\n"
    )
    block, issues = parse_state_summary(text)
    assert block is not None
    assert block.last == "a thing."
    assert block.next == "the next thing."
    assert block.holdup == "Three items remain open."
    assert block.stage == "dev"
    assert issues == []


def test_c2_a_blank_line_ends_a_wrapped_continuation() -> None:
    text = (
        "**STATE-SUMMARY**\n"
        "- **COMPLETED** — a thing\n"
        "\n"
        "  not a continuation of it.\n"
        "- **PROJECT LIFECYCLE** — dev\n"
    )
    block, _ = parse_state_summary(text)
    assert block is not None
    assert block.last == "a thing"


def test_c2_a_rule_or_heading_ends_the_block() -> None:
    text = (
        "**STATE-SUMMARY**\n"
        "- **COMPLETED** — a thing.\n"
        "---\n"
        "- **NEXT** — outside the block, never read.\n"
    )
    block, issues = parse_state_summary(text)
    assert block is not None
    assert block.next is None
    assert "missing-label: NEXT" in issues


def test_c2_flush_left_prose_ends_the_block() -> None:
    text = (
        "**STATE-SUMMARY**\n"
        "- **COMPLETED** — a thing.\n"
        "Some narration.\n"
        "- **NEXT** — outside the block.\n"
    )
    block, _ = parse_state_summary(text)
    assert block is not None
    assert block.next is None


def test_c2_blank_lines_before_first_bullet_are_tolerated() -> None:
    text = "**STATE-SUMMARY**\n\n- **COMPLETED** — a thing.\n"
    block, _ = parse_state_summary(text)
    assert block is not None
    assert block.last == "a thing."


# ── C3: labels, verbatim, ordered, lenient ───────────────────────────────────


def test_c3_well_formed_block_reads_all_four_verbatim() -> None:
    block, issues = parse_state_summary(_WELL_FORMED)
    assert block is not None
    assert block.last == "did the thing."  # C4
    assert block.next == "do the next thing."  # C5
    assert block.holdup == "waiting on the vendor key."  # C6 open items carried
    assert block.stage == "kamae"  # C7
    assert issues == []


def test_c3_missing_label_yields_null_field_and_flag() -> None:
    block, issues = parse_state_summary("**STATE-SUMMARY**\n- **COMPLETED** — a thing.\n")
    assert block is not None
    assert block.stage is None and block.next is None and block.holdup is None
    assert "missing-label: NEXT" in issues
    assert "missing-label: ACTION ITEMS / BLOCKS" in issues
    assert "missing-label: PROJECT LIFECYCLE" in issues


def test_c3_out_of_order_labels_are_read_and_flagged() -> None:
    text = (
        "**STATE-SUMMARY**\n"
        "- **NEXT** — do the next thing.\n"
        "- **COMPLETED** — did the thing.\n"
        "- **ACTION ITEMS / BLOCKS** — none\n"
        "- **PROJECT LIFECYCLE** — beta\n"
    )
    block, issues = parse_state_summary(text)
    assert block is not None
    assert block.last == "did the thing."
    assert block.next == "do the next thing."
    assert block.stage == "beta"
    assert issues == ["labels-out-of-order"]


def test_c3_unknown_labels_are_ignored_silently() -> None:
    text = (
        "**STATE-SUMMARY**\n"
        "- **COMPLETED** — a thing.\n"
        "- **MOOD** — cheerful.\n"
        "- **NEXT** — next thing.\n"
        "- **ACTION ITEMS / BLOCKS** — none\n"
        "- **PROJECT LIFECYCLE** — dev\n"
    )
    block, issues = parse_state_summary(text)
    assert block is not None
    assert block.next == "next thing."
    assert issues == []


def test_c2_continuation_under_an_unknown_label_is_dropped_with_it() -> None:
    text = "**STATE-SUMMARY**\n- **MOOD** — cheerful\n  and wrapped.\n- **COMPLETED** — a thing.\n"
    block, _ = parse_state_summary(text)
    assert block is not None
    assert block.last == "a thing."


def test_c3_duplicate_label_keeps_first_occurrence() -> None:
    text = (
        "**STATE-SUMMARY**\n"
        "- **COMPLETED** — the first value.\n"
        "- **COMPLETED** — the second value.\n"
    )
    block, _ = parse_state_summary(text)
    assert block is not None
    assert block.last == "the first value."


# ── C6: holdup, three shapes ─────────────────────────────────────────────────


def _holdup_of(value: str) -> str | None:
    block, _ = parse_state_summary(f"**STATE-SUMMARY**\n- **ACTION ITEMS / BLOCKS** — {value}\n")
    assert block is not None
    return block.holdup


def test_c6_blocked_is_kept_from_its_token() -> None:
    assert _holdup_of("BLOCKED: ssh access to the build host is down.") == (
        "BLOCKED: ssh access to the build host is down."
    )


def test_c6_blocked_sheds_leading_action_item_noise() -> None:
    assert _holdup_of("tag v0.1 pending; BLOCKED: waiting on the schema gate.") == (
        "BLOCKED: waiting on the schema gate."
    )


def test_c6_blocked_buried_behind_a_none_lead_is_never_nulled() -> None:
    assert _holdup_of("none of the tags yet — BLOCKED: quota gate.") == "BLOCKED: quota gate."


def test_c6_clear_forms_map_to_null() -> None:
    assert _holdup_of("none") is None
    assert _holdup_of("none blocking. Open, non-blocking: a voice pass.") is None
    assert _holdup_of("none known (seeded retroactively).") is None
    assert _holdup_of("None.") is None
    assert _holdup_of("`none`") is None


def test_c6_none_prefix_of_a_longer_word_is_not_clear() -> None:
    assert _holdup_of("Nonessential cleanups queued.") == "Nonessential cleanups queued."


def test_c6_open_items_prose_is_carried_whole() -> None:
    prose = "Three items from the last closeout remain open: (a) resolve lockfile drift."
    assert _holdup_of(prose) == prose


# ── C6: BLOCKED recognised; non-colon forms flagged ──────────────────────────


@pytest.mark.parametrize(
    ("holdup", "blocked", "flag"),
    [
        ("BLOCKED: the gate.", True, None),
        ("BLOCKED:no space", True, None),
        (
            "BLOCKED on the owner's explicit acceptance.",
            True,
            "blocked-wording: BLOCKED on the owner",
        ),
        (
            "BLOCKED — waiting on the gate.",
            True,
            "blocked-wording: BLOCKED — waiting on",
        ),
        ("BLOCKED - quota.", True, "blocked-wording: BLOCKED - quota."),
        ("BLOCKED-by the key", True, "blocked-wording: BLOCKED-by the key"),
        ("BLOCKED", True, "blocked-wording: BLOCKED"),
        ("BLOCKEDX on the key", False, None),
        ("Blocked on the key", False, None),
        ("blocked: the key", False, None),
        ("**BLOCKED** on the key", False, None),  # the first word is `**BLOCKED**`
        ("No BLOCKED condition known.", False, None),
        ("two open items; BLOCKED on the key", False, None),  # buried: not the first word
        (None, False, None),
    ],
)
def test_c6_blocked_recognition_and_c11_wording_flag(
    holdup: str | None, blocked: bool, flag: str | None
) -> None:
    assert is_blocked(holdup) is blocked
    assert blocked_wording(holdup) == flag


def test_c6_the_wording_flag_rides_the_parse_and_the_holdup_is_carried_whole() -> None:
    value = "BLOCKED on the owner's explicit acceptance of the walkthrough."
    block, issues = parse_state_summary(
        "**STATE-SUMMARY**\n"
        "- **COMPLETED** — c.\n"
        "- **NEXT** — n.\n"
        f"- **ACTION ITEMS / BLOCKS** — {value}\n"
        "- **PROJECT LIFECYCLE** — dev\n"
    )
    assert block is not None and block.holdup == value
    assert issues == ["blocked-wording: BLOCKED on the owner"]
    assert is_closeout_issue(issues[0])


def test_c6_a_colon_block_anywhere_still_cuts_from_its_token_and_is_not_flagged() -> None:
    block, issues = parse_state_summary(
        "**STATE-SUMMARY**\n- **ACTION ITEMS / BLOCKS** — BLOCKED on x; BLOCKED: the gate.\n"
    )
    assert block is not None and block.holdup == "BLOCKED: the gate."
    assert not any(i.startswith("blocked-wording") for i in issues)


def test_c11_closeout_issues_are_recognised_by_prefix() -> None:
    assert is_closeout_issue("missing-label: NEXT")
    assert is_closeout_issue("as_of-in-future: 2099-01-01")
    assert not is_closeout_issue("description-empty")


# ── C7: lifecycle vocabulary ─────────────────────────────────────────────────


def test_c7_first_vocabulary_word_wins_over_parenthetical() -> None:
    block, _ = parse_state_summary(_WELL_FORMED)
    assert block is not None
    assert block.stage == "kamae"  # the value also contains "dev"; first wins


def test_c7_backticked_value_with_trailing_prose() -> None:
    text = "**STATE-SUMMARY**\n- **PROJECT LIFECYCLE** — `production` — v1.0.0 shipped.\n"
    block, _ = parse_state_summary(text)
    assert block is not None
    assert block.stage == "production"


def test_c7_no_vocabulary_word_yields_null_stage() -> None:
    block, _ = parse_state_summary("**STATE-SUMMARY**\n- **PROJECT LIFECYCLE** — shipping soon\n")
    assert block is not None
    assert block.stage is None


# ── C8: the known path ───────────────────────────────────────────────────────


def test_c8_k6_glob_is_the_default_resolution(repo: Path) -> None:
    k6 = find_k6(repo)
    assert k6 is not None and k6.name == "kamae-6-fixture-state-memory.md"
    parse = load_state_block(repo)
    assert parse.block is not None and parse.block.stage == "dev"
    assert parse.source == k6


def test_c8_the_private_process_root_wins_over_its_public_derivative(repo: Path) -> None:
    private = repo / "ho-process-private"
    private.mkdir()
    (private / "kamae-6-fixture-state-memory.md").write_text(
        "**STATE-SUMMARY**\n- **PROJECT LIFECYCLE** — beta\n", encoding="utf-8"
    )
    k6 = find_k6(repo)
    assert k6 is not None and k6.parent.name == "ho-process-private"
    parse = load_state_block(repo)
    assert parse.block is not None and parse.block.stage == "beta"


def test_c8_declared_contract_path_wins_over_the_glob(repo: Path) -> None:
    (repo / "STATUS.md").write_text(
        "**STATE-SUMMARY**\n- **PROJECT LIFECYCLE** — beta\n", encoding="utf-8"
    )
    parse = load_state_block(repo, contract_path=Path("STATUS.md"))
    assert parse.block is not None and parse.block.stage == "beta"
    assert parse.source == repo / "STATUS.md"


def test_c8_declared_but_missing_file_is_flagged_with_no_glob_fallback(repo: Path) -> None:
    parse = load_state_block(repo, contract_path=Path("does-not-exist.md"))
    assert parse.block is None and parse.source is None
    assert parse.issues == ["contract-file-missing: does-not-exist.md"]


def test_c8_no_source_at_all_is_flagged(tmp_path: Path) -> None:
    parse = load_state_block(tmp_path)
    assert parse.block is None and parse.source is None
    assert parse.issues == ["no-contract-source"]


def test_c1_c11_found_file_without_token_is_flagged(repo: Path) -> None:
    (repo / "STATUS.md").write_text("# no block here\n", encoding="utf-8")
    parse = load_state_block(repo, contract_path=Path("STATUS.md"))
    assert parse.block is None
    assert parse.issues == ["token-missing"]
    assert parse.source == repo / "STATUS.md"


# ── C9: as_of, the newer of the last commit date and the mtime date ──────────


def _committed_node(tmp_path: Path, commit_date: str) -> tuple[Path, Path]:
    root = tmp_path / "node"
    (root / "ho-process").mkdir(parents=True)
    k6 = root / "ho-process" / "kamae-6-node-state-memory.md"
    k6.write_text("**STATE-SUMMARY**\n- **PROJECT LIFECYCLE** — dev\n", encoding="utf-8")
    git = ["git", "-c", "user.email=t@example.com", "-c", "user.name=Test"]
    env = {
        **os.environ,
        "GIT_AUTHOR_DATE": f"{commit_date}T12:00:00",
        "GIT_COMMITTER_DATE": f"{commit_date}T12:00:00",
    }
    subprocess.run([*git, "init"], cwd=root, check=True, capture_output=True)
    subprocess.run([*git, "add", "."], cwd=root, check=True, capture_output=True)
    subprocess.run([*git, "commit", "-m", "x"], cwd=root, check=True, capture_output=True, env=env)
    return root, k6


def _set_mtime(file: Path, day: datetime.date) -> None:
    stamp = datetime.datetime.combine(day, datetime.time(12)).timestamp()
    os.utime(file, (stamp, stamp))


def test_c9_git_newer_than_mtime_reads_the_commit_date(tmp_path: Path) -> None:
    root, k6 = _committed_node(tmp_path, "2026-01-15")
    _set_mtime(k6, datetime.date(2025, 6, 1))  # an older mtime (a restored backup, say)
    parse = load_state_block(root)
    assert parse.block is not None
    assert parse.block.as_of == "2026-01-15"


def test_c9_mtime_newer_than_git_reads_the_mtime_date(tmp_path: Path) -> None:
    # A Kamae 6 edited after its last commit: uncommitted edits are the
    # freshest truth.
    root, k6 = _committed_node(tmp_path, "2026-01-15")
    k6.write_text(k6.read_text(encoding="utf-8") + "\nAn uncommitted note.\n", "utf-8")
    _set_mtime(k6, datetime.date(2026, 3, 3))
    parse = load_state_block(root)
    assert parse.block is not None
    assert parse.block.as_of == "2026-03-03"


def test_c9_a_clean_file_newer_on_disk_reads_the_commit_date(tmp_path: Path) -> None:
    # A fresh clone or checkout: every file's mtime is the moment it was
    # written out, and says nothing about when the block was.
    root, k6 = _committed_node(tmp_path, "2026-01-15")
    _set_mtime(k6, datetime.date(2026, 3, 3))
    parse = load_state_block(root)
    assert parse.block is not None
    assert parse.block.as_of == "2026-01-15"
    assert not [issue for issue in parse.issues if issue.startswith("as_of-in-future")]


def test_c9_a_clean_file_with_a_future_mtime_is_not_flagged(tmp_path: Path) -> None:
    root, k6 = _committed_node(tmp_path, "2026-01-15")
    _set_mtime(k6, datetime.date.today() + datetime.timedelta(days=30))
    parse = load_state_block(root)
    assert parse.block is not None
    assert parse.block.as_of == "2026-01-15"
    assert not [issue for issue in parse.issues if issue.startswith("as_of-in-future")]


def test_c9_when_git_cannot_say_whether_the_file_changed_the_mtime_counts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, k6 = _committed_node(tmp_path, "2026-01-15")
    _set_mtime(k6, datetime.date(2026, 3, 3))
    real_run = subprocess.run

    def no_status(args: list[str], **kwargs: object) -> object:
        if args[:2] == ["git", "status"]:
            raise FileNotFoundError("git")
        return real_run(args, **kwargs)  # type: ignore[call-overload]  # a pass-through of run's own arguments

    monkeypatch.setattr(subprocess, "run", no_status)
    parse = load_state_block(root)
    assert parse.block is not None
    assert parse.block.as_of == "2026-03-03"


def test_c9_untracked_contract_file_reads_mtime_alone(repo: Path) -> None:
    (repo / "STATUS.md").write_text(
        "**STATE-SUMMARY**\n- **PROJECT LIFECYCLE** — dev\n", encoding="utf-8"
    )  # written now, never committed: git has nothing
    parse = load_state_block(repo, contract_path=Path("STATUS.md"))
    assert parse.block is not None
    assert parse.block.as_of == datetime.date.today().isoformat()


def test_c9_ignored_contract_file_reads_mtime_alone(tmp_path: Path) -> None:
    # A state file inside a repository that ignores it.
    root, _ = _committed_node(tmp_path, "2026-01-15")
    (root / ".gitignore").write_text("private.md\n", encoding="utf-8")
    private = root / "private.md"
    private.write_text("**STATE-SUMMARY**\n- **PROJECT LIFECYCLE** — beta\n", encoding="utf-8")
    _set_mtime(private, datetime.date(2026, 9, 16))
    parse = load_state_block(root, contract_path=Path("private.md"))
    assert parse.block is not None
    assert parse.block.as_of == "2026-09-16"


def test_c9_non_git_node_reads_mtime_alone(tmp_path: Path) -> None:
    # A synced copy: no `.git` anywhere, mtimes preserved.
    (tmp_path / "ho-process").mkdir()
    k6 = tmp_path / "ho-process" / "kamae-6-bare-state-memory.md"
    k6.write_text("**STATE-SUMMARY**\n- **PROJECT LIFECYCLE** — kamae\n", encoding="utf-8")
    _set_mtime(k6, datetime.date(2026, 2, 2))
    parse = load_state_block(tmp_path)
    assert parse.block is not None
    assert parse.block.as_of == "2026-02-02"


def test_c9_both_sources_absent_yields_no_as_of(tmp_path: Path) -> None:
    # No git history and no file to stat: both C9 sources fail, None, no raise (C11).
    assert _contract_as_of(tmp_path, tmp_path / "ghost.md") == (None, [])


def test_c9_future_mtime_is_flagged_not_clamped(tmp_path: Path) -> None:
    (tmp_path / "ho-process").mkdir()
    k6 = tmp_path / "ho-process" / "kamae-6-bare-state-memory.md"
    k6.write_text(_WELL_FORMED, encoding="utf-8")
    future = datetime.date.today() + datetime.timedelta(days=30)
    _set_mtime(k6, future)
    parse = load_state_block(tmp_path)
    assert parse.block is not None
    assert parse.block.as_of == future.isoformat()  # the value still flows
    assert parse.issues == [f"as_of-in-future: {future.isoformat()}"]


# ── Taking a block out of a file read for public fields ──────────────────────


def test_without_state_summary_takes_out_exactly_the_block_c2() -> None:
    text = (
        "Before.\n"
        "**STATE-SUMMARY**\n"
        "- **COMPLETED** — private one.\n"
        "  private wrapped.\n"
        "\n"
        "- **Unknown** — private two.\n"
        "After.\n"
    )
    stripped = without_state_summary(text)
    assert stripped == "Before.\n\nAfter.\n"  # the two paragraphs stay apart
    block, _ = parse_state_summary(text)
    assert block is not None and block.last == "private one. private wrapped."


def test_without_state_summary_takes_out_every_block_and_the_token_line() -> None:
    text = (
        "Intro **STATE-SUMMARY** inline.\n- **NEXT** — one.\n# Heading\n"
        "**STATE-SUMMARY**\n- **NEXT** — two.\n"
    )
    assert without_state_summary(text) == "\n# Heading\n\n"


def test_without_state_summary_leaves_text_without_a_token_alone() -> None:
    text = "# Title\n\n- **NEXT** — not a block without its token.\n"
    assert without_state_summary(text) is text
