# 警策 Keisaku — Project Seed (public tool)

## The Ho System's dashboard, and the approach behind it

**Author:** Andrew Todd Marcus
**Date:** 2026-12-12
**Status:** Seed — Kamae 1. Sealed 2026-12-12. Drafted by the agent from my rulings of that day and ratified by me, with the recommendation on each open question in §13 adopted as the ruling.
**Slug:** `keisaku`
**Descends from:** the sealed seed of the private build (2026-07-09), kept in my private instance repository. That seed stands as written. This one opens a new project.

> The keisaku is the stick, not the work. It makes no truth. It tells you where you are and prods where attention has drifted.

---

## 1. What's Broken

Keisaku works. It has run my body of work since July: about thirty projects, one picture, nothing fed by hand. Nobody else can use it.

The reasons are specific. The repository's history carries my private state: every project I have, including the dead ones, and what is holding each one up. The record schema was adopted from Shoshin no Sono, my public map, so the tool's vocabulary is one website's vocabulary. The manifest assumes my folder layout. There is no way to install it and no first run.

The larger loss is on the Ho System's side. Ho tells a practitioner to close every session with a state-summary block at a fixed path, and says the block is a surface automation can read. Nothing public reads it. A practitioner with five Ho projects carries the aggregate in their head, which is the problem keisaku was built to end.

## 2. The Landscape

The first seed surveyed this and the survey holds. Backstage is the nearest mechanism: a descriptor file per repo, gathered into a catalog with a typed graph. Backstage has you write the descriptor by hand. Keisaku derives it.

What has changed since July is that keisaku exists and has a public face. `keisaku-web` explains it through six public project records, the chain reader, and two views of the dashboard. The site describes a tool a reader cannot get.

## 3. The Vision

A Ho practitioner installs keisaku, names their Ho projects in one file, and opens a dashboard that shows where every project stands: its stage, its last step, its next step, what is holding it up, and its Kamae chain, open to read. They did not type any of it. It came from the documents Ho already had them write.

An agent starting cold in any of those projects asks keisaku one question and gets the state, without rebuilding it from the repo.

If the practitioner wants a public portfolio, keisaku hands any site a feed of the public half of the record, with private state structurally unable to cross.

The repository is also where the approach is written down. Derive the truth; never maintain it. One home per fact. A hand edit to a derived field is overwritten by design. The software is the proof that the approach holds for a real body of work over months.

## 4. Audience

Ho System practitioners. Keisaku is a companion to the Ho System and says so: it reads the Kamae chain and the state-summary block, and without them it has little to show. I am not making it work for arbitrary repositories.

Second, people reading for the idea: anyone who has watched a tracker go stale and wants to see the alternative built.

## 5. Identity

Keisaku. The name, the mark, and the site carry over. The private build is renamed `keisaku-sageframe` and becomes my instance of the tool.

## 6. Nature & Intent

Public, MIT, free. A tool I use daily and a statement of method. Both halves matter: without the approach it is a dashboard, and without the software the approach is an essay.

## 7. Architecture Direction

Port the engine; do not rewrite it. The harvesters, the merge discipline, the chain reader, the dashboard, the CLI, and the MCP face are tested and reviewed. A module-by-module sort of the private build finds half the source moves untouched and the change concentrated in the record schema.

- **New repository, clean history.** Modules move one at a time with their tests, each stripped as it lands.
- **Keisaku's own schema.** The record stops being a superset of Shoshin's. The two-axis classification of every field (who may write it, who may read it) is kept whole.
- **Tag levels with fixed jobs and free names.** Types, themes, doors, families, companions are optional levels of tagging. Each has a job the tool depends on or passes along. What they are called is the user's choice, set in the manifest. A user who wants none of them gets a working dashboard.
- **A generic portfolio feed.** The public projection is a documented contract any site can read. Shoshin becomes one reader of it. Nothing in keisaku names Shoshin.
- **One codebase.** My instance installs the public tool. What is mine alone (my manifest, my host's deployment, the mapping Shoshin needs) lives in `keisaku-sageframe`.
- **A first run.** Install, `keisaku init`, name some projects, see the dashboard.

## 8. Constraints

- No private state in the public repository, in any commit.
- Python 3.11+, uv, ruff, mypy strict, pytest at 90 percent. The existing stack.
- Files in, files out. No database, no account, nothing listening beyond localhost.
- The state-summary block contract and the Kamae filename convention are the Ho System's. Keisaku reads them and does not redefine them.

## 9. Scope Boundaries

In: the engine, the dashboard, the CLI, the MCP face, the watch, the portfolio feed, the approach document, an example manifest, installation.

Out: Shoshin and anything shaped to it. My deployment. Support for repositories that are not Ho projects. The homelab-health surface and the Kinhin feed from the first seed. A hosted version.

## 10. Success Criteria

- A Ho practitioner goes from install to a dashboard of their own projects in under five minutes, following the README alone.
- The public tool reproduces the two dashboard views on `keisaku-web` from the same three public repositories.
- My instance runs on the public tool with no private fork, and Shoshin's map is unchanged by the cutover.
- A search of the public repository and its history finds none of my private project names, paths, hosts, or state.
- An independent review by a different model family passes the completed system.

## 11. Where I'm Starting From

A working private build at revision `cc7d7dd`: 9,569 lines of source, forty-four test files, a build record that runs through ho-22. The module sort. The project site. Six months of running it.

## 12. What I Want to Learn

Whether a tool grown around one person's work can be cut loose from that person without losing what made it good. And how to publish software and its philosophy as one thing.

## 13. Open Questions

Ruled 2026-12-12: each recommendation below is adopted.

1. **Status.** Today there are four overlapping axes. Recommendation: `stage` from the Ho block is the tool's status; `availability` stays as an optional judgment; Shoshin's seven-value `status` leaves the schema and is computed in my instance.
2. **Visibility.** `private`, `verso`, `map` are Shoshin's words. Recommendation: two generic values a feed reader needs, private and public, plus one optional flag for "in the feed but not featured".
3. **Writing.** The private build harvests essays from frontmatter. Recommendation: out of the first public release. Ho projects are the audience's need; the essay contract is shaped to my vault.
4. **Presentation fields** (`hero`, `color`, images, native-script name, and the rest). Recommendation: keep the general ones as optional editorial fields; move the map-only ones to my instance.
5. **The relationship vocabulary.** Recommendation: keep the fourteen narrative types as keisaku's own. They are general in meaning and the graph is one of the tool's claims.
6. **The approach document.** Where it lives and how long it is. Recommendation: one document in the repository root beside the README, in my voice, which I pass over before release.
