---
type: spec
project: keisaku
spec: 1
status: living
---

# The status projection — `aggregate/status.json`

One of the three projections keisaku writes beside the manifest. `full.json` is every record with every field, for the dashboard and agents. `public.json` is the portfolio feed (`docs/portfolio-feed.md`). `status.json` is one row per project for an always-on consumer: a wall display, a notifier, a push to a phone. The agent face's overview rows are built by the same function (`status_row`), so an agent's answer and a status display read the same fields.

## Face: private

The file carries the hot layer: `next`, `holdup`, `headline`, and the last layer (`last`, `last_headline`, `last_date`). That is private text, so `status.json` is a private face, the same class as the dashboard. It belongs on the operator's own machines, read behind whatever access control the consumer already has. Nothing in it is shaped to a particular consumer; a consumer that wants another shape translates in its own step.

## Membership

Every project the manifest names, in manifest order. Visibility is ignored: private is a verdict about the feed, not about whether a project exists. A companion keeps its own row. A project whose folder is missing has no row; the drift report flags `missing-root`. Nor has one whose path is not a folder (a file stands there) or names a folder keisaku cannot read; the drift report flags `unusable-root` with the reason, and the other projects are read as usual.

## Feed: hot live, cold persisted

For each project, the persisted `.keisaku.json` supplies the cold facts and the judgments. The state-summary block is read again at emit time (`docs/state-summary-contract.md`) and becomes the row's hot fields. The `headline` is derived from the live NEXT unless the record carries an authored headline. The closeout contract's flags come from the live parse; other contracts' flags (the description contract's) come from the file.

No git walk happens here, so the projection works against a synced copy of a project where `.keisaku.json` is present and `.git` is not: cold from the file, hot from the block.

A project with no readable state file still gets a row, the **pending row**: its id (the manifest's `id`, else its folder's name in kebab-case), its folder's name as `name`, its hot layer read live, and everything else null. The drift report flags `missing-state-file`; a refresh fixes it. A read-only project's record is derived fresh at every read, so it has a full row and carries no judgments.

## Shape

The envelope:

| Key | Meaning |
|---|---|
| `keisaku` | The spec number, an integer. |
| `generated_at` | When this emit composed: local time, ISO 8601 to the second. |
| `works` | One row per member, in manifest order. |
| `drift` | The full drift report: `missing`, `stale`, `contract_flags`, `levels`, `graph`, each a list of greppable strings. |
| `chains` | Each project's Kamae chain, keyed by id (below). |

Each row has **twenty-four keys, always present, in this order**. Nulls are allowed, so a consumer never has to probe for a key.

| Key | Source | Notes |
|---|---|---|
| `id`, `name` | the persisted record | A judged id or name included. |
| `stage` | the live block | `kamae`, `dev`, `beta`, `production`, or null. |
| `family` | the manifest's families | Stamped at compose. |
| `family_name` | the manifest's families | The family's `name`; null when the project has no family. |
| `types`, `themes` | the persisted record | The type and theme judgments, each a list of up to three ids; for a companion of a project, its parent's. Empty when unset. An id the manifest's vocabulary does not declare is dropped. |
| `door` | the persisted record | The door judgment; for a companion of a project, its parent's door. Null when unset or when the id is not in the manifest's declared doors. |
| `featured` | the persisted record | The judgment that the project may introduce its door: `true`, `false`, or null when unjudged. |
| `companion_of` | the manifest entry | The companion's target exactly as declared: a project id or `family:<id>`. Null for a project that is not a companion. |
| `role` | the manifest entry | The companion's role: `live`, `demo`, `sales`, or `informational`. Null when `companion_of` is. |
| `visibility` | the persisted record | The feed gate resolved: `public` only when the project would enter the feed on its own judgment. Absent reads `private`; a companion is always `private`. |
| `headline` | the live NEXT, or authored | At most 140 characters. Null when NEXT is. |
| `last` | the live block | COMPLETED, verbatim. |
| `last_headline` | computed from `last` | A leading ISO date and the separator after it removed, then the headline rule (first sentence, marks stripped, at most 140 characters at a word boundary). Null when `last` is null or empty. |
| `last_date` | computed from `last` | The ISO date `last` begins with (after marks are stripped), else the first ISO date in its first sentence; a real calendar date or null. |
| `next`, `holdup` | the live block | Verbatim. |
| `blocked` | the live holdup | `true` when its first word is `BLOCKED` (the state-summary contract's rule; a form other than `BLOCKED:` also flags `blocked-wording`), `false` when a block was parsed and it is not, null without a block. |
| `as_of` | the live block | An ISO date: the state-summary file's last commit when it has no uncommitted change, else the newer of that commit and its modification time (the state-summary contract's C9). |
| `age_days` | computed at emit | Whole days from `as_of` to today; null without `as_of`. |
| `stale` | computed at emit | `as_of` earlier than `last_updated`; null without both. |
| `last_updated` | the persisted record | The project's last commit, keisaku's bookkeeping excluded (`.keisaku.json`, `metadata/description.md`, the Ho process folders), so `stale` means the product moved after the state-summary block did. |
| `contract_issues` | the live closeout flags and the persisted others | A list of greppable strings. Besides the state-summary and description contracts' flags, a project whose name fell back to its folder's name carries `readme-missing` (no `README.md`), `readme-unreadable` (not readable as UTF-8 text), or `readme-no-heading` (no `# ` heading), and a shallow clone carries `history-shallow`, its `created` left absent because its oldest commit is where the clone was cut. |

`age_days`, `stale`, `last_headline`, and `last_date` are never stored anywhere; they are computed when the projection is emitted. `blocked` is a compose-time view and never persisted either.

### The last layer

A leading date is read on the mark-stripped line, so `*2026-11-14, one long session.*` begins with one. It must end at whitespace, `:` `;` `,` `.`, a dash, or an arrow (`2026-11-16T10:00` and `2026-11-16-2` are not leading dates). A range tail (`2026-11-14 → 16`, `2026-07-17/18`, an unspaced en-dash span) goes with it, and `last_date` stays the first day. A token that is not a calendar date is neither stripped nor reported. The fallback date is the first date-shaped token in the first sentence; if that token is not a real date, `last_date` is null and the search stops there. A date in a later sentence is never reported. The rule lives in `headline.py`, sharing the headline's trim.

### Companions

A companion is a site that sells, demos, or explains another project (or a family). Its manifest entry declares `companion_of` and `role`, and nothing else about the relation is stored. A companion keeps its own row, with its own state-summary block, stage, staleness, and headline. In `full.json` and `public.json` compose places its primary link on the parent's `links` (or the family's), never in the parent's state file.

## The chains

The dashboard's chain pane reads a project's process folder: `ho-process-private/` when the project keeps one, else `ho-process/`. Each entry of `chains` holds:

| Key | Meaning |
|---|---|
| `docs` | The Kamae documents, `K1`, `K2`, `K3` (the README), `K4`, `K6`, each a path relative to the project's folder, or null when not found or when more than one file matches. |
| `hos` | Every ho the overview plans or a ho document describes, in address order: `id`, `title`, `status`, `path` (its document), `plan` (the overview that plans it), `commit`, `phase`, and `tasks` (each `n`, `title`, `path`, and `inside`, true when the task is specified inside the ho document rather than in its own file). |
| `process` | The process folder, relative to the project's folder. |
| `roadmap_known` | True when the overview lists its hos in a structured `roadmap:` that read cleanly. |
| `source_known` | True when the process folder was found and read. |
| `issues` | What could not be read, one sentence each. |

Every path is relative; the projection never names a folder on the machine. A project whose id more than one manifest entry carries has no chain. Text from a state-summary block never becomes part of a chain: every document loses its blocks before anything is read from it.

## Writing it

`emit_projections` writes `full.json`, `public.json`, and `status.json` into the projections folder, `aggregate/` beside the manifest. Each file is written to a temporary file in the same folder and moved into place, so a reader never sees a half-written projection, and each lands readable by other users on the machine. Keisaku never writes the folder into a read-only project.
