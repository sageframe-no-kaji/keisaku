"""The description ingest: `metadata/description.md` per the description
contract (`docs/description-contract.md`, clauses D1 to D7).

A pure parse: the first paragraph becomes `short_description`, the following
paragraphs become `substantive_description` items (D3 to D5). The parser takes
what is declared verbatim; it never invents and never truncates. Absence is
silent (D7: the description is enrichment, not drift); an empty or unreadable
file flags.
Both fields land as override-class derived defaults (D6), recorded by the
derivation so a judgment keeps beating the file.
"""

import re
from dataclasses import dataclass, field
from pathlib import Path

from keisaku.ingest.addresses import without_secret_addresses
from keisaku.ingest.closeout import without_state_summary

DESCRIPTION_RELPATH = Path("metadata/description.md")

# A frontmatter block: a `---` line first, then the fewest lines (none at all
# included) up to the next `---` line, which may end the file. Both
# quantifiers are lazy, so the block closes at the first closing line.
_FRONTMATTER = re.compile(r"\A---[ \t]*\n(?:.*?\n)??---[ \t]*(?:\n|\Z)", re.DOTALL)


@dataclass
class DescriptionParse:
    """One project's parsed description. `source` is None when no file exists
    (D7: silent); `issues` carries the degradation flags.
    """

    short: str | None = None
    substantive: list[str] = field(default_factory=list)
    source: Path | None = None
    issues: list[str] = field(default_factory=list)


def _paragraphs(body: str) -> list[str]:
    """Blank-line-separated paragraphs; `#` heading lines are apparatus (D3).
    A paragraph's internal line breaks join with spaces.
    """
    kept = [line for line in body.splitlines() if not line.lstrip().startswith("#")]
    paragraphs: list[str] = []
    current: list[str] = []
    for line in kept:
        if line.strip():
            current.append(line.strip())
        elif current:
            paragraphs.append(" ".join(current))
            current = []
    if current:
        paragraphs.append(" ".join(current))
    return paragraphs


def parse_description(entry_root: Path) -> DescriptionParse:
    """Parse a project root's `metadata/description.md` (D1). Frontmatter is
    tolerated and consumed for nothing (D2), a state-summary block is never
    description (D3), and an address with credentials loses them or is
    dropped (`without_secret_addresses`), as in every harvested text.
    """
    path = entry_root / DESCRIPTION_RELPATH
    if not path.exists():
        return DescriptionParse()
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return DescriptionParse(source=path, issues=["description-unreadable"])
    body = without_secret_addresses(without_state_summary(_FRONTMATTER.sub("", text, count=1)))
    paragraphs = _paragraphs(body)
    if not paragraphs:
        return DescriptionParse(source=path, issues=["description-empty"])
    return DescriptionParse(short=paragraphs[0], substantive=paragraphs[1:], source=path)
