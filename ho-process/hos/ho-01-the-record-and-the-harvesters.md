---
created: 2026-12-12
status: in-progress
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

*Filled by the builder at close: what landed, commit hashes, test count and coverage, every call made under system design §8 rule 5, anything deferred to a later ho.*
