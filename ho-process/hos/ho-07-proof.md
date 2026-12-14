---
created: 2026-12-13
status: complete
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

### Part A

Part A ran 2026-12-13. Three commits: `369df65` (A1), `3ba0c3a` (A2's repairs), and the commit that records these Results. A3 found nothing to change in a file this builder may edit, so it has no commit of its own; its findings are below.

#### A1. Carried defects

| Item | What changed | Commit |
|---|---|---|
| 1. The watch's signal deadlock | The SIGTERM and SIGINT handler no longer touches a `threading.Event`. `watch.StopRequest` holds a plain flag and a non-blocking pipe; its handler sets the flag and writes one byte, and takes no lock. The loop sleeps in `select` on the pipe's read end, so the byte ends the sleep wherever the signal lands. `run_watch`, `run_once`, `regenerate` and `run_after` take any object with `is_set` and `wait` (`StopFlag`). The command line closes the pipe only after it has restored the previous handlers. `docs/watch.md` (Signals) and `docs/architecture.md` (the faces) say so. | `369df65` |
| 2. The missing-extra message | `serve` and `watch` without their extra now say, on three lines, which extra is missing, the README's `uv tool install --python ">=3.11" "keisaku[server,watch] @ git+…"` line for a tool install, and `uv sync --extra <name>` for a checkout. A test pins the line to the README's. Checked by hand: a tool installed without extras, installed again with that line, gained the watch. | `369df65` |
| 3. A missing README was silent | A name that fell back to the folder's name now carries `readme-missing`, `readme-unreadable` or `readme-no-heading` in `_keisaku.contract_issues`. It shows where the other flags show: the drift report (`contract-flags: <id>: readme-missing`) in `keisaku status`, the dashboard and the `drift` tool, the row's meta line on the Projects page, and the status row's `contract_issues`. Documented in `docs/status-projection.md`, `docs/mcp-face.md`, `docs/portfolio-feed.md` (`name`) and `docs/architecture.md`. | `369df65` |
| 4. Deferred to this ho by earlier Results | Only the watch deadlock (ho-06). The other items earlier hos marked for ho-07 are Part B's review scope. | — |

`serve` and the MCP server do not have the pattern. Keisaku installs no signal handler for either: `serve` hands signals to uvicorn (0.56), whose handler appends to a list and sets a flag, and `mcp` runs under anyio and asyncio, whose SIGINT handling goes through the event loop's own wake-up mechanism.

**The proof.**

- `tests/test_watch.py::test_a_signal_on_any_line_of_the_wait_is_seen_and_never_wedges` runs a child process that installs the command line's handler on a `StopRequest`, then waits on it while a trace function raises SIGTERM on the first line the wait executes, then (in a fresh probe) on the second, and so on through every line the wait and what it calls run. `signal.raise_signal` runs the handler before it returns, so each signal lands exactly on its line. Every probe must see the stop inside the same wait; the sweep covers four lines, the last being the `select` call. The child is killed in a `finally`.
- `test_the_sweep_catches_a_handler_that_takes_the_waits_lock` runs the same sweep over the old shape, a handler that sets a `threading.Event`. It hangs on the probe whose line runs with the Event's lock held, as the real watch did, and is killed after 3 seconds. The control is deterministic: run by hand on Python 3.14 it hung at probe 3 and ignored the SIGTERM that `timeout` then sent, the symptom ho-06 recorded, and needed SIGKILL.
- Four smaller tests: a request ends a wait at once and stays requested; a request from another thread wakes an unbounded wait; 100,000 requests never block on the full pipe and a request after `close` writes nothing; a real SIGUSR1 delivered while the main thread sleeps in the wait ends it.
- Both real-process tests (`test_sigterm_to_a_real_watch_exits_zero`, `test_sigterm_during_once_kills_the_command_and_exits_one`) now kill their child with SIGKILL and reap it in `finally`, whatever failed.
- **200 consecutive runs** of `test_sigterm_to_a_real_watch_exits_zero` (`pytest --count 200`, pytest-repeat added to that run only): on Python 3.14.4 in this checkout at `369df65`'s code, 200 passed in 83.5 s; on Python 3.11.14 in a fresh clone at `3ba0c3a`, 200 passed in 113.8 s. No `keisaku.cli watch` process was left after either run, or after any suite run in this session (`pgrep -fl 'keisaku.cli watch'`, empty each time). None was running when the session began.

#### A2. Proof on real public projects

All six repositories cloned anonymously (`GIT_TERMINAL_PROMPT=0`, no credential helper, `git clone --depth 200 https://github.com/sageframe-no-kaji/<name>.git`); none was skipped. Five clones hold their whole history; palana's is shallow (its history is longer than 200 commits). Nothing was pushed or sent anywhere. The clones, the workspaces, every capture and the command output are in a scratch folder outside the repository, kept; its path is a machine path, so it is given to the orchestrating session and not written here.

**What the run found first.** Every one of the six repositories carries a committed `.keisaku.json` written by the private build. Four are envelope version 2; m4bmaker's and sharibako's are version 1 with records that carry keys this schema does not have (six and eight). As cloned, `keisaku refresh` left all six alone, by design, and reported each. The four version-2 files were also flagged by every read (`unreadable-state-file: <folder> (envelope version 2, not 1)`). The two version-1 files were not: every read served their old records (m4bmaker's under the private build's id for it) with no flag, while no refresh would ever replace them. That silence is repaired (below). The rest of the proof removed the committed state files from the temporary clones, as a stranger with no earlier keisaku would have none.

Then `keisaku init`, `keisaku add` for each, `keisaku refresh` (6 written), `keisaku status`, `keisaku aggregate`, and `keisaku serve` on a free high port on 127.0.0.1. Two projects were marked public with `keisaku set` to exercise the feed: `public.json` held those two, eleven public fields each, and none of the 40-character openings of any project's completed, next or holdup text appears in it. Final derivations, from a fresh workspace on `3ba0c3a`:

| Project | Name | Licence | Stack | Created / updated | Stage | Chain | Flags |
|---|---|---|---|---|---|---|---|
| m4bmaker | m4Bookmaker | GPL-3.0 | Python, 3 dependencies | 2026-03-08 / 2026-08-27 | unset | README only | `no-contract-source` |
| sharibako | Sharibako | GPL-3.0 | Swift | 2026-06-30 / 2026-11-05 | dev, as of 2026-11-05 | 5 of 5 documents, 34 slots, 32 tasks | none |
| star-actually | star-actually | MIT | Python, 3 dependencies | 2026-07-08 / 2026-11-18 | production, as of 2026-11-18 | 4 of 5 (no K4), 6 hos, 2 tasks | none |
| ho-system | The Ho System (歩) | CC-BY-NC-ND-4.0 | none declared | 2026-02-09 / 2026-12-10 | unset | README only | `no-contract-source` |
| hitoiki | Hitoiki 一息 | MIT | Swift | 2026-10-25 / 2026-11-21 | unset | 4 of 5 (no K6), 45 hos | `no-contract-source` |
| palana | pālana | GPL-3.0 | Swift | absent / 2026-11-22 | beta, as of 2026-11-22 | private posture, not read (explained) | `history-shallow` |

Descriptions came from `metadata/description.md` for four projects; hitoiki and ho-system have none, which the description contract treats as no default and no flag. No README link carried a live or demo marker, so no project has derived links. Every flag above correctly reports something true of the repository: three projects publish no Kamae 6 at the standard path, and palana's clone is shallow.

**Defects found, and repaired in `3ba0c3a`** (each with a test on an invented fixture):

1. **Every block dated today.** `as_of` was the newer of the Kamae 6's last commit and its mtime. A fresh clone writes every file now, so all three blocks read as of the clone date, `age_days` 0, never stale. Now a committed file with no change since (`git status --porcelain` silent) reads its commit date; the mtime counts beside uncommitted edits, and without git. `docs/state-summary-contract.md` C9 and `docs/status-projection.md` say so. The demo workspace is unaffected (its mtimes equal its commit dates).
2. **`created` dated at the shallow cut.** palana's shallow clone gave the cut commit's date as `created`. A shallow repository now leaves `created` absent and flags `history-shallow`. The merge keeps a `created` an earlier full refresh recorded.
3. **A stuck state file served silently** (above). A record that validates but carries a key keisaku does not know is still read, and every read now flags `unrefreshable-state-file: <folder> (<reason>)`. Re-run against the six as cloned: m4bmaker and sharibako now carry it.
4. **The chain missed real layouts.** star-actually keeps its ho documents at the top of its process folder with `ho: ho-00`-style identifiers, and two agent tasks whose `task:` holds the whole address (`Ho-02-AT-01`): the pane showed no hos and two false "Conflicting task number" lines. The reader now reads ho documents in either place, accepts a `ho-` prefix on `ho:` and `parent-ho:`, and reads a whole-address `task:` (refusing one that disagrees with its file name). star-actually now shows 6 hos and 2 tasks, no issues.
5. **An unexplained empty chain.** palana declares the nested-private posture (its `.gitignore` lists the private folder), so the pane rightly does not read its public `ho-process/`, but said only "could not be read". It now carries one line saying the project keeps its process documents in `ho-process-private/`, which this copy does not have, and that the public folder is a published derivative not read as the chain.
6. **A choice that claimed a value.** The detail page's in-production choice had no selected option when the value is unknown (no usage judged), so the browser showed the first, "in production", while the facts above it said "—". The automatic option is now selected then. Seen on palana's detail page.
7. **A recognisable licence left blank.** The Ho System's LICENSE names Creative Commons BY-NC-ND 4.0, which the detector did not know. The six Creative Commons 4.0 licences and CC0 1.0 are now recognised by their full names, version included.

**Pages, judged as a stranger would.** Captured with the capture script's machinery (its `free_port`, `open_page`, `take`, width probe, clipping check and navigation check) over the fresh workspace: the Projects page at 1400, 1100 and 390 pixels and in dark, Projects in Edit, the desk, the families page, and for each project its expanded line, its chain pane (the first screen and the whole pane), and its detail page at 1280 and 390. The probes ran on every page at 390, 768, 1100 and 1400 pixels, and the clipping check with each chain pane open: no problems, before or after the repairs. Real-sized content held: next steps of up to 694 characters and holdups of up to 499 are clipped with an ellipsis on the Projects page and shown whole, wrapped, on the detail page and in the chain pane (the longest behind its "Read the whole NEXT" toggle); the 45-ho and 34-ho chains render as one readable list; names in Japanese and with diacritics render. After the repairs every page reads sensibly for projects the tool was never tuned to.

Not changed, and for the author:

- **The committed `.keisaku.json` files.** All six public repositories carry the private build's state files, which this tool will not read (four) or refresh (two). A stranger who clones them meets that first; the owner's cutover will meet it in every project. The two version-1 files also publish private-build fields. Whether the files are removed from those repositories, migrated at cutover, or the tool gains a reader for them (system design §8 rule 6 says no legacy readers) is the owner's call.
- **palana's hot layer comes from its public derivative.** The chain declines to read palana's public `ho-process/`, but the state-summary reader takes the hot layer from `ho-process/kamae-6-palana-state-memory.md` in the same folder, because the private one is absent. For a stranger the public copy is all there is; whether the two readers should agree is a design question.
- **Coming up lists stale drafts.** sharibako's "Coming up" begins with ho-00, ho-01 and ho-02 marked draft, because those documents' own `status:` says draft while its log shows ho-06.7 closed. The tool reports what the documents say.

#### A3. The privacy sweep

**Only in history.** Nothing private exists only in an earlier commit. Every line any commit ever added that matches the swept words was compared with the working tree; the lines found only in history are four test-fixture lines of `tests/test_manifest.py` (a family declared with `peak` and `sub_peaks` keys, and a `labels` block mapping `lead` to "Peak", later rewritten) and the README's earlier install line without `--python`. No file was ever deleted from the history. No blob over 500 kB but `uv.lock`.

**Commit identity.** All 78 commits at `3ba0c3a`, author and committer alike, read `Tyro Sageframe <tyro@sageframe.net>`. The same address is `pyproject.toml`'s author email and is published in the wheel's metadata. Unchanged: the owner's to rule.

**Hits in the working tree**, all at `3ba0c3a` and present since the commit that wrote each file. This builder may not edit the Kamae documents or closed ho documents, so every hit ruled out below is in one of them and is left for the owner or the orchestrating session.

| Where | What | Ruling |
|---|---|---|
| `README.md`, `APPROACH.md`, `CONTRIBUTING.md`, `pyproject.toml`, `src/keisaku/cli.py` | The owner's name, `atmarcus.net`, `github.com/sageframe-no-kaji/keisaku`, `github.com/sageframe-no-kaji/ho-system` | Allowed |
| `pyproject.toml` | `tyro@sageframe.net` as author email | The owner's to rule (as the commit identity) |
| `ho-process/kamae-1-keisaku-seed.md` 19, 58, 60, 61, 75, 81, 97, 98; `kamae-2` 26 | "Shoshin no Sono" / "Shoshin", explaining what the tool was separated from (lines 97 and 98 also name that site's three visibility words) | Allowed |
| `kamae-1` 75, `kamae-2` 191 | The name of another of the owner's projects, beside "feed" | To be removed |
| `kamae-1` 47, 61 | The private instance repository's name | The fact of a private instance is allowed; its repository's name is to be removed, or ruled allowed by the owner |
| `kamae-1` 9, 87; `kamae-2` 16 | The private build: its sealed seed's date, its revision hash, how far its build record runs, its size | Owner's ruling: planning identifiers from the private build (the revision and the ho count) |
| `kamae-1` 27, 80 | The repository name of the tool's own public site | Owner's ruling (the tool's site, not a private project, but not on the allowed list) |
| `kamae-1` 75, `kamae-2` 191 | "homelab-health surface", "homelab surface" | Allowed (no host is named) |
| `ho-01` 38, `ho-02` 42, `ho-03` 42, `ho-04` 41, `ho-05` 49 and 80, `ho-05.1` 51, `ho-06` 44 and 73 | The earlier sweeps' own `git grep` patterns, which spell out a host name, another project's name, a sync tool, a planning identifier of the private build, a personal path convention, the owner's user name and the private build's module name | To be removed: a list of what not to publish publishes it. A description ("the per-ho privacy pattern") would do |
| `ho-02` 19, 25, 82; `kamae-2` 111 | The private build's module, function, test and manifest names | Owner's ruling (names inside the private source; nothing personal) |
| `kamae-2` 131 | A personal path convention, named as the one that goes | To be removed or reworded |
| `kamae-2` 96, 148, 185; `ho-01` 24; `ho-03` 93 | `peak`, `sub-peak`, `peak_id`, `lead: Peak`: the old vocabulary, named in order to retire it | Allowed in `ho-process/` |
| `kamae-4` 103 | "a GPT-family reviewer" | Allowed (no AI name in a commit or file of the product) |
| `ho-07-proof.md` 45 | The sweep's categories (no words) | Allowed |
| tests (credential-shaped strings on purpose) | `ghp_secret`, `x-access-token:…@github.com`, `user:pw@gitlab.example.org`, `u:p@a.example`, `{SECRET}` addresses on `*.example` hosts, `token@`, `secret@`, `deploy@git.example.org`: in `tests/test_repo_ingest.py`, `test_harvested_addresses.py`, `test_harvested_text.py`, `test_manifest.py` | Allowed: fixtures proving the cleaning rules |
| tests (addresses on purpose) | `git.internal.lan`, `studio.local`, `10.0.0.1` (a proxy header), `192.0.2.x`, `0.0.0.0`, `t@example.com` | Allowed: invented fixtures and documentation ranges |
| `src/` (`password`, `token`, `secret`) | Code that strips credentials from addresses, and the stop-tracking signing key held in memory | Allowed |

No hit, anywhere in the tree or the history, for the other host, project, service and file names swept, for a home-directory path, a private-key header, an API key, a bearer string, or any token shape outside the test fixtures above. IP addresses in the whole history: `127.0.0.1`, `0.0.0.0`, `192.0.2.1`, `192.0.2.7`, `10.0.0.1` (fixture) and a version string `2.1.0.1`. Email shapes: only the commit identity, fixtures on `example` hosts and `git@` remotes. The nine committed PNGs carry only `IHDR`, `IDAT` and `IEND` chunks: no text or EXIF metadata.

**Files.** 169 tracked files. None is a cache, coverage output, editor folder, environment file, virtual environment, state file or projection; `git ls-files -ci --exclude-standard` lists nothing. The largest are `uv.lock` (502 kB) and the nine screenshots (220 to 420 kB). `CLAUDE.md` holds one line, `@AGENTS.md`; it ships in the sdist, as ho-06 recorded.

#### A4. The success criteria (seed §10)

1. **Install to a dashboard of one's own projects in under five minutes, following the README alone.** Met on the evidence available here, with one reservation. The README's "Use it on your own projects" commands, run as a script with `HOME`, `UV_TOOL_DIR` and `UV_TOOL_BIN_DIR` pointed at a scratch folder and `git+file://` of this repository in place of the GitHub address (the public repository does not exist yet): `uv tool install --python ">=3.11" "keisaku[server,watch] @ …"`, `keisaku init`, `keisaku add` for sharibako and star-actually (clones from A2), `keisaku refresh`, `keisaku status`, `keisaku serve` on a free port, then an HTTP request for the Projects page. It answered 200 and named both projects, 10 seconds after the install began. uv's package cache was warm, so the install did not download its dependencies; on a cold machine that download is the part that varies, and ho-06's fresh-clone walk-through found the same commands sound. The reservation: the README's address is not published yet, so no run has installed from it.
2. **The public tool reproduces the two dashboard views on the project site from the same three public repositories.** Met, with one editorial difference. The site's Projects view shows *, Actually, Sharibako and m4Bookmaker; its chain view shows Sharibako with five project documents and 34 steps. A workspace of exactly those three clones gives a Projects page with star-actually at production and its next step, Sharibako at dev, and m4Bookmaker with its stage unset because it publishes no state-summary block; and Sharibako's chain pane with 5 of 5 Kamae documents and 34 slots. The site's "*, Actually" is a judged display name; the tool derives `star-actually` from that README's heading, and `keisaku set star-actually name …` would give the site's. Captured in the scratch folder named above.
3. **The owner's instance runs on the public tool with no private fork, and Shoshin's map is unchanged.** Cannot be answered here: the cutover is the owner's, after publication. A2 found what it will meet first: every public project carries a state file the private build wrote, which this tool will neither read (version 2) nor refresh (version 1 with unknown keys).
4. **A search of the repository and its history finds none of the owner's private project names, paths, hosts or state.** Not met in the working tree; met in history in the sense that nothing private exists only there. The hits ruled "to be removed" in A3 (another project's name, the earlier sweeps' patterns naming a host, a project, a planning identifier and a path convention, the sentence naming that convention, and the private repository's name pending a ruling) are all in Kamae documents and closed ho documents, which this builder was not to edit. Because they have been in the history since the commits that wrote them, editing the files clears the tree but not the history: publishing the full history publishes them, unless the owner rewrites it.
5. **An independent review by a different model family passes the completed system.** Part B.

#### At the close of Part A

- **Commits.** `369df65`, `3ba0c3a`, and the commit that records these Results (documentation only; the code is `3ba0c3a`'s).
- **Tests.** 1570 pass at `3ba0c3a` (1536 at the start of the ho, so 34 more), with the 7 slow browser tests deselected by default. Line and branch coverage 99.78 percent. `ruff format --check`, `ruff check` and `mypy` (strict, 98 files) are clean.
- **Python versions.** The CI steps (`uv sync --locked --all-extras`, format check, lint, mypy, the suite) ran in fresh clones at `3ba0c3a` on Python 3.11.14 (1570 passed, 1 skipped, 99.78 percent, 276 s) and 3.14.4 (the same counts, 286 s), the oldest and newest supported. The one skip is `tests/test_browser.py`, whose `screenshots` group `--all-extras` does not install. The pre-commit hook ran the full suite in this checkout on 3.14.4 for both code commits.
- **Processes.** No `keisaku` process this session started is running: every server, watch and sweep child was stopped, and `pgrep -fl 'keisaku.cli watch'` is empty.
- **Status.** `in-progress`, for Part B.

### Part B

The whole-system review ran 2026-12-13 as a final codebase review under the antagonist-review procedure. Reviewer: a GPT-6 model in Codex, a fresh session for each pass, against a pinned worktree. Builders: Claude. Ceiling: three passes. Two were used.

| Pass | Revision | Assessment | Findings |
|---|---|---|---|
| 1 | `b72a3b5` | Return | Six must-fix. Of the seven items carried from the earlier cycle, five were resolved and two were open through callers the earlier repairs had not covered. |
| 2 | `1643c56` | Return | Six must-fix, each a narrower case of an earlier one or a consequence of a repair. Two items from pass 1 resolved. |

Repairs after pass 1: nine commits, `b72a3b5..1643c56`. Repairs after pass 2: three commits, `1643c56..83e77c5`. Both rounds were made in a separate worktree on the branch `review-final-repairs`, each finding reproduced by a failing test before its repair, and fast-forwarded into `main` at `83e77c5` after the orchestrating session re-ran the stack there: 1674 tests pass, lint, strict typing and formatting clean.

What the two rounds changed in substance:

- A write that names a project by id is judged inside the writer, under its lock, against the manifest as it is on disk, and against every id the project will answer to once the write is saved.
- A state file is rewritten only when the model reproduces every key and value in it, judged from the file as written. A file that cannot be read stops only itself.
- Every lock is taken on the real folder. Folders are created by their resolved path, and nothing is created inside a read-only project.
- The dashboard reads the manifest from the file at every request.
- The agent tool answers a write from the record it wrote, and refuses a write in the window where the file and the manifest disagree about the project's id.

**No reviewer issued a Pass.** On 2026-12-13 the owner directed that the build finish without the third pass and that every known limitation be recorded as an issue. The cycle is closed on that instruction: accepted by the owner after the second round of corrections, without independent re-review of that round. The limitations are listed in `CHANGELOG.md` and filed as issues on the repository.

Seed success criterion 5, an independent review passing the completed system, is therefore not met as written.
