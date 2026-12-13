---
type: spec
project: keisaku
contract: 1
status: living
---

# The state-summary contract

Keisaku's hot layer reads exactly one thing per project: **a state-summary block at a known path**. This document is the parser specification for that block: what the closeout ingest accepts, how it maps what it finds, and how it degrades on everything else. The parser (`src/keisaku/ingest/closeout.py`) implements this document, and its tests cite the clauses by number.

**Relationship to the Ho System.** The Ho System defines the block on its side: every ho close and every session end refreshes it, and the project's Kamae 6 State Memory (`ho-process/kamae-6-<slug>-state-memory.md`) is its fixed home. The Kamae 6 is therefore the usual instance of this contract, not its definition. A project that keeps its block elsewhere satisfies the contract by declaring the file in its manifest entry (C8). If the Ho System changes the block's shape, this document and its parser are what must change with it.

**Privacy.** Everything read under this contract is private-face: `state.*` feeds the dashboard, the command line, and agents, never the portfolio feed. `stage` reaches the feed only as the coarse `status_bucket`. The block stays private wherever it is kept. Keisaku also reads some of a project's files for public fields: the README for the name and links, `metadata/description.md` for the descriptions, the licence and the package manifests for the licence, stack, and tags. Each of those readers takes every block out of the file first (the token's line and its bullet run, per C2), so a `contract_path` that names one of those files, or a file that links to the Kamae 6, gives the block's text to the hot layer alone.

## The clauses

### C1 — Token

The block opens with the literal token `**STATE-SUMMARY**` on its own line. The **first** occurrence in the file is the block (the discipline refreshes the block in place at the top, so the top one is the fresh one). Further occurrences are noise: counted and flagged `multiple-blocks: <n>`, never parsed. A found file with no token yields no block and `token-missing` (C11).

### C2 — Block extent and bullet grammar

The block is the contiguous bullet run following the token line. A bullet is a flush-left line of the form:

```
- **LABEL** — value
```

with an em dash as the separator. A bullet's value continues across wrapped lines: non-empty **indented** lines following it that do not start a new bullet belong to its value, joined with single spaces. Blank lines within the run are style, not structure (some files blank-separate their bullets) and are tolerated anywhere; a blank line ends only a wrapped continuation. The block ends at the first flush-left line that is not a contract bullet: a heading, a rule, prose, an unlabeled bullet, or another token.

### C3 — Labels: verbatim, ordered, lenient

Four labels, verbatim, in canonical order: `COMPLETED`, `NEXT`, `ACTION ITEMS / BLOCKS`, `PROJECT LIFECYCLE`.

- A **missing** label yields a null field and `missing-label: <LABEL>`.
- Labels present but **out of canonical relative order** are still read (labeled values are unambiguous) and flagged `labels-out-of-order`.
- **Unknown** labels are ignored silently: noise tolerance around the contract, not part of it. A mistyped canonical label surfaces as its `missing-label` flag.
- A **duplicated** canonical label keeps its first occurrence.

### C4 — COMPLETED → `state.last`

The value, verbatim.

### C5 — NEXT → `state.next`

The value, verbatim.

### C6 — ACTION ITEMS / BLOCKS → `state.holdup`, three shapes

The Ho System defines the value's own grammar: write `none` when clear, and say `BLOCKED: …` loudly when blocked. The mapping follows it, checked in this order:

1. **Blocked.** The value contains `BLOCKED:`: `holdup` is the text from the first `BLOCKED:` to the end of the value. Checked first, so a block buried behind a "none blocking" lead is never nulled. Burying a block is what the discipline forbids, and the parser does not reward it.
2. **Clear.** The value's first word is `none` (case-insensitive; leading punctuation and backticks tolerated): `holdup` is null. Prose after a clear declaration is commentary on open items, not a holdup.
3. **Open items.** Anything else: `holdup` is the full value, carried. Nulling authored open-items prose would assert all-clear where the author declared open work. A consumer tells a hard block by the preserved `BLOCKED:` prefix.

**A hard block is the holdup's first word.** A consumer reads `blocked` as true when the holdup's first word is `BLOCKED`: case-sensitive, followed by `:`, whitespace, a dash, or the end. `BLOCKED:` is the contract's form. Any other recognised form (`BLOCKED on …`, `BLOCKED — …`) still reads blocked, and is flagged `blocked-wording: <first 20 characters of the holdup>` so the source gets normalised. The holdup's carry is unchanged: shape 1 still cuts from the first `BLOCKED:` anywhere in the value, and a non-colon form is recognised only at the head of the holdup, which under shape 3 is the head of the value. A word that merely contains or mentions it (`BLOCKEDX`, `Blocked on`, `No BLOCKED condition known.`, `**BLOCKED**`) is not a block.

### C7 — PROJECT LIFECYCLE → `state.stage`

The first vocabulary word (`kamae`, `dev`, `beta`, or `production`) found in the value. Backticks, parentheticals, and trailing prose are tolerated: `` `production` — v1.0.0 shipped`` reads as `production`. No vocabulary word gives a null stage.

### C8 — The known path

Resolution order per project:

1. The manifest entry's `contract_path` (relative to the project root), when declared. A declared path whose file does not exist yields no block and `contract-file-missing: <path>`. A declaration is authoritative; there is no fallback to the glob.
2. Otherwise the canonical Kamae 6 glob, `kamae-6-*-state-memory.md`, first match sorted, searched in `ho-process-private/` and then `ho-process/`. A project using the nested-private posture keeps its canonical process documents in `ho-process-private/`, and any `ho-process/` beside it is a public derivative, so the private one is read when it exists.
3. Neither gives no block and `no-contract-source`.

A file found either way that cannot be read as UTF-8 text (a folder in its place, no permission, other bytes) yields no block and `contract-file-unreadable: <path> (<reason>)`.

### C9 — `state.as_of`

The block carries no date, so `as_of` derives from the contract file. When git holds the file as committed, with no change since (`git status --porcelain -- <file>` prints nothing), `as_of` is the date of the last commit touching it (`git log -1 --format=%cs -- <file>`): a clean file's mtime is only when it was checked out, and a fresh clone would otherwise date every block today. Otherwise it is the **newer** of that date and the file's filesystem mtime as an ISO date, because uncommitted edits are the freshest truth; either source alone when the other is absent (an untracked or ignored file, a tree with no `.git`, a synced copy); no date at all only when both are. No parsed block means no `as_of`. An mtime that counts and is later than today is flagged `as_of-in-future: <date>` (a clock skew or a copied file); the value still flows, and the parser never clamps it.

This reads four real shapes correctly: a fresh clone or checkout, whose files all carry the moment they were written out; a Kamae 6 edited after its last commit (uncommitted edits are the freshest truth); an ignored Kamae 6 that git knows nothing about; and a copy synced to another machine with no `.git` at all, whose sync tool preserves mtimes.

The limitation: a fresh clone or checkout sets mtime to now, so `as_of` can read newer than the block's truth on a machine that has just cloned. The failure runs toward "fresher than real" (a `stale` flag suppressed on that machine until the next commit moves `last_updated`) and is bounded to the moment of the clone. It is accepted, because reading git alone would mis-date every ignored and synced file permanently.

### C10 — The staleness model

A project's hot state is **stale** when `state.as_of` predates the record's `last_updated`: commits landed after the block last moved. Staleness is computed by consumers at read time and never stored. So is `age_days`, the whole days between `as_of` and today, which a projection computes when it is emitted.

`last_updated` is the project's last commit **except bookkeeping**. The derivation excludes `.keisaku.json`, `metadata/description.md`, `ho-process/`, and `ho-process-private/` by pathspec, relative to the project's directory. Keisaku's state-file commits, a description edit, and a Kamae 6 or ho-document commit do not read as the project moving, so `stale` means product code moved after the Kamae 6 last did. A project whose every commit is bookkeeping derives no `last_updated` and is never stale. `state.as_of` is never persisted: the record carries `last_updated`, and `as_of` comes from the live parse at read.

### C11 — Degradation: never raise, never invent, always flag

A broken *source* is never an error. The record still emits, hot fields are null where the source failed, and every degradation is flagged as a contract issue, a short greppable string:

`token-missing` · `multiple-blocks: <n>` · `missing-label: <LABEL>` · `labels-out-of-order` · `contract-file-missing: <path>` · `contract-file-unreadable: <path> (<reason>)` · `no-contract-source` · `as_of-in-future: <date>` · `blocked-wording: <first 20 chars>`

These flags are not persisted. The state file carries no hot layer, and these flags are cut from the block's text (`blocked-wording` quotes it). Every reader takes them from the live parse into `_keisaku.contract_issues`, beside the persisted flags of other contracts (the description contract's).

The parser composes nothing: the author's text is the fact, and the parser only classifies it.

## Not implemented: a stage for a project with no block

A project with no block could, in principle, have its `stage` derived some other way. No honest source exists (deriving a stage from activity or directory shape is invention), so a blockless project's stage stays null and `no-contract-source` does the prodding.

## Versioning

`contract: 1` in this document's frontmatter. The parser and this document move together. A change to the block's shape bumps the contract version. A change to a derivation clause that leaves the block's shape untouched does not.
