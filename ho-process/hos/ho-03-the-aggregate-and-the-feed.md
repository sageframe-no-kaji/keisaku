---
created: 2026-12-12
status: in-progress
type: ho-document
project: keisaku
ho: "03"
kamae: 5
title: The aggregate and the feed
---

# Ho 03 — The aggregate and the feed

Port composition and the three projections. This ho lands the privacy boundary: what may leave the machine in `public.json`, and the proof that nothing else can.

## Read first

- `ho-process/kamae-2-keisaku-system-design.md`, whole. §3.5, §4.1 and §5 are this ho's specification; §8 is binding.
- The Results sections of `ho-process/hos/ho-01-*.md` and `ho-02-*.md`: the calls already made and what each deferred to this ho.
- In the source (read only): `src/keisaku/aggregate.py`, `portfolio.py`, `projection.py`, `status_projection.py`, `emit.py`, the remaining parts of `live.py`, and their tests (`test_aggregate.py`, `test_projection.py`, `test_status_projection.py`, `test_companions.py`, `test_edges.py`, `test_portfolio_*.py`, `test_usage_availability.py`, and any other test that exercises these modules). `docs/status-projection.md`.

## Deliver

In dependency order, each with its tests, each commit green:

1. `aggregate.py` — composition added to the file ho-02 started: the union of records, the normalised edge list with inferred inverses, the drift report, and the compose-time stamps ho-01 deferred (`blocked`, the `in_production` default, `status_bucket`, `family` and `family_role`, companions and their link on the parent). The inverse-edge rule is keisaku's own; state it in the module and in the feed contract without reference to any other program.
2. `levels.py` — the general third of the source's `portfolio.py`: validate each project's `types`, `themes`, and `door` against the manifest's vocabularies and flag unknown ids in the drift report; give a companion of a project its parent's `types` and `themes` where the source did. Everything about essays, a catalogue, an overlay file, and renamed ids is left behind.
3. `projection.py` — the public projection of §5. Strip by the face map. Only projects for which `is_public` is true. Narrative edges only, and only edges whose both ends are in the feed. The envelope carries the spec version, `generated_at`, `labels`, and the vocabularies (`types`, `themes`, `doors`, `families`), with a family or door listed only when a public project uses it.
4. `status_projection.py` and the rest of `live.py` (`compose_live`, `compose_focused`).
5. `emit.py` — writes `full.json`, `status.json`, `public.json` atomically to the projections folder, using `statefile.write_atomically`.
6. `docs/portfolio-feed.md` — the feed contract a site author reads: every key in the envelope and in a work, its type, when it is absent, the edge and inverse rules, and the promise about what never appears. `docs/status-projection.md`, reworded to stand alone.

Shared helpers ho-02 left as local copies (`tracking._cold_members`) move to their shared home here if this ho ports that home.

## Acceptance

- A test composes a manifest of invented projects that exercises every tag level (types, themes, two doors with a featured project, a family with a lead and an attached member, a companion) and checks `full.json` against expected values.
- **The boundary test.** Over that same composition, with hot state, a `BLOCKED:` holdup, `usage`, operational edges, a private project, an unjudged project, a read-only project, and a companion all present: `public.json` contains no private-face field anywhere, no text from any state-summary block, no operational edge, no edge pointing at a project outside the feed, no companion as a work, and no project whose visibility is absent or `private`. The test searches the serialised JSON for the planted private strings as well as checking keys.
- A second boundary test is driven by the classification itself: for every field the face map calls private, a record carrying a sentinel value in that field yields a feed in which the sentinel does not appear. A new private field added later is covered without editing the test.
- A manifest with only `projects:` composes and emits all three files.
- `extra` reaches the feed as written.
- The full stack passes, coverage at or above 90 percent.
- `git grep -inE "shoshin|peak|RATIFY|works\.json|~/Vaults|sageframe|atmarcus|glean|indexer"` over `src tests docs` returns nothing.

## Review

Independent review at this ho's close, covering ho-01 through ho-03, by a reviewer from a different model family. Two passes at most. The orchestrating session runs it.

## Results

*Filled by the builder at close.*
