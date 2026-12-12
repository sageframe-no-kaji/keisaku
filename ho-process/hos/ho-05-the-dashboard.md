---
created: 2026-12-12
status: complete
type: ho-document
project: keisaku
ho: "05"
kamae: 5
title: The dashboard
---

# Ho 05 — The dashboard

Port the local dashboard and the Kamae chain reader. This is the face the project is known by: every project in one page, its stage, its next step, its holdup, and its chain open to read.

## Read first

- `ho-process/kamae-2-keisaku-system-design.md`, whole. §4.1 and §6 are this ho's specification; §8 is binding.
- The Results sections of the four earlier ho documents, and `ho-process/kamae-6-keisaku-state-memory.md` (Traps).
- In the source (read only): `src/keisaku/web/`, `status_page.py`, `chain.py`, `chain_documents.py`, `src/keisaku/templates/`, `src/keisaku/web/templates/`, and their tests (`test_web*.py`, `test_status_page.py`, `test_chain*.py`, `test_edit_page.py`, `test_editor_hosts.py`, `test_classification_browser.py`, the web halves of `test_stop_tracking.py` and `test_pending_registration.py`, and any other test that exercises these modules).

## Deliver

In dependency order, each with its tests, each commit green:

1. `chain.py`, `chain_documents.py` — the Kamae and ho inventory of one project and its document links. The status envelope's chain fields that ho-03 deferred are added here. The reader honours `ho-process-private/` before `ho-process/`, as the closeout ingest does.
2. `status_page.py` and the dashboard under `web/`, with their templates: Projects in View and Edit, project detail, the desk, the families editor, stop-tracking, the chain pane. `keisaku serve` is filled in, with `--host` and `--port`, binding to `127.0.0.1` by default.
3. The writings screen and anything that serves a catalogue or one consumer site does not port.

What changes from the source:

- **Labels.** Every heading and control for a tag level takes its word from the manifest's `labels`, falling back to a plain default (Type, Theme, Door, Family, Lead, Attached, Companion). The valid `labels` keys are fixed here and checked when the manifest loads; record the list in Results and in the starter manifest's comment.
- **Empty levels disappear.** A manifest that declares no doors shows no door control or heading; likewise types, themes, families. A manifest with only `projects:` gives a clean page of projects and their state.
- **Visibility** is one control with two values, private and public, and `prominent` is a separate optional tick shown only for a public project.
- **No outside requests.** The source loads its one script library from a public CDN. Vendor that same library file into the package at the same version, with its licence notice, and serve it from the app. Record the file's SHA-256 in Results. The page makes no request to any other host.
- **A project whose folder is gone** can be removed through stop-tracking. Today it cannot; fix it.
- **Document links** in the chain pane open files on the local machine as the source does. The server never serves a path outside a registered project's process folder; port the source's guard and its tests, and add a traversal test if the source has none.
- All visible text is written for someone who has never seen the tool.

## Acceptance

- Tests through the web framework's test client cover every screen for a manifest of invented projects exercising every tag level, and again for a manifest with only `projects:`.
- A judgment made through each editing surface (the Edit page, the desk, the families editor) lands in the right file and survives a refresh. A write to a read-only project and a write to a duplicated id are refused with a readable message.
- `labels: {door: Section, family: Range, lead: Summit}` changes the words on the page; tested.
- The chain pane lists the Kamae documents and hos of an invented project and opens one; a request for a path outside the project's process folder is refused.
- Stop-tracking removes a project whose folder no longer exists.
- No template or static file refers to an outside host: `git grep -nE "https?://" -- src/keisaku/templates src/keisaku/web` returns only the vendored library's own licence or documentation addresses, each explained in Results.
- The dashboard is started for real once, on a free local port, against a temporary folder of invented projects; the main page and one detail page are fetched and their status codes and titles recorded in Results; the process is stopped. If the source has headless-browser tests and a browser is available, port and run them; if not, say so.
- The full stack passes, coverage at or above 90 percent.
- `git grep -inE "shoshin|peak|RATIFY|works\.json|~/Vaults|sageframe|atmarcus|glean|jodo|jikid|syncthing|indexer"` over `src tests docs` returns nothing.

## Review

Covered by the whole-system review at ho-07.

## Results

Closed 2026-12-12.

### What landed

| Commit | Content |
|---|---|
| `4ff27d4` | `chain.py` (the Kamae and ho inventory) and `chain_documents.py` (document links and their allowlist). `status_projection` gains `chains`, `chain_roots`, `chain_source_entries` and `chain_source_root`; the status envelope carries `chains`. `docs/status-projection.md` documents it. `test_chain.py`, `test_chain_documents.py`. |
| `356317b` | The `labels` keys fixed in `manifest.py` (`LABEL_DEFAULTS`, `LABEL_KEYS`, `label_words`) and checked at load; the starter manifest's comment names them; `docs/portfolio-feed.md` says so. Tests in `test_manifest.py` and `test_manifest_edit.py`. |
| `55eba3e` | `status_page.py` and the page's templates under `src/keisaku/templates/`. The status row gains `types`, `themes` and `featured` (24 keys), with `docs/status-projection.md` and `docs/mcp-face.md`. `test_status_page.py`. |
| `fdc8408` | `tracking.stop_target` finds a registration whose folder is gone by its registered id. Two tests in `test_tracking.py`. |
| `742b9dd` | `web/` (`__init__`, `common`, `judge`, `desk`, `families`, `tracking`, the shell templates), the vendored `web/static/htmx-2.0.4.min.js` with `htmx-LICENSE.txt`, `keisaku serve` with `--host` and `--port`, and the pre-commit exclusion for the vendored file. `dashboard_kit.py`, `test_web.py`, `test_web_judge.py`, `test_web_desk.py`, `test_web_families.py`, `test_web_tracking.py`, `test_web_classification.py`, `test_web_documents.py`, `test_dashboard_acceptance.py`. |
| `9f9e9d0` | The wrong-host refusal no longer spells out an address with a scheme (it was the one line besides the licence notice the template grep found). |

1226 tests pass. Line and branch coverage 99.76 percent (4091 statements, 1308 branches; 5 lines and 8 partial branches uncovered, all defensive). `ruff format --check`, `ruff check`, and `mypy` (strict) are clean. One warning is printed by every run that imports FastAPI's test client: Starlette deprecates its use of `httpx`. It comes from the installed packages, not from this code.

### The `labels` keys

`type`, `theme`, `door`, `family`, `lead`, `attached`, `companion`. Defaults: Type, Theme, Door, Family, Lead, Attached, Companion. Any other key makes the manifest fail to load, naming the valid ones. Plurals for headings ("Families", "Ranges") come from a small English rule (`status_page.plural`).

### The vendored library

`src/keisaku/web/static/htmx-2.0.4.min.js`: htmx 2.0.4, fetched once from `https://unpkg.com/htmx.org@2.0.4`, the address the source loaded, which redirects to `dist/htmx.min.js`. 50,917 bytes; its own `version:"2.0.4"` string is in the file. SHA-256 `e209dda5c8235479f3166defc7750e1dbcd5a5c1808b7792fc2e6733768fb447`, pinned by `test_web.py::test_the_vendored_library_is_the_recorded_file`. The app serves it at `/static/htmx.min.js` from one explicit route; nothing else in the folder is served. The file has no final newline, so the `trailing-whitespace` and `end-of-file-fixer` hooks would have changed it: both exclude it by exact path in `.pre-commit-config.yaml`. It is 50 kB, well under the large-file limit. The minified file carries no licence text, and no second download was made, so `htmx-LICENSE.txt` holds the Zero-Clause BSD text the htmx package declares, with a line naming the file and version.

`git grep -nE "https?://" -- src/keisaku/templates src/keisaku/web` returns one line: `htmx-LICENSE.txt` line 1, `https://htmx.org`, the project's own address in its licence notice. The minified file contains no address at all. `git grep -inE "shoshin|peak|RATIFY|works\.json|~/Vaults|sageframe|atmarcus|glean|jodo|jikid|syncthing|indexer"` over `src tests docs` returns nothing.

### Acceptance, each checked by command

- Every screen through the test client, twice: `test_dashboard_acceptance.py::test_every_screen_answers_for_every_level` (types, themes, two doors, a family with a lead, a member and an attached project, a companion, labels, a read-only project, two folders carrying one id; the Projects page in View, Edit and read-again, the desk and its count, the families editor, each detail page, each stop-tracking preview, the script) and `test_every_screen_answers_for_a_manifest_of_only_projects` (no Type or Door column, no grouping, no classification panel, no door control on the page, the desk or the detail page; no page names an outside host).
- A judgment on each surface lands in the right file and survives `refresh_all`: `test_a_judgment_on_each_surface_lands_in_its_file_and_survives_a_refresh` (the Projects page's judge form, the desk, the detail page, the classification panel; every other state file unchanged) and `test_a_family_judgment_lands_in_the_manifest_and_survives_a_refresh`.
- A write to the read-only project is refused on all four write routes with "vendored is read-only: keisaku never writes into its folder", and its folder is byte-for-byte unchanged. A write to the shared id is refused on all four with a sentence saying more than one project carries it and to give one another id; neither state file changes.
- `test_the_labels_change_the_words_on_the_page`: `labels: {door: Section, family: Range, lead: Summit}` gives the Section column and grouping, a "Ranges" link and page, and the Summit control and role; removing them restores Door, Families and Lead. `test_web_families.py::test_the_words_come_from_the_labels` covers the families editor and detail page.
- `test_the_chain_pane_lists_the_chain_and_opens_one_document`: the page's chain data lists K1, K3, K4 and K6 and two hos (one from its document, one planned in the overview), the ho document opens through the mocked opener, and a path or an unknown key in place of a key is refused without opening anything. `test_web_documents.py` adds the traversal cases (`/chain-doc/../README.md`, encoded `..%2F`, a key-shaped string, a bare filename) and names in a state-summary block that climb out of the process folder: they stay plain text, and the server never holds a key for them.
- Stop-tracking removes a project whose folder is gone: `test_stop_tracking_removes_a_project_whose_folder_is_gone` and two cases in `test_web_tracking.py` (with and without a declared `id`); the desk lists such registrations with a link to remove them.
- The full stack, as above.

### The real run

In a scratch folder: two invented projects (`lantern`, `orchard`), each a git repository with a README, a Kamae 6 and one ho document, and a manifest with a type and a family. `keisaku refresh` wrote both state files. `keisaku serve --manifest keisaku.yaml --port 57589` (a free port found by binding port 0 on 127.0.0.1) printed `keisaku: the dashboard is at http://127.0.0.1:57589/ (Ctrl-C stops it)`. Fetched with curl:

| Path | Status | Title |
|---|---|---|
| `/` | 200 | `keisaku — Projects · 2026-12-12` |
| `/work/lantern` | 200 | `lantern — keisaku` |
| `/desk` | 200 | `Bulk edit — keisaku` |
| `/families` | 200 | `Families — keisaku` |
| `/static/htmx.min.js` | 200 | 50,917 bytes |
| `/` with `Host: evil.example` | 403 | |

The process was stopped and the port checked free afterwards. The source has headless-browser tests (`test_classification_browser.py`, run with Playwright and Chrome when installed). Playwright is not installed here and installing it would need the network, so they were not ported and not run. The page's layout and script have been checked through their rendered HTML only, never in a browser.

### Calls made under §8 rule 5

1. **The status row** gains `types`, `themes` and `featured`, now 24 keys, so the page renders from the envelope alone as the source's did. The vocabularies and labels reach the page from the manifest (`PageLevels`), not through `status.json`.
2. **The status envelope carries `chains`**, relative paths only. `chain_roots` stays in memory for the dashboard. A test proves chain text reaches `status.json` and never `public.json`.
3. **The chain's process folder.** `ho-process-private/` when it exists, as the closeout ingest reads it. Ported from the source and kept: when the private folder is absent but declared (listed in `.gitignore`, or named canonical in `AGENTS.md` or `CLAUDE.md`), the chain reports its source unknown rather than read the public derivative. This differs from the closeout ingest, which would read a Kamae 6 in `ho-process/` there. A `contract_path` inside a process folder names it; an absolute one or one with `..` is ignored for this. The inventory gains a `process` key.
4. **The overview's `### ho-NN` headings under `## Phase N` are read** when it has no structured `roadmap:`. That is not a legacy reader under rule 6: it reads how Ho overviews, this repository's included, are written today.
5. **Every document the chain reads loses its state-summary blocks first** (`parse_document`), as the Traps require.
6. **Document links are narrower than the source's.** The source would open any Markdown file under the project's root; here only files inside the process folder, plus the chain's own named documents (the README, a seed kept at the root, a state-summary file declared by `contract_path`). A name in the state-summary text that points elsewhere in the project stays plain text. Every other check is ported: Markdown only, regular and not executable, no hidden or `.app` part, no symlink along the path, a key from the last render, the file checked again when opened.
7. **The opener** is `/usr/bin/open` on macOS, as in the source, and `/usr/bin/xdg-open` on Linux; other platforms get no links. Only a loopback client on a loopback address, with no proxy headers and with an `Origin` header, may ask.
8. **Security guards added.** The trusted-host check now applies to every request, reads included, not only to writes. The dashboard shows private hot text, and a page elsewhere that resolves its own name to this computer (DNS rebinding) could otherwise read it. One consequence: started with a wildcard `--host`, it answers only on the loopback names, so the page cannot be viewed from another machine by its IP address; `--host <name>` is the way to do that, and its help warns what that shows. The companion-role route now refuses a `via` that is not a companion of the project in the address; the source would rewrite any companion's role. The API documentation pages are off (`/docs`, `/openapi.json` return 404). Every source guard was ported with its tests: exact host authority, same-origin writes, `Sec-Fetch-Site`, the signed stop-tracking confirmation, the opener's checks.
9. **Kind became Type.** The source's Kind column and grouping came from the removed `media` field. The Type column shows a project's first type, and grouping by type follows the vocabulary's order; both appear only when types are declared. Projects in no family are grouped by type when types are declared, else as one group.
10. **Visibility** is a Private or Public select. **Prominent** is a tick shown only for a public project that is not a companion: ticked means prominent unless said otherwise (the judgment is withdrawn), unticked writes `false`. This mirrors the source's tick for its old listed field. A `prominent: true` written by hand shows ticked; unticking and ticking again leaves it absent.
11. **Door controls** offer "none" to withdraw a door, and the source's "Door feature" reads "Introduces its door" (the `featured` field's job), with the door word from `labels`.
12. **The families editor** keeps its link in the header even when no families are declared, because it is where the first one is made. The Projects page shows no family heading or grouping until one exists. Closeness is free text, as the schema now has it; the lead is a select of the members; attached projects stay a text edit, as they were in the source.
13. **Not ported**, as instance-specific: the writings screen, the `/status` bookmark redirect, catalogue and essay branches, manifest-held door judgments, and `english_name`, which dropped Japanese characters from names and title-cased ids. Names show as written. The detail page's comma-separated themes box went too: types and themes are judged in the classification panel, from the declared vocabularies.
14. **Words for a first-time reader.** "Reap" is "Read again" (`?reread=1`); "Drift ledger" is "Drift report"; the no-state-file note says to run `keisaku refresh`; refusals and section headings are plain sentences. The theme preference is stored as `keisaku.theme`.
15. **An id that two projects carry** gets a note in place of the judge form on the page and on the desk, a 409 page in place of its detail, and a 422 sentence on every write route.
16. **Routes.** `/work/{id}/classification` (no source kind) and `/work/{id}/links/role` (was `deployment/role`, after the field's new name).
17. **`keisaku serve`** keeps the source's default port, 8730, and binds to 127.0.0.1 unless `--host` says otherwise. It finds the manifest by the usual lookup and fails in one line on a missing or broken one.
18. **On the desk**, a withdrawn `in_production` shows the composed default, as in the source.

### Deferred

- The source's headless-browser tests, until Playwright and a browser are available. Until then the column layout for the varying sets of columns (`--cols`, `--meta`, and the narrow-width rules rewritten from fixed positions to cell classes) has not been seen in a browser.
- The plural rule does not know irregular words; a label like "Person" will read "Persons".
- The State Memory's trap about stop-tracking a project whose folder is gone is resolved here; the State Memory itself is left for the orchestrator to update.
