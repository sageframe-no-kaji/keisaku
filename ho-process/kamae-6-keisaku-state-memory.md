---
created: 2026-12-12
type: state-memory
project: keisaku
kamae: 6
status: living
---

# keisaku — State Memory (Kamae 6)

The build's cross-session memory. Read first by every returning session. Hot and non-canonical: git, the ho documents, and the build record in Kamae 4 win on any disagreement.

**STATE-SUMMARY**
- **COMPLETED** — 2026-12-12. Phase 1, the engine: ho-01 through ho-03. The record, the harvesters, the manifest, the refresh loop, the aggregate, and the public feed with its boundary tests. 647 tests, 99.85 percent coverage.
- **NEXT** — ho-04, the command line, the MCP server, and the watch.
- **ACTION ITEMS / BLOCKS** — The independent review of ho-01 through ho-03 is dispatched at `350b40d` and waits on the owner to answer the reviewer's folder-trust prompt. It does not block ho-04.
- **PROJECT LIFECYCLE** — `dev`

## Sealed decisions

- The seed's eleven rulings, listed in system design §1.
- The agent's three decisions in system design §3.4 and §4 stand unless ATM rules otherwise.

## Per-ho log

- **ho-00** — 2026-12-12. Scaffold and chain. No product code, no tests yet.
- **ho-01** — 2026-12-12. Closed at `a882883`. 275 tests, 100 percent coverage.
- **ho-02** — 2026-12-12. Closed at `136aa99`. 484 tests, 99.8 percent coverage.
- **ho-03** — 2026-12-12. Closed at `350b40d`. 647 tests, 99.85 percent coverage. Five privacy paths found and closed; listed in the ho document.

## Traps

- The feed carries `repo` only as an http(s) address without credentials. `full.json` keeps the remote as written.
- `tags` and `tech_stack` are derived and public: a project marked public shows its dependency names even when its repository is private. Open for the review and the owner.
- Persist records read from the state file, never records that have been through the live overlay: an overlaid record carries a derived headline that would be saved as authored. Pinned by a test in `tests/test_editorial.py`.
- A project whose folder no longer exists cannot be removed through stop-tracking. To be fixed when the dashboard ports (ho-05).
- This is a port. The source is a private repository that builders read and never link to, name, or copy fixtures from.
- The local folder has a working name. It takes the name `keisaku` when ATM's instance is cut over.
