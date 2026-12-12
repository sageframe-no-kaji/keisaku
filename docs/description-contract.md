---
type: spec
project: keisaku
contract: 1
status: living
---

# The description contract — `metadata/description.md`

**Contract 1.** Keisaku's second format contract, beside the state-summary contract (`docs/state-summary-contract.md`). Normative: a change to the parser's behaviour goes through this document first, and tests cite its clauses.

## What it is

A small markdown file each project carries about itself: one sentence saying what it is, then a few paragraphs saying it fully. Keisaku derives both into the record (`short_description`, `substantive_description`), so the prose reaches agents, the dashboard, and the portfolio feed without anyone typing it twice. It lives where the work lives, versioned with the code it describes.

## Clauses

- **D1 — Home.** `metadata/description.md` at the project root, as the manifest entry names it. For a project that lives in a subdirectory of a larger repository, the root is that subdirectory (`apps/diary/metadata/description.md`), so each project describes itself.
- **D2 — Frontmatter.** An optional YAML frontmatter block is tolerated and consumed for nothing: a `---` line at the very top, through the next `---` line, an empty block (two `---` lines together) included. Absent or unparseable frontmatter never invalidates the body. A file that holds only frontmatter is empty (D7).
- **D3 — Structure.** The body is blank-line-separated paragraphs. Lines beginning with `#` are apparatus (headings) and are ignored. A paragraph's internal line breaks join with spaces. A state-summary block in the file is never description: its token line and bullet run (state-summary contract C2) are taken out before the paragraphs are read, and the paragraphs on either side of it stay apart. The block is private, and both description fields are public. An address with credentials never reaches either field: an address loses its user information, and one that carries a query or a parameter-shaped fragment is dropped from its paragraph (the portfolio feed's "Credentials in a derived address").
- **D4 — The one-liner.** The first paragraph is the one-sentence description and derives `short_description`. It should be one sentence; the parser takes it verbatim either way, apart from D3's removals. Keisaku prods; it never invents or truncates.
- **D5 — The full description.** Every following paragraph derives one item of `substantive_description`, a list of paragraphs. Four to six sentences across one or more paragraphs is the intended weight.
- **D6 — Ownership.** Both fields are **override-class**: the file provides the derived default, and a judgment written in the state file (by hand or through an editorial write) beats it, with the drift visible in `_keisaku.derived_defaults`. To let the file rule again, remove the state-file value once; the derivation takes over at the next refresh.
- **D7 — Absence and emptiness.** No file means no default and no flag: the description is enrichment, not drift. A file that exists but derives nothing flags `description-empty` in `_keisaku.contract_issues`, and one that cannot be read at all (a folder in its place, no permission) flags `description-unreadable`.

## Complete example

`metadata/description.md`:

```markdown
# lantern — description

A desk lamp controller that dims when the reader stops reading.

Lantern watches page turns through a small camera and fades the lamp after a
quiet interval. It runs on a single-board computer beside the desk, keeps no
images, and exposes its fade curve as a small configuration file.
```

Derives:

```json
{
  "short_description": "A desk lamp controller that dims when the reader stops reading.",
  "substantive_description": [
    "Lantern watches page turns through a small camera and fades the lamp after a quiet interval. It runs on a single-board computer beside the desk, keeps no images, and exposes its fade curve as a small configuration file."
  ]
}
```

## Writing one

Voice: catalogue register. Say what the work is and does, in the present tense, without marketing. The one-liner must stand alone on a card; the full description should tell someone technical what the thing actually is in four to six sentences.
