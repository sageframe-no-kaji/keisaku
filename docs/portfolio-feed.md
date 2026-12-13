---
type: spec
project: keisaku
spec: 1
status: living
---

# The portfolio feed — `aggregate/public.json`

**Spec 1.** The one projection keisaku writes for the world: a JSON file a site author can read to render a portfolio of the projects a person has chosen to show. This document is the contract a reader codes against. A change to the feed's shape changes this document first, and a breaking change raises the envelope's `keisaku` number.

Keisaku writes three projections beside the manifest, in `aggregate/`: `full.json` and `status.json` (`docs/status-projection.md`) stay on the operator's machines, and `public.json`, this one, is meant to leave. Each is replaced atomically, so a reader never sees a half-written file.

## What never appears

The feed is built by keeping, not by removing. Three rules carry the guarantee: **membership** (a work is in the feed only when the rules below admit it), **field ownership** (only fields the record schema classifies as public-face are serialised at all, so a private field's value is never written), and **source flow** (no public field takes its value from a private source: the state-summary block's text, a private judgment, keisaku's provenance). So nothing from the projects, fields and sources below is carried into `public.json`, apart from three deliberate, coarse crossings: `status_bucket` reads the stage, `in_production` defaults from `usage`, and a companion's link on its parent carries the companion's role.

The guarantee is about where a value comes from, not about which words appear. Public fields carry text the operator writes (a hero line, the descriptions, `relationships` notes, `extra`, which keisaku carries as written). Such a string can share words with private text without having been derived from it, and keisaku does not search the feed for them: what the operator writes into a public field is published.

What is never carried:

- **A project that is not public.** A project enters the feed only when its `visibility` judgment says `public`. A project nobody has judged is private. A read-only project carries no judgments, so it is always private.
- **A companion as a work.** A companion (a site that sells, demos, or explains another project or a family) never appears as a work of its own. Its link appears, on its parent or on its family.
- **Two works with one id.** When two records carry the same id, neither is published until one is renamed. The operator's drift report says so.
- **The hot layer.** Nothing from any project's state-summary block: not the stage (which crosses only as the coarse `status_bucket`), not what was completed, not what is next, not a holdup or a `BLOCKED:` line, not the headline derived from them, not the `as_of` date. That holds when the block is kept in the README or the description file: the readers of those files take the block out before they derive a name, a link, or a description.
- **Private judgments.** Not `visibility` itself, not `usage` (who uses a project; it crosses only as the coarse `in_production`), not the companion relation.
- **Provenance.** Not keisaku's `_keisaku` block: generator, sources, recorded defaults, contract issues.
- **Operational edges.** Not `consumes_spec_of`, `part_of`, `feeds`, or the companion edges. Every relationship in the feed is narrative.
- **Anything outside the feed.** No relationship whose target is not a work in the feed. No `articulated_in` naming a project not in the feed. No family lead not in the feed. No door or family no work in the feed uses.
- **A private address.** A project's `repo` appears only as an `http`/`https` address with a host, no credentials, and no query. A remote kept as written (an SSH or scp-style address, a local path) stays private.
- **Credentials in a derived address.** An address can stand in any text keisaku takes from a project on its own: the repository's remote, a README link's destination and its label, the README's first heading (the name, and so the label a companion's link carries), the description's paragraphs, and the names in a package manifest's dependencies. None of it carries credentials. The remote loses its query, its fragment, and any user information or password. In the text of a README, a description, or a package manifest, every address written with a scheme (`https://`, `ssh://`, ...) loses its user information, and an address that carries a query (or a bare `?`) or a parameter-shaped fragment (`#token=...`), or that cannot be read as an address, is dropped from the text, because a query cannot be told apart from a key and a shortened address would be a different one. So a README link is not derived when its destination carries a query, or when its label was nothing but such an address. An address ends at a space, a quote, or a closing parenthesis or bracket. What the operator writes as a judgment is carried as written.
- **The operator's ledger.** No edge list, no drift report, no file paths.

## The envelope

| Key | Type | Always present | Meaning |
|---|---|---|---|
| `keisaku` | integer | yes | The spec number of this contract. `1`. |
| `generated_at` | string | yes | When the feed was composed: local time, ISO 8601 to the second, no offset. |
| `labels` | object | yes | The words the operator uses for the tag levels, keyed by level: `{"door": "Section", "family": "Range", "lead": "Keeper"}`. Empty when none are declared. A reader may use them as headings. The keys are a fixed set: `type`, `theme`, `door`, `family`, `lead`, `attached`, `companion`; only those the operator renamed are present, and a reader supplies its own word for the rest. |
| `types` | object | yes | The type vocabulary: id to label. Every declared type, used or not. Empty when none are declared. |
| `themes` | object | yes | The theme vocabulary: id to `{label, description}`. `description` is absent when not written. Every declared theme. |
| `doors` | array | yes | The doors at least one work in the feed sits behind, in the manifest's order: `{id, number, name, intro}`. `intro` is absent when not written. `number` orders them. |
| `families` | array | yes | The families at least one work in the feed belongs to, in the manifest's order. See below. |
| `works` | array | yes | The public projects, in the manifest's order. See below. |

### A family

| Key | Type | When present | Meaning |
|---|---|---|---|
| `id` | string | always | The family's id, unique: a manifest that declares one family id twice does not load. A work's `family` names it. |
| `name` | string | always | Its display name. |
| `closeness` | string | when written | A free label for how tightly the family is bound. |
| `lead` | string | when the lead is a work in the feed | The id of the family's lead. |
| `links` | array of links | when a companion of the family has one | The links that belong to the family as a whole: a site that explains the family puts its link here, with its role. |

Membership is not listed on the family. Each work says which family it is in and its role there.

## A work

Every key is **absent when unset**: a work never carries `null`, an empty list, or an empty object. A reader treats a missing key as "not said".

| Key | Type | Meaning |
|---|---|---|
| `id` | string | The project's id, unique in the feed. Kebab-case unless the operator declared another. Every reference in the feed (`target`, `articulated_in`, `lead`) uses it. Always present. |
| `name` | string | Its display name, from the README's first heading unless judged; the folder's name when the README gives none, which the operator's drift report flags. Always present. |
| `hero` | string | One line to lead with. |
| `short_description` | string | One sentence saying what it is. |
| `substantive_description` | array of strings | The full description, one string per paragraph. |
| `images` | object | `{preview, gallery}`. `preview` is one image; `gallery` a list. An image is `{url, alt, caption}`; `caption` only in the gallery, absent when not written. |
| `links` | array of links | Where the work can be reached, the first entry canonical. A link is `{label, url, role}`; `url` and `role` may be absent. `role` is `live` (the thing itself), `demo`, `sales` (a page that sells it), or `informational` (a page that explains it). A companion's link appears here, carrying the companion's role. |
| `repo` | string | The source repository's public address. |
| `license` | string | An SPDX identifier, when the licence file is one keisaku recognises, and, for a versioned licence, states its version. A version is read whole: `Version 3` and `Version 3.0` are version 3; `Version 3.1`, `Version 3.0.1` and `Version 3rc1` are not, and give no identifier. |
| `tech_stack` | string | The languages and frameworks, as one line. |
| `tags` | array of strings | Free tags, seeded from declared dependencies unless judged. |
| `created` | string | An ISO date: the first commit, unless judged. |
| `last_updated` | string | An ISO date: the last commit that moved the work itself (keisaku's bookkeeping excluded). |
| `status_bucket` | string | Where the work stands: `production`, `in-development`, or `seed`. Read from the project's lifecycle stage. |
| `availability` | string | Whether others can get it: `internal`, `shipped` (released software others install), `published` (live on the open web), or `demo` (a hosted, usable instance). |
| `in_production` | boolean | Whether it is in real use. Judged, or computed from who uses it and its stage: a seed never counts. |
| `importance` | integer | 1 to 10, the operator's weighting. |
| `prominent` | boolean | `false` means "in the feed, not prominent". Absent leaves prominence to the reader. |
| `types` | array of strings | Up to three type ids, each a key of the envelope's `types`. |
| `themes` | array of strings | Up to three theme ids, each a key of the envelope's `themes`. |
| `door` | string | The id of the one door the work sits behind, a door in the envelope's `doors`. |
| `featured` | boolean | Eligible to introduce its door. The reader chooses which featured work does. |
| `sort_order_within_door` | integer | The operator's order within the door, ascending. |
| `family` | string | The id of the family the work belongs to, a family in the envelope's `families`. |
| `family_role` | string | Its role in that family: `lead`, `member`, or `attached` (hangs on the lead rather than standing beside it). Present exactly when `family` is. |
| `relationships` | array of edges | How this work stands to other works in the feed. See below. |
| `extra` | object | Whatever the operator put there, carried exactly as written. Keisaku does not read it. |

Ids in `types`, `themes`, and `door` always name an entry of the envelope's vocabularies when the operator has declared that vocabulary; an id outside it is dropped before the feed is written. When a vocabulary is not declared, the ids are free and the envelope's entry for that level is empty.

## Relationships

Each edge is `{target, type, strength, articulated_in, note}`:

| Key | Type | When present | Meaning |
|---|---|---|---|
| `target` | string | always | The id of another work in the feed. |
| `type` | string | always | One of the fourteen narrative types below. |
| `strength` | integer | `documents` edges only | 1 (topical), 2, or 3. Defaults to 1. |
| `articulated_in` | string | when written and in the feed | The id of the work in which this relationship is argued or shown. |
| `note` | string | when written | A free note. |

The types: `descends_from`, `paired_with`, `companion_to`, `operationalizes`, `personalizes`, `integrates`, `succeeded_by`, `succeeds`, `validates`, `uses_pedagogy_of`, `documents`, `argues_for`, `responds_to`, `illustrates`.

### The inverse rule

A relationship is declared once, on one work, and the feed carries it exactly as declared, on that work. Keisaku never writes the reverse edge onto the other work, so a reader that wants both directions derives them:

- `paired_with` and `companion_to` are **symmetric**. "A paired_with B" also means "B paired_with A". Draw it once, or mirror it, but do not expect to find it declared on both.
- `succeeds` and `succeeded_by` are **one fact read two ways**. "A succeeds B" is the same fact as "B succeeded_by A". Either form may appear; treat them as one.
- Every other type is **directed** as declared. "A documents B" says nothing about B documenting A.

The same rule builds the operator's own edge view in `full.json`, where a symmetric edge's mirror is listed and marked inferred, and `succeeds` is stored as `succeeded_by` with its direction flipped.

## Example

```json
{
  "keisaku": 1,
  "generated_at": "2026-12-01T09:30:00",
  "labels": {"door": "Section"},
  "types": {"instrument": "Instrument", "tool": "Tool"},
  "themes": {"light": {"label": "Light", "description": "Making things visible."}},
  "doors": [{"id": "making", "number": 1, "name": "Making", "intro": "Things made by hand."}],
  "families": [{"id": "lamps", "name": "The Lamps", "lead": "lantern"}],
  "works": [
    {
      "id": "lantern",
      "name": "Lantern",
      "short_description": "A desk lamp controller that dims when the reader stops reading.",
      "links": [{"label": "Shop", "url": "https://lantern.example/shop", "role": "sales"}],
      "repo": "https://github.com/example/lantern",
      "license": "MIT",
      "created": "2026-01-04",
      "last_updated": "2026-11-28",
      "status_bucket": "production",
      "types": ["instrument"],
      "themes": ["light"],
      "door": "making",
      "featured": true,
      "family": "lamps",
      "family_role": "lead",
      "relationships": [{"target": "wick", "type": "paired_with"}],
      "extra": {"palette": "amber"}
    },
    {
      "id": "wick",
      "name": "Wick",
      "status_bucket": "in-development",
      "door": "making",
      "family": "lamps",
      "family_role": "member"
    }
  ]
}
```
