---
created: 2026-12-13
status: in-progress
type: ho-document
project: keisaku
ho: "06"
kamae: 5
title: First run and the documents
---

# Ho 06 — First run and the documents

Everything a stranger meets before the code: the README, the approach, the architecture, the licence notices, and the checks that run on every push.

## Split of the work

- **`README.md` and `APPROACH.md`** are written by the orchestrating session in the practitioner's voice and committed as drafts with this ho's opening. They are published under his name and wait for his read. The builder does not rewrite them. The builder does check every command, path, file name, output sample and factual claim in both against the repository, fixes what is wrong in place with the smallest change, and lists each correction in Results.
- **Everything else below** is the builder's.

## Read first

- `AGENTS.md`; `ho-process/kamae-2-keisaku-system-design.md`; `ho-process/kamae-6-keisaku-state-memory.md`; the Results of every closed ho document.
- `README.md`, `APPROACH.md`, and everything under `docs/`.

## Deliver

1. **Fact-check of `README.md` and `APPROACH.md`.** Run the "Try it in two minutes" and "Use it on your own projects" sections exactly as written, in a clean temporary folder and a fresh clone of this repository made with `git clone` from the local path, substituting only the clone address. Every command must work and every shown output must match what the tool prints. Check each row of "What it reads, and what it writes", each sentence of the feed and agent sections, and each rule in `APPROACH.md` against the code. Check that every relative link resolves and every image exists.
2. **`docs/architecture.md`** — the system for someone about to read the code: the five components and which modules hold them, the record and its two-axis classification, the merge, how a refresh and a live read each flow, the three projections, the privacy boundary and where it is enforced and tested, the identity resolver, the manifest editor's refusals, and the local server's guards. Present tense, plain prose, one diagram in a fenced text block if it helps. No history of how it came to be.
3. **`docs/README.md`** — a short index of the documents in `docs/`, one line each, in reading order.
4. **Continuous integration** — `.github/workflows/ci.yml`: on push and pull request, on the oldest and newest supported Python, `uv sync`, ruff format check, ruff check, mypy, pytest. Pin action versions. No secrets, no publishing step. Record which Python versions the suite actually passes on locally, and widen or narrow `requires-python` and the classifiers to match what was verified.
5. **Package metadata** in `pyproject.toml`: project URLs, keywords, classifiers, the licence expression, the README as long description. Confirm that a built wheel contains the templates, the static files, and the vendored script library, by building it and listing its contents. Confirm that `uv tool install` from the local path gives a working `keisaku` with and without the extras.
6. **The vendored library's licence.** Replace the notice written from memory with the library's actual licence text for that version, fetched once from its official source; record where it came from. If it cannot be fetched, say so and leave the file flagged.
7. **`CONTRIBUTING.md`**, short: how to set up, the verification stack, that fixtures are invented and nothing private enters the repository, how the screenshots are regenerated, and that the project is built under the Ho System with its chain in `ho-process/`.
8. **`CHANGELOG.md`** with one entry for the first release, unreleased, describing what the tool does today.
9. **`.env.example`** rechecked against every environment variable the code reads.

## Acceptance

- The README's two walk-throughs run as written from a fresh clone; evidence in Results.
- No broken relative link in any Markdown file at the repository root or under `docs/`; checked by a test or a script, not by eye.
- A wheel builds and contains every non-Python file the dashboard needs.
- The workflow file is valid and its steps pass when run locally in the same order.
- The full default stack passes, coverage at or above 90 percent.
- `git grep -inE "shoshin|peak|RATIFY|works\.json|~/Vaults|sageframe|atmarcus|glean|jodo|jikid|syncthing|indexer"` over `src tests docs scripts` returns nothing. The repository's root documents and `pyproject.toml` may name the author, his site, and the public repository address, and nothing else from that list.

## Review

Covered by the whole-system review at ho-07.

## Results

*Filled by the builder at close.*
