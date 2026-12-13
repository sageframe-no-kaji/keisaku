---
created: 2026-12-13
status: in-progress
type: ho-document
project: keisaku
ho: "07"
kamae: 5
title: Proof
---

# Ho 07 — Proof

The last ho before the owner's gates. It closes what the earlier hos left open, runs the tool against real Ho projects that are already public, sweeps the tree and the whole history for anything private, and then hands the completed system to an independent reviewer.

Two parts, in order. Part A is a builder's. Part B is the orchestrating session's, with a reviewer from a different model family.

## Part A — closing work, proof, and sweep

### Read first

- `AGENTS.md`; `ho-process/kamae-1-keisaku-seed.md` (§10, the success criteria); `ho-process/kamae-2-keisaku-system-design.md`; `ho-process/kamae-6-keisaku-state-memory.md`; the Results of every closed ho document, ho-06's most of all.

### A1. Defects carried here

1. **The watch can deadlock on a signal.** The loop waits on an event and the signal handler sets that same event; a signal arriving while the main thread holds the event's internal lock leaves the process stuck and deaf to further signals. This is why `test_sigterm_to_a_real_watch_exits_zero` fails now and then and leaves a process behind. Repair it so that a signal handler does nothing that can block (set a plain flag or write to a wake-up pipe, and let the loop notice), on every signal the watch handles. The same pattern must not exist in `serve` or the MCP server; check and say. Prove the repair with a test that would have caught it, run many times in a loop, and make the real-process test clean up its child on any failure.
2. **The missing-extra message.** Without its extra, `serve` and `watch` tell the user to run `uv sync --extra …`, which is right only in a checkout. Say both: how to add the extra to a tool install and to a checkout.
3. **A missing README is silent.** The name falls back to the folder name and nothing says so. Add a drift flag for a registered project with no README, shown where the other flags are shown, and document it.
4. Anything the Results of earlier hos list as deferred to ho-07.

### A2. Proof on real projects

These Ho projects are public: `https://github.com/sageframe-no-kaji/m4bmaker`, `https://github.com/sageframe-no-kaji/sharibako`, `https://github.com/sageframe-no-kaji/star-actually`, `https://github.com/sageframe-no-kaji/ho-system`, `https://github.com/sageframe-no-kaji/hitoiki`, `https://github.com/sageframe-no-kaji/palana`. Clone each over HTTPS, without credentials, into a temporary folder. A repository that does not clone anonymously is not public: skip it and say so. Read only what the clone contains.

In a temporary folder: `keisaku init`, `keisaku add` each clone, `keisaku refresh`, `keisaku status`, `keisaku aggregate`, then start the dashboard on a free port and capture the Projects page, one project's chain pane, and one detail page with the screenshot script's machinery. Do not commit these captures or anything else derived from the clones: this is evidence, kept under a temporary folder and described in Results. Report, per project: what was found and derived, every contract issue and drift flag raised, anything that looks wrong to a person reading the page, and any crash. A flag that correctly reports something about the project is the tool working. A wrong derivation, a crash, or an unreadable page is a defect: fix it with a test built on an invented fixture that reproduces the shape, never on the real project's content.

Refreshing writes `.keisaku.json` into each clone. That is expected and stays in the temporary clones; nothing is pushed anywhere.

### A3. The privacy sweep

The repository is about to become public with its full history. Sweep both the working tree and every commit (`git log -p --all`, and `git grep` across `$(git rev-list --all)` where cheaper) for:

- Credential-shaped strings: tokens, keys, passwords, bearer strings, private-key headers, connection strings, push addresses.
- Personal paths and machine names: home directories, user names, host names, internal addresses, IP addresses outside the documentation ranges.
- Email addresses other than the one in `pyproject.toml` and the commit author identity, which are the owner's to rule on. Report the commit author identity as it appears in `git log`.
- The words the per-ho sweeps used, now across the whole tree including `ho-process/`, root documents, scripts and configuration: names of the owner's other projects, hosts, and the consumer site the private build served. `ho-process/` may name the Ho System, the owner, his public sites, and the fact that a private instance exists; it must not carry private project names, paths, or planning identifiers from the private build. List every hit with file and commit, and judge each: allowed, or to be removed.
- Files that should not ship: caches, coverage output, editor folders, environment files, large binaries; check what `git ls-files` contains against `.gitignore`.

Fix what can be fixed in the working tree with a normal commit. **Do not rewrite history.** If something that must not be public exists only in an earlier commit, stop short of fixing it and report exactly what and where: rewriting history is the owner's decision.

### A4. Success criteria

Answer each criterion in the seed's §10 with evidence, or say plainly that it cannot be answered here (the one about the owner's instance cannot).

### Acceptance for Part A

- The watch test passes 200 consecutive runs, and no `keisaku` process is left behind by any test, pass or fail.
- The proof report covers every public project, with the captures' paths.
- The sweep report lists every hit and its ruling; the working tree is clean of anything ruled out.
- The full default stack passes on the oldest and newest supported Python; coverage at or above 90 percent.
- Results are filled for Part A, and `status` stays `in-progress` until Part B closes.

## Part B — the whole-system review

A final codebase review under the antagonist-review procedure, by a reviewer from a different model family than the builders, in a fresh session, against the revision Part A ends on, in a pinned worktree. Three passes at most, chosen for this cycle by the orchestrating session under the owner's standing instruction.

Carried in by identifier from the stopped ho-01 to ho-03 cycle, to be examined specifically: F02, F04, F06, F07, F08, F10, F13, each claimed repaired with an invariant map in that cycle's second builder response.

In scope beyond those: everything not yet independently reviewed — the command line, the MCP server, the watch, the dashboard and its local-server guards, the chain reader, the clock hook, the demo and capture scripts, packaging and the CI workflow, and the public documents' factual claims.

The review's records are kept outside the repository. Its outcome and the dispositions are summarised in Results here and in the build record.

## Results

*Part A filled by the builder. Part B filled by the orchestrating session.*
