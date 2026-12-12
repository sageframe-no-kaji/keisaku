---
created: 2026-12-12
status: decided — authored by the build agent under ATM's standing go of 2026-12-12; decisions marked AGENT are the agent's and open to ATM's veto
type: system-design
project: keisaku
stage: kamae-2
kamae-chain: concept → **system-design** → readme → ho-overview
builds-on: kamae-1-keisaku-seed (sealed 2026-12-12)
next: README.md at repo root (Kamae 3), written at ho-06
---

# 警策 Keisaku — System Design (Kamae 2)

Keisaku reads the documents a Ho System project already keeps, derives where each project stands, and serves that one picture to a dashboard, a command line, agents, and an optional portfolio feed. This document turns the seed into decisions a builder can execute.

The system is a port. A private build has run since July 2026; its engine moves here module by module, each stripped of what belonged to one person's setup. Where this document says "the source", it means that private build at revision `cc7d7dd`. Builders read it; nothing in this repository links to it.

## 1. Decisions carried from the seed

Ruled by ATM on 2026-12-12.

| # | Decision |
|---|---|
| S1 | New repository, clean history. Modules port one at a time with their tests. |
| S2 | Keisaku is a companion to the Ho System. It requires Ho projects and says so. |
| S3 | Nothing in keisaku names or is shaped to Shoshin no Sono. The public projection is a generic portfolio feed. |
| S4 | Types, themes, doors, families, companions are optional tag levels. Their jobs are fixed; what they are called is the user's. |
| S5 | `stage` from the state-summary block is the tool's status. `availability` stays as an optional judgment. The seven-value curatorial `status` leaves the schema. |
| S6 | Visibility is private or public, plus one optional flag for "in the feed, not prominent". |
| S7 | Essay harvesting is out of the first release. |
| S8 | General presentation fields stay as optional editorial fields; fields that served one map leave. |
| S9 | The fourteen narrative relationship types stay as keisaku's own vocabulary. |
| S10 | One approach document at the repository root, in ATM's voice. |
| S11 | One codebase. ATM's instance installs this tool and holds only what is his. |

## 2. Components

Five, unchanged in purpose from the source.

| Component | Job | Modules |
|---|---|---|
| Harvesters | Deterministic ingests. Repo (cold facts), closeout (the state-summary block), description. They parse; they never guess. | `ingest/repo.py`, `ingest/closeout.py`, `ingest/description.py` |
| The record | One schema. Every field classified by who may write it and who may read it. The merge engine and the feed are both driven by those declarations. | `models.py`, `merge.py`, `statefile.py`, `headline.py`, `overlay.py`, `editorial.py` |
| The manifest | The one hand-kept file: which projects, and the optional tag levels. | `manifest.py`, `manifest_edit.py`, `tracking.py` |
| The aggregate | Composes the per-project records into three projections: full (private), status (private), public (the feed). | `refresh.py`, `live.py`, `aggregate.py`, `levels.py`, `projection.py`, `status_projection.py`, `emit.py` |
| The faces | Dashboard, CLI, MCP server, watch. | `web/`, `status_page.py`, `chain.py`, `chain_documents.py`, `cli.py`, `mcp_server.py`, `watch.py` |

## 3. The record

### 3.1 What ports whole

The two-axis classification. Every field of `WorkRecord` carries, on its own declaration, an ownership class and a face:

- **Ownership.** `derived`: recomputed every refresh, hand edits overwritten. `editorial`: a person's judgment, never touched by an ingest, absent until judged. `override`: a derived default that a judgment beats, with the default recorded so the difference stays visible.
- **Face.** `public`: may cross into the feed. `private`: dashboard and agents only.

The ownership map and the face map are read off the declarations. There is no second table. A field without exactly one classification fails at import.

### 3.2 The fields

| Field | Ownership | Face | Note |
|---|---|---|---|
| `id`, `name` | override | public | From the folder and the README heading. |
| `repo`, `license`, `tech_stack`, `last_updated` | derived | public | |
| `created` | override | public | |
| `tags` | override | public | Seeded from declared dependencies. |
| `links` | override | public | Was `deployment`. A list of `{label, url, role}`; role is `live`, `demo`, `sales`, or `informational`. |
| `short_description`, `substantive_description` | override | public | Default from `metadata/description.md`. |
| `hero` | editorial | public | One line. |
| `images` | editorial | public | A preview and an optional gallery. |
| `importance` | editorial | public | 1 to 10. |
| `visibility` | editorial | private | `private` or `public`. **Absent means private.** It gates the feed and is not itself feed content. AGENT. |
| `prominent` | editorial | public | Optional. `false` means "in the feed, not prominent". Absent leaves it to the reader. |
| `availability` | editorial | public | `internal`, `shipped`, `published`, `demo`. |
| `usage` | editorial | private | `none`, `me`, `others`. |
| `in_production` | override | public | Default from `usage`. |
| `types`, `themes` | editorial | public | Tag levels. Ids from the manifest's vocabularies. |
| `door`, `featured`, `sort_order_within_door` | editorial | public | Tag level. |
| `family`, `family_role` | derived | public | Stamped at compose from the manifest. Never persisted. `family_role` is `lead`, `member`, or `attached`. |
| `companion_of`, `companion_role` | derived | private | Stamped from the manifest entry. Never persisted. |
| `relationships` | editorial | public | Per-edge face: narrative edges public, operational edges private. |
| `extra` | editorial | public | A free mapping the tool carries to the feed untouched. AGENT. |
| `headline` | override | private | One line derived from the NEXT pointer. Persisted only when authored. |
| `state` | derived | private | The hot layer: `stage`, `last`, `next`, `holdup`, `as_of`. Never persisted. |
| `blocked` | derived | private | Tri-state view of the holdup's `BLOCKED:` prefix. |
| `status_bucket` | derived | public | `production`, `in-development`, `seed`, from `stage`. Never persisted. |
| `_keisaku` | derived | private | Provenance: generator version, sources, recorded defaults, contract issues. |

### 3.3 What leaves, and why

- `status` and `media`, with `status_map.py`: the curatorial vocabulary of one site (S5). A reader that wants its own status computes it from `stage`, `availability`, and `types`.
- `listed` and `plot`: replaced by `visibility` and `prominent` (S6).
- `color`, `ordinal`, `native_script`, `native_translation`, `personal_stake`, `embed_url`, `conceived`, `named`: presentation for one site (S8). An instance that wants them puts them in `extra`.
- `publication_date`, `outlet`, `word_count`, `source_kind`: essay facts (S7).
- `portfolio_themes` beside `themes`: two homes for one fact. One `themes` field remains.
- `peak`: renamed `family_role`. The words "peak" and "sub-peak" are map language.
- The legacy readers `migrate_door_fields`, `ROLE_ALIASES`, and the renamed-theme table: they read one instance's older files.

### 3.4 Two decisions that are the agent's

**Absent visibility means private.** The source treats an unjudged work as listed. A public tool that publishes whatever nobody has thought about is unsafe, so here a work enters the feed only when someone says so. ATM's instance sets the value explicitly on migration.

**`extra`.** The seed says the record should be useful for others to do with as they please. A closed schema cannot be. `extra` is one editorial field holding a free mapping, written through the same path as every other judgment and passed to the feed as written. It is also where an instance keeps the fields §3.3 removes.

### 3.5 Relationships

Ported as built. Two edge classes as a discriminated union: narrative (fourteen types, public) and operational (`consumes_spec_of`, `part_of`, `feeds`; private). The aggregate infers inverse edges; the rule moves here as keisaku's own and is written into the feed contract.

## 4. The manifest

`keisaku.yaml`. It was `glean.yaml`; the new name says what it is to someone who has never seen it.

```yaml
version: 1
projects:
  - path: ~/code/my-project
  - path: ~/code/my-site
    companion_of: my-project
    role: informational
  - path: ~/code/vendored-thing
    read_only: true
labels:
  door: Section
families: []
doors: []
types: {}
themes: {}
```

- **Location.** `--manifest`, then `KEISAKU_MANIFEST`, then `./keisaku.yaml`, then `~/.config/keisaku/keisaku.yaml`. Projections are written to `aggregate/` beside the manifest.
- **Paths.** Plain. `~` expands; a relative path resolves against the manifest's folder. The built-in `~/Vaults` convention goes. For a second machine reading a synced copy, `KEISAKU_ROOT_MAP=<from>=<to>` rewrites a leading prefix at call time.
- **A project entry.** `path`; optional `id` (was `work_id`), `contract_path` (a project that keeps its state-summary block somewhere other than Kamae 6), `companion_of` with `role` and optional `companion_url`, and `read_only`.
- **`read_only`.** Keisaku never writes a state file into that project. Its record is derived fresh at every read and carries no judgments, so it is private. This replaces the source's manifest-held judgments for a protected checkout.
- **Gone.** `writings`, `works_source`, `portfolio_overlay`, `catalog_visibility`, `catalog_doors`, `repo_doors`, `writing_visibility`, `portfolio_assignments`. The last held defaults for judgments that also live in each project's state file; the state file is their one home. AGENT.

### 4.1 Tag levels

All optional. An empty manifest gives a working dashboard.

| Level | Key | Fixed job | Declared in |
|---|---|---|---|
| Type | `types` | What kind of thing a project is. Up to three per project. | `types:` — id to label |
| Theme | `themes` | What it is about. Up to three per project. | `themes:` — id to `{label, description}` |
| Door | `door` | The one top-level section a project sits in. Ordered, named, introduced. A project marked `featured` may introduce its door. | `doors:` — `{id, number, name, intro}` |
| Family | `family` | A named set of projects that belong together, with an optional lead and members attached to the lead. One family per project. | `families:` — `{id, name, closeness, lead, members, attached}` |
| Companion | `companion_of` | A site that sells, demos, or explains another project. It is never a row of its own; its link lands on its parent with a role. | the project entry |

Keys are the job and do not change. `labels:` maps a key to the word the user wants shown: `door: Section`, `family: Range`, `lead: Peak`. The dashboard reads its headings and controls from `labels`, and the feed carries the block so a reader site can use the same words. `closeness` is a free label.

## 5. The projections

Written atomically to `aggregate/`.

- `full.json` — every record, every field, the edge list, the drift report. Private.
- `status.json` — one row per project for an always-on consumer. Private.
- `public.json` — **the portfolio feed.** Only projects whose `visibility` is `public`. Only public-face fields. Only narrative edges. The vocabularies and `labels`. Its contract is `docs/portfolio-feed.md`, versioned by the envelope's spec number.

The privacy boundary is structural: the projection strips by the face map, and `state` and `_keisaku` are private-face, so there is no code path by which hot state reaches the feed. A companion never appears in the feed; its link does, on its parent.

## 6. The faces

- **CLI.** `init`, `add`, `refresh`, `status`, `aggregate`, `serve`, `mcp`, `watch`, `set`. `init` and `add` are new. `backfill`, `scan`, `repair` do not port.
- **Dashboard.** FastAPI, Jinja2, HTMX, localhost only, behind the `server` extra. Projects in View and Edit, project detail, the desk, the families editor, stop-tracking, the Kamae chain pane. The writings screen does not port.
- **MCP.** Six tools: `overview`, `needs_me`, `work_state`, `graph`, `drift`, `set_editorial`. Reads derive fresh and persist nothing. The one writer goes through the ownership map.
- **Watch.** Regenerates the projections when a state-summary file or the manifest changes, then runs one command the operator configures. Behind the `watch` extra. Keisaku holds no address and no credential.

## 7. What keisaku reads in a project

- `README.md` — the name.
- git — remote, first and last commit dates.
- `LICENSE`, package manifests — license, stack, seeded tags.
- `metadata/description.md` — the descriptions, per `docs/description-contract.md`.
- `ho-process/kamae-6-<slug>-state-memory.md` — the state-summary block, per `docs/state-summary-contract.md`. `ho-process-private/` when the project uses the nested-private posture.
- `ho-process/` — the Kamae chain and ho documents, for the chain pane.

It writes one file per project: `.keisaku.json` at the root, a regenerated artifact holding cold facts and judgments and no hot state.

## 8. Rules for the port

Binding on every builder.

1. A module ports with its tests, in dependency order. Every commit is green: ruff format, ruff check, mypy strict, pytest at 90 percent.
2. Nothing private crosses. No project names from ATM's body of work as fixtures, no paths, hosts, or account names. Fixtures use invented projects.
3. Comments and docstrings stand alone. References to the source's hos, rulings, and section numbers are rewritten as plain statements of why, or dropped.
4. No reference to Shoshin, to a map, or to peaks in code, tests, templates, or docs.
5. Behaviour not named in this document ports unchanged. A builder who finds the source doing something this document did not anticipate ports it faithfully when it is general, leaves it out when it is instance-specific, and records the call in the ho document.
6. No legacy readers. This repository has no older files to read.

## 9. Out of scope

Essays and frontmatter repair. Any hosted mode. Projects that are not Ho projects, beyond `contract_path`. A container image. The first seed's homelab surface and Kinhin feed. Migrating ATM's instance, which is a later piece of work in his private repository and waits for his go.

## 10. Open for ATM

None blocking. The three AGENT decisions (§3.4 twice, §4 on manifest-held defaults) and the manifest's new name stand unless he rules otherwise; each is cheap to reverse before the first release.
