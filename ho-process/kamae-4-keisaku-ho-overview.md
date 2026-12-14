---
created: 2026-12-12
status: living
type: ho-overview
project: keisaku
stage: kamae-4
kamae-chain: concept → system-design → readme → **ho-overview**
builds-on: kamae-2-keisaku-system-design
next: per-ho documents in ho-process/hos/
---

# keisaku — Ho Overview

Eight hos in three phases. The engine ports first, because every face reads it. The faces follow. The last phase makes the tool something a stranger can install, and proves it.

Each ho is one builder session against its own document in `ho-process/hos/`. The orchestrating session writes the ho document, launches the builder, checks the result against the acceptance criteria, and records the close here. The rules in system design §8 bind every ho.

## Phase 0 — Foundation

### ho-00 — Scaffold and chain

The repository, the verification stack, the sealed seed, the system design, this overview, the State Memory. No product code.

**Review:** none. No code.

## Phase 1 — The engine

### ho-01 — The record and the harvesters

`models.py` (the schema of system design §3), `merge.py`, `statefile.py`, `headline.py`, `ingest/repo.py`, `ingest/closeout.py`, `ingest/description.py`, `overlay.py`, with their tests. `docs/state-summary-contract.md` and `docs/description-contract.md`.

Done when a test builds a record for an invented Ho project from its files, and the classification test fixes the field table of §3.2 field for field.

### ho-02 — The manifest and the refresh loop

`manifest.py` (system design §4), `manifest_edit.py`, `refresh.py`, `live.py`, `editorial.py`, `tracking.py`, with their tests.

Done when `refresh` over a manifest of invented projects writes each `.keisaku.json`, leaves a `read_only` project untouched, and a judgment written through `editorial` survives the next refresh.

### ho-03 — The aggregate and the feed

`aggregate.py`, `levels.py` (the general third of the source's `portfolio.py`), `projection.py`, `status_projection.py`, `emit.py`, with their tests. `docs/portfolio-feed.md` and `docs/status-projection.md`.

Done when the three projections are written, and a test proves that no private-face field, no operational edge, no companion, and no project without `visibility: public` appears in `public.json`.

**Review:** yes, at this ho's close, covering ho-01 through ho-03. The schema is what everything else builds on, and the feed is the privacy boundary. Two passes at most.

## Phase 2 — The faces

### ho-04 — Command line, agents, watch

`cli.py` with the new `init` and `add`, `mcp_server.py`, `watch.py`, with their tests. `docs/watch.md` and `docs/mcp-face.md`. `.env.example`.

Done when `keisaku init`, `keisaku add`, `keisaku refresh`, and `keisaku status` run end to end in a temporary folder, and the six MCP tools answer.

### ho-05 — The dashboard

`web/`, `status_page.py`, `chain.py`, `chain_documents.py`, and the templates, with their tests. Headings and controls read from the manifest's `labels`.

Done when `keisaku serve` shows Projects in View and Edit, project detail, the desk, the families editor, and the chain pane for invented projects, and a manifest with no tag levels renders without empty controls.

### ho-05.1 — Demo workspace and layout

Inserted 2026-12-12. A script that builds a demo workspace of invented Ho projects, a script that photographs the dashboard from it, and the layout defects those photographs show. The README at ho-06 uses the same workspace and pictures.

Done when the capture script writes every image and its width checks pass at phone and tablet widths.

## Phase 3 — For someone else

### ho-06 — First run and the documents

`README.md` (Kamae 3) written for a Ho practitioner who has never seen keisaku, with screenshots of the real tool taken from the demo workspace (ATM, 2026-12-12: "make sure there is a really good readme with screenshots"). `APPROACH.md` drafted. `docs/architecture.md`. `examples/` with a manifest and two invented Ho projects a reader can run against. `LICENSE`. A continuous-integration workflow that runs the verification stack.

Done when a fresh clone, following the README alone, reaches a dashboard of the example projects.

### ho-07 — Proof

The tool run against public copies of three real Ho projects, reproducing the two dashboard views shown on the project site. A sweep of the working tree and the whole history for private names, paths, hosts, and credential-shaped strings. The whole-system independent review.

Done when the seed's success criteria are each answered with evidence, except the one that needs ATM's instance.

**Review:** yes. The completed system, by a reviewer from a different model family, per the antagonist-review procedure.

## Gates that are ATM's

- **Voice.** `README.md` and `APPROACH.md` are published under his name. He reads both before release.
- **Publish.** Creating the public repository, pushing, and the first tag.
- **Cutover.** Moving his instance onto this tool. Separate work, in his private repository, after publish.

## What is not in this sequence

Everything in system design §9.

## Build record

Appended at each ho close.

- **ho-00 close — 2026-12-12.** Repository scaffolded at a local working folder; no remote. Seed sealed on ATM's ratification. System design and this overview authored by the build agent under his standing go.
- **ho-01 close — 2026-12-12.** The record and the harvesters, at `a882883`. 275 tests, 100 percent coverage. The field table is welded by a classification test.
- **ho-02 close — 2026-12-12.** The manifest and the refresh loop, at `136aa99`. 484 tests, 99.8 percent coverage. A read-only project is never written; one write path for judgments.
- **ho-03 close — 2026-12-12.** The aggregate and the feed, at `350b40d`. 647 tests, 99.85 percent coverage. Phase 1 complete. Two boundary tests guard `public.json`, one driven by the classification itself. Independent review of ho-01 through ho-03 dispatched against this revision.
- **ho-04 close — 2026-12-12.** Command line, agents, watch, at `58c2e1d`. 832 tests. First run works end to end from an empty folder.
- **Review, ho-01 through ho-03 — 2026-12-12.** Pass 1 by a GPT-family reviewer at `350b40d`: Return, eleven must-fix findings and one documentation correction, two of them paths by which private text or credentials could reach the feed. All repaired at `c2dccbe`. Pass 2 dispatched.
- **ho-05 close — 2026-12-12.** The dashboard, at `e803ab0`. 1226 tests. Reads are host-checked as well as writes; the script library ships in the package.
- **Review, ho-01 through ho-03, pass 2 — 2026-12-12.** Return at `c2dccbe`: six findings resolved, six open in narrower form, one new. The cycle stopped at its ceiling. Second repairs at `5bbd440`, each with an invariant map, unreviewed and carried into ho-07's review.
- **ho-05.1 close — 2026-12-13.** Demo workspace and layout, at `7249e2f`. Six invented Ho projects built deterministically; nine images captured from them by script, with width checks at phone and tablet sizes. 1519 tests.
- **ho-06 close — 2026-12-13.** First run and the documents, at `dd4b0fa`. Both README walk-throughs run as written from a fresh clone. The fact-check found six sentences in the two voice documents that the code did not support; corrected. No `examples/` folder: the demo workspace script replaces it.
- **ho-07 close — 2026-12-13.** Proof, at `83e77c5`. The watch's signal deadlock repaired and run 200 times clean. The tool run on six public Ho projects; seven defects found on real-shaped content and repaired. The sweep found no credential and nothing private that exists only in history. The whole-system review returned findings on both of its passes; all repaired, twelve commits. Closed on the owner's instruction without the third pass and without a reviewer's Pass; known limitations filed as issues. Phase 3 complete. The build is complete; what remains is the owner's.
