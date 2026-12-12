---
created: 2026-12-12
status: in-progress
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

*Filled by the builder at close.*
