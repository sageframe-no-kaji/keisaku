---
created: 2026-12-13
status: complete
type: ho-document
project: keisaku
ho: "06"
kamae: 5
title: First run and the documents
---

# Ho 06 — First run and the documents

Everything a stranger meets before the code: the README, the approach, the architecture, the licence notices, and the checks that run on every push.

## Split of the work

- **`README.md` and `APPROACH.md`** are written by the orchestrating session in the practitioner's voice and committed as drafts with this ho's opening. They are published under his name and wait for his read. The builder does not rewrite them. The builder does check every command, path, file name, output sample and factual claim in both against the repository, fixes what is wrong in place with the smallest change, and lists each correction in Results.
- **Everything else below** is the builder's.

## Read first

- `AGENTS.md`; `ho-process/kamae-2-keisaku-system-design.md`; `ho-process/kamae-6-keisaku-state-memory.md`; the Results of every closed ho document.
- `README.md`, `APPROACH.md`, and everything under `docs/`.

## Deliver

1. **Fact-check of `README.md` and `APPROACH.md`.** Run the "Try it in two minutes" and "Use it on your own projects" sections exactly as written, in a clean temporary folder and a fresh clone of this repository made with `git clone` from the local path, substituting only the clone address. Every command must work and every shown output must match what the tool prints. Check each row of "What it reads, and what it writes", each sentence of the feed and agent sections, and each rule in `APPROACH.md` against the code. Check that every relative link resolves and every image exists.
2. **`docs/architecture.md`** — the system for someone about to read the code: the five components and which modules hold them, the record and its two-axis classification, the merge, how a refresh and a live read each flow, the three projections, the privacy boundary and where it is enforced and tested, the identity resolver, the manifest editor's refusals, and the local server's guards. Present tense, plain prose, one diagram in a fenced text block if it helps. No history of how it came to be.
3. **`docs/README.md`** — a short index of the documents in `docs/`, one line each, in reading order.
4. **Continuous integration** — `.github/workflows/ci.yml`: on push and pull request, on the oldest and newest supported Python, `uv sync`, ruff format check, ruff check, mypy, pytest. Pin action versions. No secrets, no publishing step. Record which Python versions the suite actually passes on locally, and widen or narrow `requires-python` and the classifiers to match what was verified.
5. **Package metadata** in `pyproject.toml`: project URLs, keywords, classifiers, the licence expression, the README as long description. Confirm that a built wheel contains the templates, the static files, and the vendored script library, by building it and listing its contents. Confirm that `uv tool install` from the local path gives a working `keisaku` with and without the extras.
6. **The vendored library's licence.** Replace the notice written from memory with the library's actual licence text for that version, fetched once from its official source; record where it came from. If it cannot be fetched, say so and leave the file flagged.
7. **`CONTRIBUTING.md`**, short: how to set up, the verification stack, that fixtures are invented and nothing private enters the repository, how the screenshots are regenerated, and that the project is built under the Ho System with its chain in `ho-process/`.
8. **`CHANGELOG.md`** with one entry for the first release, unreleased, describing what the tool does today.
9. **`.env.example`** rechecked against every environment variable the code reads.

## Acceptance

- The README's two walk-throughs run as written from a fresh clone; evidence in Results.
- No broken relative link in any Markdown file at the repository root or under `docs/`; checked by a test or a script, not by eye.
- A wheel builds and contains every non-Python file the dashboard needs.
- The workflow file is valid and its steps pass when run locally in the same order.
- The full default stack passes, coverage at or above 90 percent.
- `git grep -inE "shoshin|peak|RATIFY|works\.json|~/Vaults|sageframe|atmarcus|glean|jodo|jikid|syncthing|indexer"` over `src tests docs scripts` returns nothing. The repository's root documents and `pyproject.toml` may name the author, his site, and the public repository address, and nothing else from that list.

## Review

Covered by the whole-system review at ho-07.

## Results

Closed 2026-12-13.

### What landed

| Commit | Content |
|---|---|
| `04e874c` | `README.md` and `APPROACH.md` as drafted, with the uncommitted edits they held, unchanged. `pyproject.toml`: licence expression `MIT`, `license-files` (the project's `LICENSE` and the htmx notice), `hatchling>=1.27` (the first to read both), project URLs, keywords, classifiers. `.github/workflows/ci.yml`. `src/keisaku/web/static/htmx-LICENSE.txt` quotes the htmx licence verbatim; `tests/test_web.py` pins the quoted text by SHA-256. `tests/test_doc_links.py`, the link check. |
| `5317079` | The three README corrections below. `docs/architecture.md`, `docs/README.md`, `CONTRIBUTING.md`, `CHANGELOG.md`. |
| this commit | These Results, and `status: complete`. |

`.env.example` was rechecked and is unchanged: the code reads exactly five variables (`KEISAKU_MANIFEST`, `KEISAKU_ROOT_MAP`, `KEISAKU_AFTER_REGENERATE`, `KEISAKU_LOG_LEVEL`, `KEISAKU_NOW`; found by grepping `src` and `scripts` for `environ` and `getenv`), and it documents all five.

At `5317079`, in this checkout: `ruff format --check .`, `ruff check .` and `mypy` (strict, 98 files) are clean, and `pytest` gives 1536 passed and 1 skipped, with line and branch coverage of 99.79 percent (4291 statements, 1384 branches). The skip is `tests/test_browser.py`: that run's `uv sync --locked --all-extras` had removed the `screenshots` group, which was restored afterwards with `uv sync --all-groups --all-extras`. With it installed, the default run deselects the 7 browser tests instead. The 17 new tests are all in `test_doc_links.py`; `test_web.py`'s licence test was changed in place.

### Acceptance, each checked by command

- **Walk-throughs from a fresh clone.** Below.
- **Links.** `tests/test_doc_links.py` reads every Markdown link, image and inline-HTML `src`/`href` in the Markdown at the root and under `docs/` (fenced code and code spans excluded), and fails on a relative target that does not exist inside the repository. 17 tests: one per document, plus checks that the reader finds the README's six images and ignores addresses, anchors and code. Anchors within a target are not checked.
- **Wheel.** `uv build --out-dir <scratch>/dist` built `keisaku-0.1.0-py3-none-any.whl` (202 kB). A script compared its member list with `git ls-files src/keisaku`: all 62 tracked files are in it, 27 of them non-Python (15 under `templates/`, 10 under `web/templates/`, the htmx file and its notice), and nothing else outside `.dist-info`. The htmx file in the wheel has the recorded SHA-256 (`e209dda5…`). `.dist-info/licenses/` holds `LICENSE` and the htmx notice; METADATA reads `License-Expression: MIT`, the URLs, keywords and classifiers.
- **Workflow.** `actionlint` 1.7.12 reports nothing. Its steps run locally in its order (`uv sync --locked --all-extras`, `ruff format --check .`, `ruff check .`, `mypy`, `pytest`) on 3.11 and 3.14 in fresh clones at `04e874c` (below), and in this checkout at `5317079`.
- **Full stack** at `5317079`: as above.
- **Grep.** `git grep -inE "shoshin|peak|RATIFY|works\.json|~/Vaults|sageframe|atmarcus|glean|jodo|jikid|syncthing|indexer" -- src tests docs scripts` returns nothing. Over the root files and `pyproject.toml` it finds only the author's name and site, the Ho System's address, the public repository's address, and `pyproject.toml`'s author email (`authors`, unchanged: whether it is published is the author's call).

### The walk-throughs

Both run from `git clone /…/keisaku-public keisaku` in a scratch folder, at `01ee674`.

**Try it in two minutes**, as written: `uv sync --all-extras` (enough: it installs the `server` and `watch` extras and the default `dev` group), `uv run python scripts/make_demo.py /tmp/keisaku-demo` (exit 0, six projects, 4.3 s), then the `serve` line with `KEISAKU_NOW=2026-11-20T16:45:00` and one substitution, `--port 56777`, because this session was told never to bind 8730. `serve --help` shows `[default: 8730]`, matching the README. Fetched with curl: `/` 200 (`keisaku — Projects · 2026-11-20`), `/work/trackfold` 200, `/work/coop-pantry` 200, `/desk` 200, `/families` 200, `/static/htmx.min.js` 200 (50,917 bytes); `Host: localhost` 200, `Host: evil.example` 403. The page's only `<script src>` is `/static/htmx.min.js`; no stylesheet, image or script names another host. `KEISAKU_NOW`'s value is `scripts/make_demo.py`'s `DEMO_NOW`, and the page's date reads 2026-11-20 with it. The server was stopped and the port checked closed.

**Use it on your own projects.** `uv tool install` into a scratch `UV_TOOL_DIR` and `UV_TOOL_BIN_DIR`, from `git+file://<clone>` in place of the GitHub address:

- As written, it failed: `No solution found … the current Python version (3.10.18) does not satisfy Python>=3.11`. uv 0.8.24 picks its default interpreter for a tool install without reading the package's `requires-python`, and this machine's default is a uv-managed 3.10. With `--python 3.11`, `--python 3.14`, or `--python ">=3.11"` (which chose 3.14) it installs and `keisaku` runs. The README now carries `--python ">=3.11"`.
- With the extras: `keisaku --help`, `serve` (on a free port: 200 for `/` and `/work/trackfold`), `watch --once --after 'echo …'` (exit 0, the command saw `KEISAKU_STATUS_PATH`), and `mcp` (an MCP client over stdio listed exactly `drift`, `graph`, `needs_me`, `overview`, `set_editorial`, `work_state` and answered `needs_me`).
- Without extras (`keisaku @ git+file://…`): `status` and `aggregate` work; `serve` and `watch` exit 1 naming the missing extra.

Then the section's commands, with `HOME` set to a scratch folder and the demo's `trackfold` and `tillroll` copied (times preserved) to `~/code/`: `mkdir ~/keisaku && cd ~/keisaku`, `keisaku init`, `keisaku add ~/code/trackfold`, `keisaku add ~/code/tillroll`, `keisaku refresh` (wrote both state files), `keisaku status`, `keisaku serve`, `keisaku set trackfold importance 8` and `… visibility public` (both landed and survived the next refresh), `keisaku aggregate` (`public.json` held trackfold alone). Every command exited 0. `add` printed `Added trackfold (<scratch>/home/code/trackfold) to <scratch>/home/keisaku/keisaku.yaml.` and `Found a README.md, a git repository, and a state-summary block (stage beta).`

The Development section's `uv sync --all-groups --all-extras` and `uv run pre-commit install` ran in the clone, and `uv run --group screenshots python scripts/capture_screenshots.py` exited 0 with `layout: every check passed`, rewriting the nine images and `status.txt` (three of them differed by bytes from the committed ones: two PNGs, and the timing in `status.txt`).

APPROACH's rules were checked against the code and, where it could be shown, by running it: a hand edit to `license` and `last_updated` in a state file was undone by the next `refresh`; a state file with an unknown key, and one that was not JSON, were each left byte-for-byte as they were, reported by `refresh` as `not refreshed, left as it was` with the reason, and by `status` as a drift item, while the other project refreshed.

### Corrections to `README.md`

Each the smallest change that keeps the sentence. `APPROACH.md` needed none of this kind.

1. **The install line.** It failed as written here (above). `uv tool install "keisaku[server,watch] @ git+…"` became `uv tool install --python ">=3.11" "keisaku[server,watch] @ git+…"`. The requirement syntax itself (extras and a git address in one PEP 508 string) is right.
2. **The `add` sample.** It showed `Added trackfold (trackfold) to …`. The parenthesis is the path as `add` received it, and the shell expands `~/code/trackfold` to an absolute path, so it now reads `Added trackfold (/home/you/code/trackfold) to /home/you/keisaku/keisaku.yaml.`
3. **The reads table.** `README.md | the name` became `the name, and its live and demo links`. The repository harvester also derives `links` from README links marked live, demo, deployed, hosted at, running at or try it (`ingest/repo._links`), and those links are public; the table was the one place a reader would look for it.

The status sample's last line ends `read in 0.13s`, the command's own timing. On the demo workspace it measured 0.13, 0.10 and 0.10 s in three runs here. The README keeps `0.13s`: a figure the tool actually printed, for those six projects. It is the one part of the sample that varies; `capture_screenshots.py` rewrites `docs/images/status.txt` with whatever it measures.

### For the author

Claims where the fix would change what the sentence says. Each has the evidence and which side should change.

1. **README, the status sample after "Then read them".** The section registers two projects, and the sample shows six (and their drift line and counts). Every row is byte-for-byte what `keisaku status` prints for the demo workspace, so it is real output, but not of the commands above it: for trackfold and tillroll it prints two rows, tillroll's holdup, and `2 project(s) · 0 edge(s) · 0 drift item(s)`. Either the sentence before it says the sample is the demo workspace, or the sample becomes the two-project output, which has no blocked or stale line to show. Sentence or sample, the author's choice.
2. **APPROACH, "A missing README yields no name, not a guessed one."** A project with no README takes its folder's name: `ingest/repo.derive_repo_fields` returns `_readme_h1(repo_root) or dir_name`, and a run on a folder `My_Tool` with no README gave the name `My_Tool`, with no flag about the README. The name is required by the record and always present in the feed, so the sentence should change (for example, that a missing README yields the folder's name and nothing invented).
3. **APPROACH, "a flag naming the clause it broke".** The flags name the defect, not the clause: `token-missing`, `missing-label: NEXT`, `labels-out-of-order`, `multiple-blocks: 2`, `contract-file-missing: <path>` (`ingest/closeout.py`). The clause numbers (C1 to C11) appear only in `docs/state-summary-contract.md`, which maps flags to clauses. Sentence ("a flag naming what it broke"), or code (append the clause to each flag).
4. **APPROACH, "Hot state is never stored … Keisaku does not keep a copy", and README, "Keisaku reads it fresh at every look and never stores it."** True of the state file and of every face's read. But `keisaku aggregate` and `keisaku watch` write `aggregate/full.json` and `aggregate/status.json`, and both hold the next steps and holdups: after `keisaku aggregate` in the walk-through, tillroll's holdup text was found in both files and not in `public.json`. They are regenerated views, but they are copies on disk. Sentence (for example, "never stored in the record"), unless the author means the projections not to carry it, which would remove `status.json`'s purpose.
5. **APPROACH, "The state-summary — your next steps, your holdups — is private by construction. There is no code path that carries it out."** The lifecycle stage, one of the block's four lines, crosses into the feed as the coarse `status_bucket` (`aggregate._stamp_views`, a public field), by design and as `docs/portfolio-feed.md` says. Next steps and holdups never cross. Sentence: name the stage as the one coarse exception.
6. **README, "Judgments live in the project's own `.keisaku.json`", and APPROACH, "Keisaku keeps them in the same file", both after "what it belongs with".** Relationships are judgments in `.keisaku.json`, but family membership, companions and the tag vocabularies are judgments kept in the manifest. Sentence.
7. **APPROACH, "Nothing reaches the public feed unless a person marked that project public."** True of projects. The manifest's `labels` and its whole type and theme vocabularies are in `public.json` even when no project is public (`docs/portfolio-feed.md`, the envelope). Low weight; the sentence may stand.
8. **APPROACH, "When two places disagree, one of them is not the home, and the tool says which."** Supported for override fields (the derived default is recorded beside a judgment in `_keisaku.derived_defaults`) and for a block older than the code (`stale`). There is no general detector of disagreement. Low weight; the sentence may stand.
9. **The install line's `--python ">=3.11"`** is my addition (correction 1). If the author prefers to state the requirement in prose, or knows a newer uv reads `requires-python` for tool installs, it can come out.
10. **Code, not prose: the missing-extra messages.** `serve` and `watch` without their extras say `uv sync --extra server` / `uv sync --extra watch`, which suits a checkout, not someone who ran `uv tool install`. The README's install line includes both extras, so a reader following it never sees them.
11. **`pyproject.toml`'s author email** is published in the wheel's METADATA (`Author-email`). Left as it is.

### Python versions

Installed and in range: 3.11.14, 3.12.10, 3.13.7, 3.14.4 (`uv python list --only-installed`). 3.15 is not installed, and this uv (0.8.24) offers no 3.15 download, so nothing was downloaded. The CI steps (`uv sync --locked --all-extras`, then format check, lint, mypy and the suite) ran in a fresh clone at `04e874c` for each: 3.11 and 3.14 ran all five steps, 3.12 and 3.13 the install and the suite. 3.12, 3.13 and 3.14 passed first time: 1532 passed, 1 skipped (`tests/test_browser.py`: those clones lack the `screenshots` group), 99.79 percent. 3.11 failed once, on `test_sigterm_to_a_real_watch_exits_zero` (below), and passed in full on a re-run: 1532 passed, 1 skipped, 99.79 percent. `requires-python` stays `>=3.11`, and the classifiers list 3.11, 3.12, 3.13 and 3.14.

### A watch defect found on the way

The 3.11 failure was not load. The `keisaku watch` subprocess the test starts was still running after the test gave up. A further SIGTERM did nothing, and a stack sample showed its main thread blocked acquiring a lock. The watch loop waits with `stop.wait(...)`, and the SIGTERM handler in `cli.watch` calls `stop.set()` (`cli._request_stop`). A `threading.Event`'s condition lock is a plain `Lock`. If the signal lands while the main thread holds that lock, entering or leaving `wait`, the handler blocks on a lock its own thread holds. This is a deadlock, timing-dependent, on any Python version. Two older stray processes on this machine, both under 3.14 and from earlier sessions, look the same. The process was killed with SIGKILL. The likely fix is not to touch the Event from the handler, for example by setting it from a short-lived thread or through `signal.set_wakeup_fd`. That code change is outside this ho, so it is not fixed here; it should be fixed before the CI workflow is relied on, because the test will fail it now and then. Carried to ho-07.

### Pinning, licence, and other calls

1. **Actions.** `actions/checkout@v4` and `astral-sh/setup-uv@v6`, pinned to major version tags, not SHAs. No local, trusted copy of either action's repository exists to check a SHA against. The workflow's header comment says so. uv itself is pinned to `0.8.24`, the version every local check here ran on. `permissions: contents: read`, `persist-credentials: false`, no secrets, no publishing step.
2. **The CI matrix** is ubuntu-latest and macos-latest times 3.11 and 3.14. The Linux legs have not been run; nothing here runs Linux (Docker is installed, but pulling an image would be further network use). Their first run will be the first Linux check. The classifier `Operating System :: POSIX :: Linux` rests on the code's Linux paths (inotify, `xdg-open`), not on a run.
3. **The htmx licence.** Fetched once, with curl, from `https://unpkg.com/htmx.org@2.0.4/LICENSE`, the LICENSE file of the htmx.org 2.0.4 package, the same package and address family the vendored script came from (HTTP 200, `text/plain`, 642 bytes, SHA-256 `d3d2456f76414f2456104660ebd65aff1c04cd7966b942bdabd63f3cdb316a38`). The notice keeps its opening lines naming the file and version, adds the source address, and then quotes the file byte for byte. The words match what the notice held before; the line breaks differ.
4. **Classifiers**: `Development Status :: 4 - Beta` (the README says beta), console and web environment, FastAPI, developers, macOS and Linux (POSIX only: the watch runs its command through `/bin/sh`, and the document opener exists only for those two), the four verified Python versions.
5. **The sdist** (`uv build`, 2.8 MB) carries every tracked file: `ho-process/`, `tests/`, `docs/images/`, `AGENTS.md`, `CLAUDE.md`. All are public in the repository already. Nothing is excluded.
6. **`docs/architecture.md`** names modules and functions, and the tests that hold each guarantee. It does not mention planning records.

### Deferred

- The watch's signal deadlock, above.
- The README as the package's long description uses relative image paths. They render on GitHub, not on a package index. Nothing is published now.
- The Kamae 4 entry for this ho mentions an `examples/` folder. This ho document's scope replaced it with the demo workspace, which the README's first walk-through uses, so no `examples/` folder was made.
- Stray processes: none of this session's remain (checked by `ps` at close). The two `keisaku.cli watch` processes from 2026-12-12 test sessions were running before this session started and were left alone.
