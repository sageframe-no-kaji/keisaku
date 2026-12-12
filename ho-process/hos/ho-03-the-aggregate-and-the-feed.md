---
created: 2026-12-12
status: complete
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

Closed 2026-12-12.

### What landed

| Commit | Content |
|---|---|
| `896a7da` | `aggregate.py` composition: `Edge`, `Aggregate`, `infer_edges` (the inverse-edge rule, stated in the module), `assemble`, `compose`, `full_envelope`, the stamps (`family`, `family_role`, `blocked`, `status_bucket`, the `in_production` default), the companion links and edges, `feed_ids`, the drift flags. `test_aggregate.py`, `test_companions.py`. |
| `4538da5` | `levels.py`: vocabulary checks, companion inheritance, `companion_parent`, `records_by_id`. `test_levels.py`. |
| `b152131` | `projection.py`: `public_projection`, `public_envelope`, `public_family`, `is_public_address`. `test_projection.py`, with the classification-driven sweep at the projection. |
| `38b8cba` | `status_projection.py`; `compose_live` and `compose_focused` in `live.py`; `tracking._cold_members` now calls `status_projection.entry_members`. `test_status_projection.py`, live tests. |
| `c15648f` | `emit.py`. `test_emit.py`; `test_feed_boundary.py`, the acceptance composition and both boundary tests. |
| `dcf5be8` | `docs/portfolio-feed.md`, `docs/status-projection.md`; `test_feed_docs.py`, which fails if a public field or a status row key is added without the contract naming it. |

647 tests pass. Line coverage 100 percent (1982 statements); branch coverage 696 of 700 (the four partial branches predate this ho), 99.85 percent in total. `ruff format --check`, `ruff check`, and `mypy` (strict) are clean. The acceptance `git grep` over `src tests docs` returns nothing.

Acceptance, each checked by command:

- `test_feed_boundary.py` composes seven invented projects from a commented `keisaku.yaml`: two types, two themes, three doors (two used by public projects, one only by a private one) with a featured project, a family with a lead, a member and an attached project, a second family only private projects use, and a companion. `test_the_full_projection_carries_every_level_as_expected` checks `full.json`: order, stamps, inherited levels, the injected link, labels, vocabularies, the whole edge set, and the exact drift.
- The boundary test over that composition, on disk: every Kamae 6 carries planted text, the lead has a `BLOCKED:` holdup and an authored headline, `usage` is judged, there are operational edges with a planted note, a private project, an unjudged project, a read-only project with a planted state file claiming `visibility: public`, a companion with a hand-planted `visibility: public`, and a remote naming a private host. The serialised `public.json` is searched for every planted string and for the private keys, ids, door and family names, and the folder path; a control test finds the same strings in `full.json` and `status.json`.
- The classification-driven test, twice. `test_projection.py` plants an unvalidated sentinel in every private field (any type) and runs the projection. `test_feed_boundary.py` builds a valid sentinel for every private field that can hold free text, by walking the field's type, and runs it through `assemble` and the projection; a type the walker does not know fails the test rather than skipping it. Both read the private fields from `face_map()`, and both have a control that finds the same sentinel in a public field. Four mutations of the code (serialise every field, drop the visibility gate, keep every edge, copy hot text into a public field in compose) each fail the suite.
- `test_a_manifest_with_only_projects_composes_and_emits_all_three`.
- `test_extra_reaches_the_feed_as_written`, nested values and nulls included.

### Privacy paths found and closed

1. **The remote as written.** `repo` is derived and public. ho-01 records a non-GitHub remote as written, so a public project whose remote is an SSH or scp-style address or a local path would have put a private host or a home folder into the feed. The projection now carries `repo` only when it is an http(s) address with a host and no credentials; `full.json` keeps the remote.
2. **`articulated_in`.** A narrative edge kept in the feed could name a private project in `articulated_in`. It now crosses only when it names a project in the feed, and the strike is flagged `articulated-in-private`.
3. **Edges to anything outside the feed.** The source stripped edges whose target was a known project judged unlisted. The feed now keeps an edge only when its target is in the feed, so a dangling target or a private id never crosses.
4. **Two records with one id.** Two folders can derive one id (a private fork beside a public original, say). Judged per record, the public one would publish under an id the private one also answers to, and two public ones would publish one id twice. The source resolved a collision to the most restrictive choice. Here an id carried by two records is withheld from the feed entirely and flagged `duplicate-id-withheld` beside `duplicate-id`.
5. **Private values never serialised.** The projection dumps with `include=` the public field set, read from the face map at call time, so a private field's value is never serialised, rather than serialised and then dropped.

One designed crossing, for the record: a companion's `companion_role` is a private field, and its value becomes the `role` of the link the companion puts on its parent, which is public. System design §4.1 asks for exactly that.

### Calls made under §8 rule 5

1. **The drift report's `tree_issues` became `levels`.** ho-02 left the choice here. Its source entries were the essay scan and the catalogue classification, both gone; the tag-level flags (`unknown-type`, `unknown-theme`, `unknown-door`) now live in `levels`.
2. **An unknown id is dropped from the composed record.** The source did this for types and themes and flagged; it kept an unknown door and then kept the work out of the feed. Here all three are dropped from the in-memory record and flagged, so no projection carries an id its vocabulary cannot name. The state file is untouched.
3. **The door gate is not ported.** The source refused to publish a work without a door once doors were declared, and flagged `door-missing` for every such work. System design §5 makes visibility the feed's one gate and §4.1 makes doors optional, so a public project without a door is published. `door-missing` is not ported.
4. **A companion of a project takes its parent's types, themes and door.** The source gave a companion its parent's themes and door and a fixed type id from its own vocabulary. The fixed id is instance-specific; ho-02's editorial path already refuses all three on such a companion because it takes them from its parent, so all three are inherited. A companion of a family keeps its own; an unresolved companion carries none.
5. **`featured` is not defaulted to false.** The source stamped it false for every work once doors were declared. An editorial field is absent until judged; the feed contract says absent means not featured.
6. **`status_bucket` and `in_production` are always stamped**, not only when a type vocabulary is declared, and the bucket values are the schema's three. No `status_bucket_vocabulary` block is emitted; the contract names the values.
7. **A companion's hand-planted `visibility: public`** is flagged `companion-visibility` and left in the record, where `is_public` ignores it. The source overwrote the field.
8. **The edge-to-private flag** covers narrative edges only. Operational edges are never in the feed, so their absence is not a strike.
9. **The public envelope** is `keisaku`, `generated_at`, `labels`, `types`, `themes`, `doors`, `families`, `works`, in that order. A family in the feed is `{id, name, closeness?, lead?, links?}`: `peak_id` became `lead`, absent rather than null when the lead is not in the feed, and `deployment` became `links`. Types and themes cross whole, as this ho specifies; doors and families only when a work in the feed uses them.
10. **The full envelope** adds `labels`, `types` and `themes`, and its families carry their members and attached lists.
11. **The status row** drops `status`, `media` and `listed`, and adds `door` and `visibility` (`public` only when `is_public`; absent and companion read `private`). Twenty-one keys, always present. The source's conditional portfolio keys are not ported.
12. **`emit_projections`** takes an optional `today` for `age_days`, refuses an output folder inside a read-only project, and no longer removes an older HTML export, which belonged to one instance's history.
13. **`cold_members`** resolves the tag levels through `levels.classify`, as compose does; the source applied its manifest-held door defaults, which are gone.
14. **`PendingStateRecord`** is `PendingRecord`. `pending_registration` keys on a declared `id` as the source keyed on `work_id`.
15. **The companion edges' note** is `manifest`, the relation's one home.

### Deferred

- The status envelope's `chains` and `chain_source_entries` / `chain_source_root` need `chain.py`, which is ho-05's.
- The CLI's `aggregate` command and the watch, which call `emit_projections`, are ho-04's.
- Whether the dashboard reads tag-level keys from `status.json` (types, themes) is ho-05's; only `door` is on the row now.

### Observation for review

`tags` and `tech_stack` are derived and public. For a public project whose repository is private, its declared dependency names reach the feed. That is the schema's classification, not a leak this ho can close without changing §3.2, so it is left as found.
