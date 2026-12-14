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
- **COMPLETED** — 2026-12-14. Published: the repository is public at github.com/sageframe-no-kaji/keisaku, `main` pushed, the first continuous-integration run green on Ubuntu and macOS with Python 3.11 and 3.14, and the 32 known limitations filed as issues.
- **NEXT** — The owner's read of `README.md` and `APPROACH.md`, which shipped as drafts; then a first release tag.
- **ACTION ITEMS / BLOCKS** — none. Open and not blocking: the issues on the repository; no reviewer issued a Pass (issue 28); the owner's own instance still runs on the private build and moves over later, starting with a migration for earlier state files (issue 8).
- **PROJECT LIFECYCLE** — `beta`

## Sealed decisions

- The seed's eleven rulings, listed in system design §1.
- The agent's three decisions in system design §3.4 and §4 stand unless ATM rules otherwise.

## Per-ho log

- **ho-00** — 2026-12-12. Scaffold and chain. No product code, no tests yet.
- **ho-01** — 2026-12-12. Closed at `a882883`. 275 tests, 100 percent coverage.
- **ho-02** — 2026-12-12. Closed at `136aa99`. 484 tests, 99.8 percent coverage.
- **ho-03** — 2026-12-12. Closed at `350b40d`. 647 tests, 99.85 percent coverage. Five privacy paths found and closed; listed in the ho document.
- **ho-04** — 2026-12-12. Closed at `58c2e1d`. 832 tests, 99.89 percent coverage.
- **Review repairs** — 2026-12-12. `58c2e1d..c2dccbe`, fourteen commits. 938 tests.
- **ho-05** — 2026-12-12. Closed at `e803ab0`. 1226 tests, 99.76 percent coverage. Never opened in a browser by its builder; the orchestrating session did, and found layout defects: ho-05.1.
- **Second review repairs** — 2026-12-12. `e803ab0..5bbd440`, ten commits. 1507 tests.
- **ho-05.1** — 2026-12-13. Closed at `7249e2f`. 1519 tests, 7 slow browser tests excluded by default.
- **ho-06** — 2026-12-13. Closed at `dd4b0fa`. 1536 tests. Interrupted once by a usage limit and resumed.
- **ho-07** — 2026-12-13. Closed at `83e77c5`. 1674 tests, 99.59 percent coverage.

## Traps

- `uv sync --locked --all-extras` drops the `screenshots` group from the environment; restore it with `uv sync --all-groups --all-extras`.
- `uv tool install` needs `--python ">=3.11"` on a machine whose default uv interpreter is older.
- A stuck watch ignores SIGTERM. Use SIGKILL on a stray.
- `KEISAKU_NOW` pins every clock read. It exists for the demo and the screenshots.
- The real-process watch test can leave a `keisaku.cli watch` process behind when it fails under load. Check for strays after a failed run.
- The slow browser tests need `uv run --group screenshots pytest -m slow --no-cov`.
- The suite takes over two minutes; the pre-commit hook runs all of it on every commit.
- One function, `live.answering_entries`, decides which project an id names. Every id-addressed read and write goes through it.
- A state file that is not exactly what keisaku writes is preserved and reported, never rewritten.
- The manifest editor refuses an edit that would lose a comment or touch a node shared through a YAML alias.
- Every cold-source reader removes a state-summary block before deriving anything from the file. A new reader of project files must do the same.
- Harvested addresses lose credentials, queries and fragments before they are stored. Addresses a person writes by hand are published as written.
- A write by id is refused when two projects carry the id.
- `mcp` is capped below 2: the newer release dropped the server class in use.
- The feed carries `repo` only as an http(s) address without credentials. `full.json` keeps the remote as written.
- `tags` and `tech_stack` are derived and public: a project marked public shows its dependency names even when its repository is private. Open for the review and the owner.
- Persist records read from the state file, never records that have been through the live overlay: an overlaid record carries a derived headline that would be saved as authored. Pinned by a test in `tests/test_editorial.py`.
- This is a port. The source is a private repository that builders read and never link to, name, or copy fixtures from.
- The local folder has a working name. It takes the name `keisaku` when ATM's instance is cut over.
