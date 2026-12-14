---
type: spec
project: keisaku
status: living
---

# The agent face — `keisaku mcp`

An MCP server over stdio: the way an agent reads your projects. An agent session gets a project's whole current state, hot and cold, in one tool call instead of reconstructing it from the repository, and it writes judgments through the same path every other face uses.

This face serves the **private** picture: state-summary blocks, provenance, operational edges. It is for your own agents, on your own machine: local, one user, stdio only. The public feed is a different file (`aggregate/public.json`, `docs/portfolio-feed.md`); nothing this server returns becomes public by being served.

## Registration

The server is the command `keisaku mcp`. An MCP client starts it and talks to it over stdin and stdout. It finds the manifest the way every command does (`--manifest`, then `KEISAKU_MANIFEST`, then `./keisaku.yaml`, then `~/.config/keisaku/keisaku.yaml`); a client starts servers in a folder of its own choosing, so name the manifest or keep it in `~/.config/keisaku/`. With no manifest found, the command says where it looked and exits before serving.

Claude Code, for every project:

```sh
claude mcp add keisaku --scope user -- keisaku mcp --manifest ~/code/keisaku.yaml
```

The JSON form most other clients read:

```json
{
  "mcpServers": {
    "keisaku": {
      "command": "keisaku",
      "args": ["mcp", "--manifest", "/home/you/code/keisaku.yaml"]
    }
  }
}
```

When keisaku is installed in a project environment rather than on your path, start it through that environment, for example `uv run --directory /path/to/keisaku keisaku mcp`.

The manifest is read again at every tool call, so an edit to it is picked up without restarting the server.

## Reads: current truth, nothing persisted

Every read derives what it returns at the moment of the call, so an agent always reads current truth. Reads are pure: no state file is written, and no project's working tree is touched. The drift report still flags the gaps in the *persisted* records (a missing or out-of-date `.keisaku.json` is what a `keisaku refresh` should fix) even while the read serves the fresh derivation.

## Answering "what's the status of X" and "what needs me"

An overview row is a `status.json` row: the same fields, built by the same function (`status_row`), so an agent's answer and a status display read the same facts (`docs/status-projection.md`). Answer with one line per project:

```
name — stage — headline
```

qualified by `blocked`, `stale` and `age_days` ("blocked", "stale", "3 days"). Quote the raw `next` and `holdup` only when asked for detail. `needs_me()` answers "what needs me"; `overview()` is the whole picture; `work_state(id)` is one project in depth.

A row whose `companion_of` is set is a companion: a site that sells, demos, or explains another project, its `role` saying which. Mention it under its parent (`lantern — beta — …; its site lantern-site — dev — …`), never as a project of its own. A `family:` target (`family:lantern-family`) means the companion explains the whole family. The server's own instructions say all of this, so a client that reads them needs nothing from this page.

## Tools

### `overview()`

Every project at a glance, the map to start from. One row per manifest project, exactly a `status.json` row, in manifest order, with every key present (`id`, `name`, `stage`, `family`, `family_name`, `types`, `themes`, `door`, `featured`, `companion_of`, `role`, `visibility`, `headline`, `last`, `last_headline`, `last_date`, `next`, `holdup`, `blocked`, `as_of`, `age_days`, `stale`, `last_updated`, `contract_issues`). No `_keisaku`; provenance stays in `work_state`. Beside the rows: `families` (each family as the manifest declares it, with the links its companions put on it), `drift`, `counts` (`records`, `works` for the rows, `edges`, `drift`), and `generated_at`.

Every project is derived fresh. That differs from `status.json`, which lays the live hot layer over the persisted cold record. Every hot field agrees for the same input; the cold fields (`last_updated`, and `stale`, which reads it) can differ where a project's `.keisaku.json` lags its git history, and there the overview is the current one.

### `needs_me()`

What needs you: the overview's rows that are `blocked`, `stale`, or touched in the last 14 days (`age_days` of 14 or less), ordered blocked first, then stale, then the newest `as_of`, with ties in manifest order. Returns `works` (status rows), `count`, `window_days` (14), and `generated_at`. Derived fresh.

### `work_state(work_id)`

One project's whole current state in one call; the call to make before working on a project. Returns:

- `work`: the complete record, with the hot state (`state.stage`, `last`, `next`, `holdup`, `as_of`), the cold facts, the judgments, and the `_keisaku` provenance. A companion's record carries `companion_of` and `companion_role`, stamped from the manifest and never persisted; a parent's `links` carry the links its companions put on it.
- `status`: the status fields for this project (`headline`, `last_headline`, `last_date`, `blocked`, `age_days`, `stale`), from the same row builder as the overview.
- `edges`: the project's edges in both directions, inferred mirrors marked.
- `drift`: the drift items that name this project.

The asked-for project is always derived fresh, a project registered but not yet refreshed included (it is found by the id its derivation gives it, as `overview()` finds it); every other project is read from its state file. That is sound because relationships are judgments: a state file carries its project's declared edges exactly as a fresh derivation would. An unknown id is an error that points at `overview()`.

### `graph(work_id=None)`

The relationship graph: the edge list (the whole graph, or the edges touching one project), the families, and the graph's drift flags (edges to unknown projects, duplicate ids, companion problems, and what the feed had to withhold). Operational edges are included; this is a private face.

Two edge types exist only in this view: `companion_of` (companion to parent, from the manifest) and its inferred mirror `has_companion` (parent to companion). Both are operational and computed when the projections are composed; neither can be declared in a record's `relationships`, because the manifest is the one home of that relation. A companion of a family has no edge: the relation lives in its row's `companion_of` and in the family's `links`.

### `drift()`

The full drift report, derived fresh: `missing` (sources keisaku could not read, state files not yet written, and state files a refresh will not rewrite), `stale` (a state-summary block older than the project's last change), `contract_flags` (a malformed or degraded state-summary block or description, or a README that gave no name), `levels` (a type, theme, or door id the manifest does not declare), and `graph`, plus a total `count`. What needs attention.

### `set_editorial(work_id, field, value)`

Write one judgment into the project's state file, its one home. The ownership map, read off the record's schema, is the whole permission model:

- **editorial** fields (`importance`, `hero`, `images`, `visibility`, `prominent`, `availability`, `usage`, `types`, `themes`, `door`, `featured`, `relationships`, `extra`, …) accept writes.
- **override** fields (`name`, `created`, `tags`, `links`, the descriptions, `in_production`, `headline`, …) accept writes: a judgment beats the derived default, and the derived default stays recorded in `_keisaku.derived_defaults`, so the difference is visible.
- **derived** fields refuse writes. The refresh owns them, and a value written by hand would be overwritten.

The manifest's rules apply too. Type, theme, and door ids must be ones the manifest declares, when it declares any; a project takes at most three types and three themes. A read-only project is never written. An id that more than one registered project answers to is refused, because the write cannot tell which project was meant; give one of them another id first. So is a write to `id` that would give the project an id another registered project already answers to, and a `relationships` value with an edge whose `target` or `articulated_in` names an id more than one registered project answers to (an id no project answers to is still written, and flagged as a dangling edge). The id is resolved against the manifest as it stands on disk at the moment of the write, under the manifest's lock. Between a change to a project's declared `id` and the next refresh, its state file carries the old id while the live read gives the new one: a write by either is refused, before anything is written, with the instruction to run `keisaku refresh`. A project answers to the id a record in its state file carries, to the id the live read gives it (which `overview()` and `work_state()` show), and, while it has no readable record or its folder cannot be read, to the id it is registered under; the same rule decides what `work_state()` shows for an id. A companion takes no `visibility`, and a companion of a project takes its door, types, and themes from its parent.

`value` is JSON, so structured fields such as `relationships` take their full shape. `null` or an empty list withdraws the judgment, which is then absent until judged again. `id` and `name`, which every record carries, fall back instead to the identity the derivation gives the project: the manifest entry's `id` when it declares one, else what the last refresh derived, else, for a record no refresh has written, a fresh derivation's. The value is recorded as derived, so from then on the field follows its source again: a changed README heading, folder or declared `id` reaches it at the next refresh and at once in a live read. A refresh records a declared `id` as derived in the same way, so changing the declaration is enough unless someone judged the id; a state file written before declarations were recorded this way keeps an earlier declared id after the declaration changes, `drift()` names it (`declared-id-not-carried`), and withdrawing its id judgment gives it the declared one. Values are validated through the full record model, so bounds and shapes are enforced (`importance` is 1 to 10; an edge must be a legal edge), and a value holding a key the model does not declare (inside a link, an image or an edge) is refused rather than written without it. A state file that a rewrite would not reproduce whole, because someone wrote a key or a value into it that keisaku does not read as written, is never rewritten: the write is refused, the file is left as it was, and `drift()` names it. The project must have a state file, so refresh it once before its first judgment. Returns the project's fresh `work_state`, the write included, under the id the project carries after the write: a write to `id` answers with the new id, and a withdrawal of `id` with the id it falls back to.

The write changes the state file only. Committing it is yours to do.

## Where the prose comes from

`short_description` and `substantive_description` derive from the project's own `metadata/description.md` when it has one (`docs/description-contract.md`). A judgment written to the state file, through `set_editorial` or otherwise, beats the file's derived default.
