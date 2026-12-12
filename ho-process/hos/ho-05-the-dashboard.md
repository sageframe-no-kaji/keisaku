---
created: 2026-12-12
status: in-progress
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

*Filled by the builder at close.*
