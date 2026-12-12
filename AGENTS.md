# keisaku

警策 Keisaku — the Ho System's dashboard. It reads the documents a Ho project already keeps (README, Kamae chain, git, the state-summary block), derives where each project stands, and serves one picture. It holds no truth of its own.

## Entering this repository

1. Read `ho-process/kamae-6-keisaku-state-memory.md` for the current state and the NEXT pointer.
2. Verify it by command: `git log`, `uv run pytest`. The State Memory is non-canonical.
3. Read `ho-process/kamae-2-keisaku-system-design.md`. Section 8 binds all work here.
4. Work one ho at a time, per `ho-process/kamae-4-keisaku-ho-overview.md`, against its document in `ho-process/hos/`.

## Rules

- Verification stack green before every commit: `uv run ruff format`, `uv run ruff check`, `uv run mypy`, `uv run pytest` (90 percent coverage enforced).
- This repository is public. Nothing private goes into it: no real project names as fixtures, no personal paths, hosts, or account names, no credentials.
- `ho-process/` is tracked and public. Write it knowing that.
- `.keisaku.json` is a regenerated artifact. Never hand-edit one.
- No AI names in commits, pull requests, or files.
- Stage explicit paths. Never `git add -A`.
- Pushing, tagging, and releasing wait for the practitioner.

## Ho process

- `ho-process/kamae-1-keisaku-seed.md` — Kamae 1, sealed
- `ho-process/kamae-2-keisaku-system-design.md` — Kamae 2
- `README.md` — Kamae 3
- `ho-process/kamae-4-keisaku-ho-overview.md` — Kamae 4
- `ho-process/hos/` — per-ho documents (Kamae 5)
- `ho-process/kamae-6-keisaku-state-memory.md` — Kamae 6
