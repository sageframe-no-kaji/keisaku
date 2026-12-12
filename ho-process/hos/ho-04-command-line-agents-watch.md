---
created: 2026-12-12
status: in-progress
type: ho-document
project: keisaku
ho: "04"
kamae: 5
title: Command line, agents, watch
---

# Ho 04 — Command line, agents, watch

Port the three faces that need no browser. After this ho a person can install keisaku, name their projects, and read their state in a terminal; an agent can ask for it; and a long-running process can keep the projections current.

## Read first

- `ho-process/kamae-2-keisaku-system-design.md`, whole. §6 is this ho's specification; §8 is binding.
- The Results sections of the three earlier ho documents: what exists and what each deferred to this ho.
- In the source (read only): `src/keisaku/cli.py`, `mcp_server.py`, `watch.py`, their tests (`test_cli.py`, `test_mcp_server.py`, `test_watch.py`, `test_smoke.py`), `docs/watch.md`, `docs/mcp-face.md`, `.env.example`.

## Deliver

In dependency order, each with its tests, each commit green:

1. `cli.py` — `refresh`, `status`, `aggregate`, `set`, plus two new commands:
   - `keisaku init [DIR]` writes a commented starter `keisaku.yaml` in DIR (default: the current folder), refuses to overwrite one, and prints the next step.
   - `keisaku add PATH [--id ID] [--read-only]` appends a project to the manifest through `manifest_edit`, refuses a path that is not a folder or is already registered, and says in one line what keisaku found there (a README, a git history, a state-summary block) and what is missing.
   Every command finds the manifest through the one lookup function in `manifest.py`. When no manifest is found, the message names the four places looked and suggests `keisaku init`. `backfill`, `scan` and `repair` do not port. `serve` is registered here and reports that the dashboard arrives with the `server` extra; ho-05 fills it in.
2. `mcp_server.py` — the six tools of §6. The server's own instructions text, which an agent reads, is rewritten for a general user and names no one's projects.
3. `watch.py` — behind the `watch` extra. It watches each project's state-summary file and the manifest, regenerates through `emit_projections`, then runs the configured command. Anything in the source that exists for one host's container or one consumer is left behind.
4. `docs/watch.md`, `docs/mcp-face.md`, reworded to stand alone. `.env.example` listing every environment variable the tool reads, with one line each.

## Acceptance

- An end-to-end test, in a temporary folder, with no manifest anywhere: `keisaku status` fails with the helpful message; `keisaku init` writes the manifest; `keisaku add` registers two invented Ho projects; `keisaku refresh` writes their state files; `keisaku status` prints one row per project with stage and headline; `keisaku aggregate` writes the three projections; `keisaku set <id> importance 7` lands and survives a refresh.
- The starter manifest written by `init` loads without error and its comments explain each optional block.
- The six MCP tools answer over that same folder, and `set_editorial` refuses a derived field.
- The watch regenerates when a state-summary file changes and when the manifest changes, and runs the configured command with the documented environment; tested without real sleeping where the source's tests managed that.
- `keisaku --help` and each command's help read sensibly to someone who has never seen the tool.
- The full stack passes, coverage at or above 90 percent.
- `git grep -inE "shoshin|peak|RATIFY|works\.json|~/Vaults|sageframe|atmarcus|glean|jodo|jikid|syncthing"` over `src tests docs .env.example` returns nothing.

## Review

Covered by the whole-system review at ho-07.

## Results

*Filled by the builder at close.*
