---
created: 2026-12-12
status: complete
type: ho-document
project: keisaku
ho: "02"
kamae: 5
title: The manifest and the refresh loop
---

# Ho 02 — The manifest and the refresh loop

Port the manifest, its comment-preserving editor, the refresh loop, the live feed, the judgment write path, and registration removal. After this ho, a manifest of projects can be refreshed and judged from Python.

## Read first

- `ho-process/kamae-2-keisaku-system-design.md`, whole. §4 is this ho's specification; §8 is binding.
- `ho-process/hos/ho-01-the-record-and-the-harvesters.md`, Results: the calls already made and what was deferred to this ho.
- In the source (read only): `src/keisaku/glean.py`, `manifest_edit.py`, `refresh.py`, `live.py`, `editorial.py`, `tracking.py`, and their tests (`test_glean.py`, `test_manifest_edit.py`, `test_refresh.py`, `test_live.py`, `test_editorial.py`, `test_stop_tracking.py`, `test_pending_registration.py`, `test_companions.py`, and any other test that exercises these modules).

## Deliver

In dependency order, each with its tests, each commit green:

1. `src/keisaku/manifest.py` — the source's `glean.py` cut to §4. The file is `keisaku.yaml`. `repos` becomes `projects`; an entry's `work_id` becomes `id`; `read_only` is new. `FamilyEntry` uses `lead`, `members`, `attached`; `closeness` is an optional free string. `types` maps id to label; `themes` maps id to `{label, description}`; `doors` as in the source; `labels` maps a level key to a display word. Everything §4 lists as gone is gone. Path rules per §4: `~` expands, a relative path resolves against the manifest's folder, and `KEISAKU_ROOT_MAP=<from>=<to>` rewrites a leading prefix at call time. Manifest lookup order per §4 lives here as one function the faces will call.
2. `manifest_edit.py` — round-trip writes that keep comments and layout. Add what `keisaku add` will need: appending a project entry to an existing manifest, and writing a fresh manifest.
3. `refresh.py` — the refresh loop added to the file ho-01 started. A `read_only` project is derived and never written.
4. `live.py`.
5. `editorial.py` — the single write path for judgment fields. It enforces the rules the model does not: ids for `types`, `themes`, and `door` must exist in the manifest's vocabularies when the manifest declares any; at most three types and three themes. Writing to a `read_only` project is refused.
6. `tracking.py`.

A module here may import something that belongs to ho-03 (the aggregate, levels, projections). Do not port it early. Port the smallest piece needed or leave the dependent function for ho-03, and say which in Results.

## Acceptance

- A test refreshes a manifest of three invented Ho projects in a temporary folder, one of them `read_only` and one a companion. Each writable project gets a `.keisaku.json`; the read-only project's folder is byte-for-byte unchanged.
- A judgment written through `editorial` (for example `importance`, `visibility`, `types`) is in the state file and survives a second refresh. A write to a derived field is refused. A write of an unknown type id is refused when the manifest declares types.
- A manifest written by hand with comments keeps every comment and its key order after an edit through `manifest_edit`.
- A manifest with only `projects:` loads, refreshes, and reads live.
- A relative project path resolves against the manifest's folder, and `KEISAKU_ROOT_MAP` rewrites a prefix; both tested.
- The full stack passes, coverage at or above 90 percent.
- `git grep -inE "shoshin|peak|RATIFY|works\.json|~/Vaults|sageframe|atmarcus|glean"` over `src tests docs` returns nothing.

## Review

Covered by the review at ho-03's close.

## Results

Closed 2026-12-12.

### What landed

| Commit | Content |
|---|---|
| `577a4e1` | `manifest.py`: the manifest of §4, its path rules, `KEISAKU_ROOT_MAP`, and the lookup order. `test_manifest.py`. |
| `c6f68ba` | `manifest_edit.py`: round-trip writes, the families editor, `add_project`, `new_manifest`, `set_vocabularies`. `test_manifest_edit.py`. |
| `580578f` | `refresh.py`: `derive_entry_record`, `resolve_repo_root`, `refresh_repo`, `run_refresh`, `RefreshReport`, `refresh_all`. `test_refresh.py`. `conftest.py` gains `make_project`, `write_state`, `snapshot`. |
| `95911af` | `aggregate.py` with the per-entry readers only; `live.py`; the companion edits in `manifest_edit.py`. `test_live.py`, companion tests. |
| `be78252` | `editorial.py`. `test_editorial.py`. |
| `df8fa61` | `tracking.py`. `test_tracking.py`. |
| `871abc5` | `test_manifest_projects.py`: the acceptance tests over three invented projects. |
| `7b9a872` | Test wording: the retired family words out of `test_manifest.py`, so the acceptance grep is clean. |

484 tests pass. Line coverage 100 percent (1570 statements); branch coverage 538 of 542, 99.81 percent in total. `ruff format --check`, `ruff check`, and `mypy` (strict) are clean. The acceptance `git grep` over `src tests docs` returns nothing.

Acceptance, each checked by command:

- `test_manifest_projects.py` lays out `lantern`, its companion `lantern-site`, and a read-only `wick-vendored`, named by relative path in a commented manifest. `refresh_all` writes the two writable state files; the read-only folder, `.git` included, is byte-for-byte unchanged and has no state file.
- In the same file, `importance`, `visibility`, and `types` written through `write_editorial` are in the state file after a second refresh. A write to `repo` is refused as derived, an unknown type id is refused against the declared `types`, a write to the read-only project is refused, and the file is unchanged by all of them.
- `test_manifest_edit.py` checks every comment and its order after each edit; `test_manifest_projects.py` checks a hand-written manifest's comments and key order after `add_project` and `create_family`.
- `test_a_manifest_with_only_projects_loads_refreshes_and_reads_live`.
- Relative paths: `test_manifest.py` (three tests) and the acceptance file. `KEISAKU_ROOT_MAP`: five tests in `test_manifest.py` and an end-to-end refresh in the acceptance file.
- The overlay hazard ho-01 flagged is pinned by `test_editorial.py::test_a_read_through_the_overlay_never_reaches_the_file`: after a live read and a persisted-feed read, both carrying a derived headline, an editorial write and a refresh leave no headline in the file, and the next read follows a changed NEXT.

### Calls made under §8 rule 5

1. **Order of work.** The companion edits in `manifest_edit.py` find their entry through `live.home_entry`, so they landed with `live.py`, after the families editor. Every commit is green.
2. **`aggregate.py` holds the per-entry readers only.** `live.py` needs `DriftReport`, `RepoOrigin`, `stamp_entry`, `load_entry_records`, and `load_overlaid_records`, which live in the source's `aggregate.py`. They ported early and alone, the way `derive_record` did in ho-01. ho-03 adds composition to the same file. `DriftReport` keeps all five of the source's lists, `tree_issues` included, because the source's classification also writes to it; ho-03 decides whether it stays.
3. **`live.py` without composition.** `compose_live` and `compose_focused` need `assemble` and the status projection's membership, so they wait for ho-03. What landed: `live_entry_records` (the source's private per-entry function, now public), `live_records(manifest, drift)`, which returns the record and origin pairs `compose_live` will hand to `assemble`, and `home_entry`.
4. **A live read seats a declared `id` and survives a torn state file.** The source's live read called `refresh_repo`, which seats no declared id, so a project not yet refreshed showed its folder's id. It now derives through `derive_entry_record`. A state file that is not valid JSON is flagged `unreadable-state-file` and the derivation is served, where the source raised.
5. **`run_glean` is not ported.** Its write gate let the source write only its own state file while reading the others, a rule of that one instance. `refresh_all` is the manifest walk, and `refresh_repo(write=False)` is the pure read.
6. **Read-only projects.** §4 says a read-only record is derived fresh at every read and carries no judgments. So `load_entry_records` and the live read derive it and ignore any `.keisaku.json` in its folder (someone else's file), and no `missing-state-file` is flagged for it. `refresh_all` skips it, and any entry whose state file would land inside a read-only folder, and lists both in a new `RefreshReport.read_only`. `editorial` refuses a read-only entry by name and, by path, any write into a read-only folder. `read_only_source` and `require_writable_source` port from the source but key on `read_only` entries.
7. **Relative paths.** A project entry keeps its `path` as written, so the editor can still find its YAML item. A private `_base`, set by `parse_manifest` to the manifest's absolute folder, anchors a relative path in `root()`. An entry built in code with no manifest resolves against the working folder.
8. **`KEISAKU_ROOT_MAP`.** One `<from>=<to>` pair. `<from>` is compared with the path as written (so `~/code=...` matches `~/code/x`), then with the path made absolute (so `/home/a/code=...` matches it too). `<to>` may use `~`. Empty means unset; a value without both halves raises `ValueError` naming the variable. `contract_path` is project-relative and never mapped. Read at call time.
9. **Lookup.** `locate_manifest(explicit)` returns the `--manifest` path, else `KEISAKU_MANIFEST`, as named even when no file is there, so a load names the missing file. Otherwise it returns `./keisaku.yaml` or `~/.config/keisaku/keisaku.yaml` when one exists, else None. `projections_dir` names `aggregate/` beside the manifest for ho-03.
10. **Validation in memory.** `apply_edit` validates the candidate with `parse_manifest(text, path)` rather than writing it to a temporary folder. Errors name the real file, and relative paths resolve against the real folder while an edit is checked. The source validated companion edits without any base.
11. **Families.** `role_of` returns `lead` for the lead, `member` for the other members, and `attached` for the attached. The source called every member a summit and the attached its subordinates; three values need the lead told apart. `closeness` is an optional free string: `create_family` writes no line without one, `set_closeness(None)` or a blank label removes the line, and `set_lead` lands after `closeness` when present and after `name` otherwise.
12. **Themes and labels.** A theme's `description` is optional. `labels` takes any key with a non-blank word; which keys the dashboard reads is ho-05's to fix, so keys are not checked here.
13. **Tag ids.** `manifest.check_tag_ids` holds the three-distinct-ids rule always and checks ids against the vocabulary only when the manifest declares one, per this ho. The error lists the declared ids.
14. **One editorial write path.** The source had two: re-validate and re-serialize, or patch the raw JSON to keep older metadata, essay frontmatter, and manifest-held judgments. Only the first remains (§8 rule 6). `set_visibility`, `write_door_field`, the essay and catalogue branches, and `_replace_source` are gone; visibility is a plain editorial write. `write_tags` replaces `write_classification` for `types` and `themes`. An empty mapping withdraws a judgment as an empty list does, so `extra: {}` clears it.
15. **Door judgments.** A door is checked only when doors are declared, and None withdraws one. The source refused every door with no vocabulary declared, and refused None.
16. **Companion judgments.** The source refused a companion's `listed`; here a companion refuses `visibility`, since §5 keeps a companion out of the feed. A companion of a project refuses `door`, `types`, and `themes`, which it takes from its parent; a companion of a family takes its own. Every withdrawal is allowed, where the source allowed it only for `listed`.
17. **Stop tracking.** The catalogue and writings branches are gone, and `Registration` drops its key, which is always `projects`. Identity for a project with no readable record comes from `_cold_members` in `tracking.py`, a minimal port of the source's `status_projection.entry_members(live=False)`. One source behaviour is kept as found: a project whose folder no longer exists has no record and no bare row, so `stop_target` reports that nothing matches. Removing a deleted project's entry is then a text edit. That is worth revisiting when the dashboard ports.
18. **`add_project` and `new_manifest`.** `add_project` writes the path as given and refuses a folder already registered (compared resolved) or an `id` another entry registers. It seats `projects:` after `version` when absent. `new_manifest` writes the smallest valid manifest, with a comment naming the optional levels, creates its folder, and refuses to overwrite.
19. **`set_vocabularies`** replaces the source's paired type and theme setter. Each level is optional, and a theme is `{label, description}`.

### Deferred

- `compose_live` and `compose_focused` to ho-03, built on `live_records` and `assemble`.
- `status_projection.entry_members`, `pending_registration`, and the bare-row record type to ho-03 or ho-05. `tracking._cold_members` should then call the shared one.
- The source's `test_companions.py` tests composition (link injection, companion edges, drift) and goes to ho-03. The web halves of `test_stop_tracking.py` and `test_pending_registration.py` go to ho-05; their module-level logic is in `test_tracking.py`.
- No editor writes `companion_url`, `labels`, or `doors`; the source had none either. ho-05 adds them if the dashboard needs them.
