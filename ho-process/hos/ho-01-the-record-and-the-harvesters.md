---
created: 2026-12-12
status: complete
type: ho-document
project: keisaku
ho: "01"
kamae: 5
title: The record and the harvesters
---

# Ho 01 — The record and the harvesters

Port the record schema and the three harvesters from the source, cut to the schema in system design §3. Everything later in the build imports what this ho lands, so the field table is fixed here and welded by a test.

## Read first

- `ho-process/kamae-2-keisaku-system-design.md`, whole. §3 is this ho's specification; §8 is binding.
- In the source (read only): `src/keisaku/models.py`, `merge.py`, `statefile.py`, `headline.py`, `overlay.py`, `ingest/repo.py`, `ingest/closeout.py`, `ingest/description.py`, their tests, `tests/conftest.py`, `docs/state-summary-contract.md`, `docs/description-contract.md`.

## Deliver

In dependency order, each with its tests, each commit green:

1. `src/keisaku/models.py` — the record of §3.2. The `Ownership`, `Face`, `Classified` mechanism and the introspected maps port whole. Fields of §3.3 are gone, with their enums and legacy readers. `deployment` becomes `links`; `type` becomes `types`; `peak` becomes `family_role` with values `lead`, `member`, `attached`. `visibility` is a stored editorial field, private-face, values `private` and `public`; add a helper that answers whether a record is public, false when the field is absent. `extra` is `dict[str, Any]`, editorial, public. `status_bucket` values are `production`, `in-development`, `seed`.
2. `merge.py`, `statefile.py`, `headline.py`.
3. `ingest/repo.py`, `ingest/closeout.py`, `ingest/description.py`. The repo ingest stops deriving `media` and `status`. Its handling of SSH host aliases in a git remote becomes general: any `git@<alias>:<owner>/<repo>` remote yields an `https://github.com/<owner>/<repo>` link only when the alias plainly names GitHub; otherwise the remote is recorded as written. Port whatever the source does when that is already general.
4. `overlay.py`.
5. `docs/state-summary-contract.md` and `docs/description-contract.md`, reworded to stand alone.

`overlay.py` or an ingest may import a module that belongs to a later ho. Do not port that module early. Port the smallest piece needed, or leave the dependent function for the ho that owns it, and say which in Results.

## Acceptance

- A classification test fixes every field of §3.2 with its ownership and face, and fails if a field is added, removed, or reclassified.
- A test builds a record for an invented Ho project laid out in a temporary folder (README, git history, licence, a package manifest, `metadata/description.md`, a Kamae 6 with a state-summary block) and checks the cold fields and the hot layer.
- The state file written for that record carries no `state`, no `blocked`, no `family`, no `status_bucket`, and a headline only when one was authored.
- `uv run ruff format --check . && uv run ruff check . && uv run mypy && uv run pytest` passes, coverage at or above 90 percent.
- `git grep -inE "shoshin|peak|RATIFY|works\.json|~/Vaults|sageframe|atmarcus"` over `src tests docs` returns nothing.

## Review

Covered by the review at ho-03's close.

## Results

Closed 2026-12-12.

### What landed

| Commit | Content |
|---|---|
| `6610fb0` | `models.py`: the record of §3.2. `tests/conftest.py` (fixtures and git isolation), `test_isolation.py`, `test_classification.py` (the field-table weld), `test_edges.py`. |
| `dc99a00` | `merge.py`, `headline.py`, with tests. |
| `c23b4bc` | `ingest/closeout.py`, `ingest/__init__.py`, with tests. |
| `2967cee` | `statefile.py`, with tests. |
| `1adbeec` | `ingest/repo.py`, `ingest/description.py`, with tests. |
| `8bc075f` | `overlay.py`; `refresh.py` holding `derive_record` only; `test_overlay.py`, `test_derive_record.py`, `test_ho_project.py` (the invented-project acceptance test). |
| `9e18a14` | `docs/state-summary-contract.md`, `docs/description-contract.md`, rewritten to stand alone. |

275 tests pass. Line and branch coverage 100 percent (719 statements, 200 branches). `ruff format --check`, `ruff check`, and `mypy` (strict) are clean. The acceptance `git grep` over `src tests docs` returns nothing.

Acceptance, each checked by command:

- `tests/test_classification.py::test_schema_matches_the_field_table_field_for_field` fixes all 35 fields of §3.2 with ownership and face, in both directions.
- `tests/test_ho_project.py` lays out an invented project, Lantern, in a temporary folder: README, three commits of history, an MIT licence, a `pyproject.toml`, `metadata/description.md`, and a Kamae 6. It checks every cold field and the hot layer.
- In the same file, the state file written for that record carries no `state`, `blocked`, `family`, `status_bucket`, or `headline`, and no hot text at all. A headline appears in the file only after one is authored there, and it survives the next merge.

### Calls made under §8 rule 5

1. **Order of work.** `statefile.py` imports `is_closeout_issue` from the closeout ingest, so the closeout ingest landed before `statefile.py`. The other two ingests followed. Every commit is green.
2. **`refresh.py` holds `derive_record` alone.** The acceptance test needs one function that runs the three harvesters and assembles a record. That function is `derive_record`. It depends on nothing beyond this ho's modules, so it ported early, and `refresh.py` contains it alone. ho-02 adds the refresh loop (`refresh_repo`, `run_refresh`, `refresh_all`, `resolve_repo_root`) to the same file.
3. **The atomic write moved into `statefile.py`.** The source took it from `emit.py`, a module of the aggregate. It is now `statefile.write_atomically`, a public function. ho-03's `emit.py` should import it from there.
4. **`types` is a plain list that defaults to empty, like `themes`.** In the source, `type` could be None, which meant "use the manifest's assignment", while an explicit `[]` withdrew the assignment. The manifest no longer holds assignments (§4), so the distinction has nothing left to defer to. The source's special exemption that kept an empty classification list in the state file went with it.
5. **`extra` defaults to an empty mapping.** An empty mapping is not a fact, so `dump_record` drops empty containers (lists and mappings) at the top level, and the merge treats an empty container in the file as never judged. The helper that does this is `models.is_empty_declaration`.
6. **`is_public(record)`** is true when `visibility == "public"` and the record is not a companion. It ports the source's rule that a companion is never public and follows §5, under which a companion never appears in the feed.
7. **An edge without `edge_class` is narrative.** The source added this default to read imported data. It is kept as a general convenience for hand-written relationships, not as a legacy reader.
8. **Legacy readers removed under rule 6.** These go: the role aliases and `normalise_roles`, `migrate_door_fields`, the spec-1 headline-default handling in `persisted_dump` and `overlay_live`, and `rewrite_state_file`, whose only job was migrating older state-file shapes. `read_works` still drops any `state` it finds in a file. That is a guard against a hand-planted hot layer, not a format reader, so it stays.
9. **`STATE_FILE_VERSION` is 1, not the source's 2.** This repository has no earlier state-file shape. `SPEC_VERSION` (the projections) is also 1.
10. **GitHub host aliases.** A remote host normalises to `https://github.com/<owner>/<repo>` in two cases: it is `github.com`, or it is `github` or `github.com` followed by `-` or `_` and a suffix without dots (`github-work`, `github.com_personal`, matched case-insensitively). Any other remote is recorded as written. That includes a dotted host such as `github-corp.example.com`, which is a real server and not an alias. One exception carries over from the source as a safety rule: an http(s) remote always loses its userinfo, so a token never reaches the state file.
11. **`ho-process-private/`.** §7 names it. The closeout ingest's Kamae 6 glob searches `ho-process-private/` before `ho-process/`, because the private root is canonical when it exists. The `last_updated` derivation excludes `ho-process-private/` as bookkeeping, as it already excluded `ho-process/`. Both are tested. The source did neither.
12. **`classification()` runs at import.** §3.1 says an unclassified field fails at import. The source checked only on first use.
13. **Description contract.** D8 (essays) and D9 (the import from a catalogue file) are removed. D2's reserved frontmatter key is removed. The example is the invented project.

### Deferred

- The refresh loop in `refresh.py` goes to ho-02.
- `emit.py` goes to ho-03, which imports `statefile.write_atomically`.
- `derive_blocked`, the `in_production` default, and the `status_bucket` and family stamps are compose-time work in `aggregate.py` and `levels.py` at ho-03. The fields exist here; nothing stamps them yet.
- The rule that no type or theme list holds more than three entries was enforced in the source's manifest and editorial layers, not in the model. It goes to ho-02.
