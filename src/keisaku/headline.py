"""The headline: one line derived from `state.next`.

A NEXT pointer is written for a person picking a build back up, and it can
run to hundreds or thousands of characters. A consumer of the hot layer wants
one row. The headline is that row, derived and never synthesized: markdown
marks stripped, whitespace collapsed, the first line, the first sentence
within it, capped at `HEADLINE_CAP` characters on a word boundary with an
ellipsis. A placeholder NEXT (`unset`) yields that word; `None` when there is
no NEXT or nothing survives stripping. The author's text is the fact; this
only trims it.

Ownership is override (an authored headline beats the derived one) and the
face is private, because it summarizes private hot text. This module is the
single home of the rule.

**The last layer.** The same rule heads COMPLETED: `derive_last_headline`
strips a leading ISO date first (a COMPLETED line often opens with the day the
work closed), then trims exactly as `derive_headline` does. `derive_last_date`
reports that leading date, or else the first ISO date in the first sentence
(`ho-05 closed (2026-03-16, …)`), validated as a real calendar date. Both are
read-time views, computed at emit and never persisted.
"""

import re
from datetime import date

# One dashboard row at monospace width, one tile line on a small display,
# and a length people already read as a headline.
HEADLINE_CAP = 140
_ELLIPSIS = "…"

# Images first (an alt text is not prose for a headline either), then links to
# their text, then emphasis, code, strikethrough, headings, list markers.
_IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_WIKILINK = re.compile(r"\[\[([^\]|]*)(?:\|([^\]]*))?\]\]")
_STRONG = re.compile(r"(\*\*|__)(.+?)\1")
_EM_STAR = re.compile(r"\*(\S(?:.*?\S)?)\*")
# Underscore emphasis only at word edges: `snake_case` and `a_b_c` stay whole.
_EM_UNDERSCORE = re.compile(r"(?<!\w)_(\S(?:.*?\S)?)_(?!\w)")
_CODE = re.compile(r"`([^`]*)`")
_STRIKE = re.compile(r"~~(.+?)~~")
_LEAD_MARKS = re.compile(r"^(?:#{1,6}\s+|[-*+]\s+|\d+[.)]\s+)+")
_WHITESPACE = re.compile(r"\s+")
# A sentence terminator: `.`, `!` or `?` followed by whitespace or the end.
# `v1.0` and `public.json` survive because nothing follows their dot but text.
_TERMINATOR = re.compile(r"[.!?](?=\s|$)")
# Abbreviations whose trailing period is not a sentence end. Checked against
# the token the terminator closes, case-insensitively.
PROTECTED_ABBREVIATIONS = frozenset({"e.g.", "i.e.", "etc.", "vs.", "cf.", "no.", "approx."})
_WORD = re.compile(r"\w")
# An ISO calendar date as a token: not glued to a digit or a dash on either
# side, so `12026-11-16` and `2026-11-16-2` are not dates.
_ISO_DATE = re.compile(r"(?<![\d-])\d{4}-\d{2}-\d{2}(?![\d-])")
# A leading date and the separator run after it (`2026-11-14, `, `2026-09-16: `,
# `2026-11-08 — `; em dash, en dash, arrow). The date must end at a separator or
# the end of the text, and a dash run never swallows a following digit
# (`2026-11-16-2` is no date). A range tail is part of the leading date
# (`2026-11-14 → 16`, `2026-07-17/18`, an en-dash span), so the headline never
# opens on the range's far end; the last date stays the day the text begins with.
_RANGE_TAIL = r"(?:\s*\u2192\s*|/|\u2013)(?:\d{4}-\d{2}-\d{2}|\d{2}-\d{2}|\d{1,2})(?![\d-])"
_LEADING_DATE = re.compile(
    rf"^(\d{{4}}-\d{{2}}-\d{{2}})(?!-\d)(?:{_RANGE_TAIL})?(?:$|[\s:;,.\u2014\u2013\u2192-]+)"
)


def strip_marks(text: str) -> str:
    """Markdown marks reduced to their text; whitespace collapsed; one line."""
    text = _IMAGE.sub(lambda m: "", text)
    text = _LINK.sub(r"\1", text)
    text = _WIKILINK.sub(lambda m: m.group(2) or m.group(1), text)
    text = _STRONG.sub(r"\2", text)
    text = _EM_STAR.sub(r"\1", text)
    text = _EM_UNDERSCORE.sub(r"\1", text)
    text = _CODE.sub(r"\1", text)
    text = _STRIKE.sub(r"\1", text)
    lines = [_LEAD_MARKS.sub("", line.strip()) for line in text.splitlines()]
    first = next((line for line in lines if line.strip()), "")
    return _WHITESPACE.sub(" ", first).strip()


def first_sentence(text: str) -> str:
    """The first sentence of a one-line text, terminator kept; the whole text
    when no terminator closes a sentence. A period closing a protected
    abbreviation (`e.g.`, `vs.`) is not a terminator."""
    for match in _TERMINATOR.finditer(text):
        end = match.end()
        token = text[:end].rsplit(" ", 1)[-1]
        if token.lower() in PROTECTED_ABBREVIATIONS:
            continue
        return text[:end]
    return text


def cap(text: str, limit: int = HEADLINE_CAP) -> str:
    """Truncate at a word boundary so the result (ellipsis included) fits `limit`."""
    if len(text) <= limit:
        return text
    head = text[: limit - len(_ELLIPSIS)]
    if " " in head:
        head = head.rsplit(" ", 1)[0]
    return head.rstrip(" ,;:—-") + _ELLIPSIS


def _head(line: str) -> str | None:
    """The shared trim: first sentence, capped; None when no word survives."""
    if not _WORD.search(line):
        return None  # nothing, or only punctuation residue (`**`, `...`)
    return cap(first_sentence(line))


def derive_headline(next_text: str | None) -> str | None:
    """`state.next` to its headline, or None when there is nothing to head."""
    if next_text is None:
        return None
    return _head(strip_marks(next_text))


def _valid_iso(token: str) -> str | None:
    """`token` when it is a real calendar date (`2026-02-30` is not), else None."""
    try:
        return date.fromisoformat(token).isoformat()
    except ValueError:
        return None


def strip_leading_date(text: str) -> str:
    """`text` without a leading ISO date and the separator run after it. A
    date-shaped token that is not a real date is not a date: left in place."""
    matched = _LEADING_DATE.match(text)
    if matched is None or _valid_iso(matched.group(1)) is None:
        return text
    return text[matched.end() :]


def first_iso_date(text: str) -> str | None:
    """The first ISO-date token in `text`, if it is a real date; None when
    there is no token or the first one is not a real date (never searches on
    past an invalid one)."""
    matched = _ISO_DATE.search(text)
    return _valid_iso(matched.group(0)) if matched else None


def derive_last_headline(last_text: str | None) -> str | None:
    """`state.last` to its headline: marks stripped, a leading date removed,
    then the headline trim. None when there is nothing to head."""
    if last_text is None:
        return None
    return _head(strip_leading_date(strip_marks(last_text)))


def derive_last_date(last_text: str | None) -> str | None:
    """The date COMPLETED carries: the ISO date it begins with (read after
    marks are stripped, so `**2026-11-14, …**` begins with one), else the first
    ISO date in its first sentence; None when neither is a real date."""
    if not last_text:
        return None
    line = strip_marks(last_text)
    if strip_leading_date(line) != line:
        return first_iso_date(line)  # the leading date is the first one
    return first_iso_date(first_sentence(line))
