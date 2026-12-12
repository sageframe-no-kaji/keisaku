"""The headline rule, as a truth table. The author's NEXT is the fact; the
headline only trims it (marks stripped, first line, first sentence, a
140-character cap on a word boundary) and never synthesizes a word.
"""

import pytest

from keisaku.headline import (
    HEADLINE_CAP,
    cap,
    derive_headline,
    derive_last_date,
    derive_last_headline,
    first_iso_date,
    first_sentence,
    strip_leading_date,
    strip_marks,
)


def test_none_and_empty_yield_none() -> None:
    assert derive_headline(None) is None
    assert derive_headline("") is None
    assert derive_headline("   \n  ") is None
    assert derive_headline("**` `**") is None  # nothing survives stripping
    assert derive_headline("**") is None  # punctuation residue is not a headline
    assert derive_headline("...") is None
    assert derive_headline("— ?!") is None


def test_placeholder_passes_through_verbatim() -> None:
    # A NEXT that reads `unset` heads as that word, not a synthesized summary.
    assert derive_headline("unset") == "unset"
    assert derive_headline("`unset`") == "unset"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (
            "**ho-04 (feed cutover)**: the reader consumes `public.json`.",
            "ho-04 (feed cutover): the reader consumes public.json.",
        ),
        ("open [ho-07](hos/ho-07.md) — the dashboard.", "open ho-07 — the dashboard."),
        ("see [[kamae-4-overview|the overview]] and [[ho-11]].", "see the overview and ho-11."),
        ("![badge](x.png) ship *now*, _really_ ~~later~~.", "ship now, really later."),
        ("- first bullet item.\n- second bullet", "first bullet item."),
        ("## 1. A heading-shaped next", "A heading-shaped next"),
        # intra-word underscores are not emphasis; a bare `__init__` IS (CommonMark)
        (
            "keep snake_case and a_b_c whole; __init__ bolds.",
            "keep snake_case and a_b_c whole; init bolds.",
        ),
        ("tag   v1.0   and\tship.", "tag v1.0 and ship."),
    ],
)
def test_markdown_marks_are_reduced_to_text(raw: str, expected: str) -> None:
    assert derive_headline(raw) == expected


def test_first_line_wins() -> None:
    assert derive_headline("\n\nline one has no period\nline two.") == "line one has no period"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Cut here. Not here.", "Cut here."),
        ("Really? Yes! Fine.", "Really?"),
        ("Tag v1.0 then rest. Later.", "Tag v1.0 then rest."),  # `v1.0` survives
        ("Write public.json and ship. Then.", "Write public.json and ship."),
        ("Do the thing, e.g. the other thing. Then more.", "Do the thing, e.g. the other thing."),
        ("A vs. B is the question. Next.", "A vs. B is the question."),
        ("Items: a, b, etc. Then more.", "Items: a, b, etc. Then more."),  # etc. protected
        ("See cf. No. 3, i.e. approx. that. Rest.", "See cf. No. 3, i.e. approx. that."),
        ("E.G. shouting works too. Rest.", "E.G. shouting works too."),
        ("no terminator at all", "no terminator at all"),
    ],
)
def test_first_sentence_cuts_at_terminator_followed_by_space_or_end(
    raw: str, expected: str
) -> None:
    assert derive_headline(raw) == expected


def test_cap_truncates_on_a_word_boundary_with_ellipsis() -> None:
    long_next = " ".join(f"word{i}" for i in range(60)) + "."
    headline = derive_headline(long_next)
    assert headline is not None
    assert len(headline) <= HEADLINE_CAP
    assert headline.endswith("…")
    assert not headline[:-1].endswith(" ")
    assert headline[:-1] in long_next  # a prefix at a word boundary, nothing invented
    assert long_next[len(headline) - 1] == " "  # the cut fell between words


def test_cap_strips_dangling_punctuation_before_the_ellipsis() -> None:
    text = ("alpha " * 22) + "beta, " + ("gamma " * 10)
    capped = cap(text.strip(), 140)
    assert len(capped) <= 140
    assert not capped[:-1].endswith((",", " ", "—"))


def test_cap_falls_back_to_a_hard_cut_without_word_boundaries() -> None:
    capped = cap("x" * 200, 140)
    assert capped == "x" * 139 + "…"


def test_cap_is_identity_at_or_under_the_limit() -> None:
    assert cap("short", 140) == "short"
    assert cap("y" * 140, 140) == "y" * 140


def test_building_blocks_are_exposed_for_the_projection() -> None:
    assert strip_marks("**a** `b`") == "a b"
    assert first_sentence("One. Two.") == "One."
    assert HEADLINE_CAP == 140


# ── the last layer ───────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("2026-11-14, one long session.", "one long session."),
        ("2026-09-16: Chat A done.", "Chat A done."),
        ("2026-11-08 — two worktrees merged.", "two worktrees merged."),
        ("2026-11-08 \u2013 en dash too.", "en dash too."),
        ("2026-11-08. A full stop.", "A full stop."),
        ("2026-11-16", ""),  # the date is the whole text
        ("2026-02-30: not a real date", "2026-02-30: not a real date"),
        ("2026-11-16-2 is a version", "2026-11-16-2 is a version"),
        ("2026-07-17/18, a range", "a range"),  # a range is one leading date
        ("2026-11-14 \u2192 16. - ho-7.1 merged.", "ho-7.1 merged."),
        ("2026-11-14\u201316: a span", "a span"),
        ("2026-11-14 \u2192 2026-11-16, done", "done"),
        ("2026-11-14 \u2192 shipped.", "shipped."),  # an arrow is a separator too
        ("2026-11-14/18x glued", "2026-11-14/18x glued"),  # tail without a separator
        ("2026-11-16T10:00 a stamp", "2026-11-16T10:00 a stamp"),
        ("ho-10.5 closed 2026-11-16.", "ho-10.5 closed 2026-11-16."),  # not leading
        ("(2026-11-16) parenthesised", "(2026-11-16) parenthesised"),
    ],
)
def test_strip_leading_date(raw: str, expected: str) -> None:
    assert strip_leading_date(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("ho-10.5 CLOSED (2026-11-16, builds a..b)", "2026-11-16"),
        ("as of 2026-07-18 and 2026-07-19", "2026-07-18"),  # the first
        ("stamp 2026-11-16T10:00", "2026-11-16"),
        ("no date here", None),
        ("bad 2026-13-01 then 2026-11-16", None),  # the first token is invalid: null
        ("glued 12026-11-16 and 2026-11-16-2", None),  # neither is a token
        ("version v1.2026-11-16", "2026-11-16"),
    ],
)
def test_first_iso_date(raw: str, expected: str | None) -> None:
    assert first_iso_date(raw) == expected


@pytest.mark.parametrize(
    ("last", "headline", "when"),
    [
        (None, None, None),
        ("", None, None),
        (
            "**ho-10.5 CLOSED (2026-11-16, builds `de57551..86fc169`): the status page.** More.",
            "ho-10.5 CLOSED (2026-11-16, builds de57551..86fc169): the status page.",
            "2026-11-16",
        ),
        (
            "*2026-11-14, one long session.* - **ho-7.1 closed out.**",
            "one long session.",
            "2026-11-14",
        ),
        (
            "2026-09-16: Chat A done for both pages. Then B.",
            "Chat A done for both pages.",
            "2026-09-16",
        ),
        (
            "Everything deployed as of 2026-07-18. Sequence: a, b.",
            "Everything deployed as of 2026-07-18.",
            "2026-07-18",
        ),
        ("Session closed. Shipped on 2026-11-01.", "Session closed.", None),  # not first sentence
        ("ho-01 closed, merged, deployed twice.", "ho-01 closed, merged, deployed twice.", None),
        ("2026-11-16", None, "2026-11-16"),  # a date and nothing to head
        ("2026-11-16: **", None, "2026-11-16"),
        ("2026-02-30: closed.", "2026-02-30: closed.", None),  # not a real date anywhere
        (
            "*2026-11-14 \u2192 16.* - **ho-7.1 merged** (PR #22).",
            "ho-7.1 merged (PR #22).",
            "2026-11-14",
        ),
        ("unset", "unset", None),
    ],
)
def test_last_headline_and_date(last: str | None, headline: str | None, when: str | None) -> None:
    assert derive_last_headline(last) == headline
    assert derive_last_date(last) == when


def test_last_headline_caps_like_the_headline() -> None:
    long_last = "2026-11-16, " + " ".join(f"word{i}" for i in range(60)) + "."
    headline = derive_last_headline(long_last)
    assert headline is not None and len(headline) <= HEADLINE_CAP and headline.endswith("…")
    assert headline.startswith("word0 ")
    assert derive_last_headline(long_last.removeprefix("2026-11-16, ")) == headline
