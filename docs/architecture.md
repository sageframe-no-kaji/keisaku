# Architecture

This document describes how keisaku is built, for someone about to read or change the code. Every module named here is under `src/keisaku/`, and every test file under `tests/`. The formats keisaku reads and writes have their own contracts, listed in [README.md](README.md) in this folder.

## The shape of the system

Keisaku reads files that each project already keeps, derives one record per project, and writes one small file back into each project. Everything else it produces is composed from those records on demand.

```text
  a project folder                          beside the manifest
  ----------------                          -------------------
  README.md, LICENSE, package manifests     keisaku.yaml   (kept by hand)
  git history                                    |
  metadata/description.md                        v
  ho-process/kamae-6-*-state-memory.md      manifest.py, manifest_edit.py
           |                                     |
           v                                     |
  ingest/repo.py  ingest/description.py          |
  ingest/closeout.py (hot, never stored)         |
           |                                     |
           v                                     |
  refresh.py --merge.py--> .keisaku.json         |
           |               (cold facts and       |
           |                judgments)           |
           v                                     v
  aggregate.py, live.py, status_projection.py  (compose: records + manifest)
           |
           +--> emit.py --> aggregate/full.json, status.json, public.json
           +--> cli.py, mcp_server.py, web/, watch.py
```

## The five components

| Component | What it does | Modules |
|---|---|---|
| The harvesters | Read a project's own files and return facts. They parse and never guess; a missing or malformed source yields an absent value and a flag. | `ingest/repo.py`, `ingest/description.py`, `ingest/closeout.py`, `ingest/addresses.py` |
| The record | One schema for a project, each field classified by who may write it and who may read it; the merge, the state file, the headline rule and the live overlay. | `models.py`, `merge.py`, `statefile.py`, `headline.py`, `overlay.py`, `editorial.py` |
| The manifest | The one hand-kept file: which folders are projects, and the optional tag levels. Loading, round-trip editing, and removing a registration. | `manifest.py`, `manifest_edit.py`, `tracking.py` |
| The aggregate | Composes the per-project records into one picture and writes the three projections. | `refresh.py`, `live.py`, `aggregate.py`, `levels.py`, `projection.py`, `status_projection.py`, `emit.py` |
| The faces | The command line, the MCP server, the local dashboard, and the watch. | `cli.py`, `mcp_server.py`, `web/`, `status_page.py`, `chain.py`, `chain_documents.py`, `watch.py` |

`clock.py` is shared by all of them: it is the one place the current time is read.

## The record

`models.WorkRecord` is the record of one project. Each of its fields carries a `Classified` value in its `Annotated` metadata, on two axes:

- **Ownership** (`models.Ownership`) says who may write the field. `derived` is recomputed on every refresh, so a hand edit is overwritten. `editorial` is a person's judgment: no harvester touches it, and it is absent until someone makes it. `override` is a derived default that a judgment beats; the default is recorded in `_keisaku.derived_defaults` beside the judgment, so the difference stays visible.
- **Face** (`models.Face`) says who may read it. `public` may cross into the portfolio feed. `private` serves only the dashboard, the command line and agents.

`models.classification()` reads both axes off the declarations and runs when the module is imported, so a field with no classification, or with two, stops the import. `ownership_map()` and `face_map()` are views of it: the merge and the editorial write path read the first, the public projection reads the second. There is no other table of fields. `tests/test_classification.py` pins every field's classes against a written table, in both directions.

`relationships` is public as a field and is split edge by edge: an edge is narrative (fourteen types, public) or operational (three types, private), a discriminated union in `models.py`.

## The state file

`statefile.py` owns `.keisaku.json`, the one file keisaku writes into a project, at the project's root. It is an envelope `{"keisaku": <version>, "works": [<record>, ...]}` holding cold facts and judgments. It never holds the hot layer: `state` is not written, a headline only when a person authored one, and the state-summary contract's flags not at all. `read_works` drops a `state` key found in a file, since only a hand edit can have put it there; a rewrite leaves it out too, once the check below has found nothing in it the model does not read.

Writes go through `write_atomically` (a temporary file in the same folder, then `os.replace`) under `state_edit`, an exclusive lock on the project folder that serialises a refresh and an editor in different processes. Both take the file's real path, links resolved: the lock is on the real folder, identified by device and inode, and the write lands on the real file, so a manifest or state file reached through a link is edited where it is and the link stays a link. A thread that already holds a folder's lock (a judgment holds the manifest's while it writes a state file in the same folder) does not take it again; every other holder waits. `write_state_file_if_changed` skips the write when nothing but `generated_at` would change.

A file that is not exactly an envelope keisaku would write (not JSON, another shape, an unknown key, a record that does not validate) raises `StateFileError`. A reader keeps the valid records and flags the file; a writer (`read_state_for_rewrite`) refuses to replace it. The file is left as it was, and the drift report names it: `unreadable-state-file` for a file or record that cannot be read, `unrefreshable-state-file` for a record that is read but that a rewrite would not reproduce, so that no refresh or judgment will touch it.

The rewrite check is total (`rewrite_problem`, `lost_in_rewrite`): a record is rewritable only when reading it into the model and dumping it again carries every value in it, at every depth. A key the model does not declare, inside a link, an image, an edge, the provenance or a hand-written `state` as much as at the top, and a value the model would write in another form (`"4"` for 4, `"yes"` for true), both stop it. The open mappings (`extra`, and the provenance's `sources` and `derived_defaults`) are carried as written, so whatever they hold passes. What a rewrite does by design is not counted as a loss: a null or empty top-level value is a judgment not made, the never-persisted fields (`state`, the family and companion stamps, `blocked`, `status_bucket`) and the state-summary contract's flags are left out, and a default the model fills in (an edge's `edge_class`, a `documents` edge's strength) is added. A judgment whose own value carries a key the model does not declare is refused rather than written without it.

The text is judged as written, before any model sees it. `statefile.decode_json` decodes with an `object_pairs_hook` that refuses an object naming a key twice (a plain decoder keeps the last one silently), and turns a number past the interpreter's digit limit or a nesting deeper than the decoder goes into a refusal; the interpreter's limits are not raised. Any of these makes the file unreadable: it is left as it was, reported, and the other projects carry on. A record that validates but that the model cannot write out (a value nested past the serialiser's depth) is left out of every read and reported the same way, so it cannot stop a projection. The same isolation holds for the project files a derivation decodes (`package.json`, `pyproject.toml`, `Cargo.toml`: one that cannot be read declares nothing), for a value typed on the command line, which is refused when it cannot be read whole, and for the manifest, which is refused at load when a mapping names a key twice.

## The merge

`merge.merge` combines the records on disk with freshly derived ones, driven by the ownership map:

- a derived field takes the fresh value;
- an editorial field keeps the value on disk;
- an override field keeps the value on disk when it differs from the default recorded at the last refresh (a judgment), and otherwise takes the fresh value. The fresh default is always recorded.

Records are matched by their recorded default id, so a judged `id` does not orphan its record. A manifest entry's declared `id` is a source, like the folder it stands in for: the derivation gives the record that id and records it as the id's default (`refresh.derive_entry_record`), so a changed declaration reaches the record at the next refresh, while an id a person judged in the state file still beats it. A state file written before declarations were recorded this way holds the declared id with the folder's id as its default, which reads as a judgment: while the declaration is unchanged, the next refresh records it as the default and the record heals; once it has changed, the record keeps the earlier id, every read flags it (`declared-id-not-carried`, naming the command), and `keisaku set ID id null --path FOLDER` gives it its declared id, every other judgment kept. A record on disk with no derived counterpart is carried forward unchanged. `tests/test_merge.py` covers each class.

## How a refresh flows

`refresh.refresh_all(manifest)` is what `keisaku refresh` and `keisaku watch --refresh` call. For each manifest entry it:

1. skips a read-only entry, or one whose state file would land inside a read-only project's folder, and reports it;
2. skips a missing folder, and reports a folder that is not a usable folder, or that has no git repository above it;
3. derives the record with `derive_entry_record`, which calls `derive_record`: `ingest/repo.py` for identity, name, dates, licence, stack, tags and links (a name that falls back to the folder's, for want of a README heading, is flagged `readme-missing`, `readme-unreadable` or `readme-no-heading`, and a shallow clone's `created` is left absent and flagged `history-shallow`); `ingest/description.py` for the descriptions; `ingest/closeout.py` for the hot layer, which stays in memory;
4. under `state_edit`, reads the file with `read_state_for_rewrite`, merges, keeps any git date the file knows when the walk found no history, and writes only on a change.

An entry that raises is reported and left untouched while the rest refresh.

## How a read flows

Every read composes records through one pipeline, `aggregate.assemble`. Three feeds supply it, and they differ in where the cold facts come from:

| Feed | Cold facts | Hot layer | Function | Used by |
|---|---|---|---|---|
| Persisted | the state file as it is on disk | parsed live | `aggregate.compose` (`load_overlaid_records`) | `full.json`, `public.json`, the dashboard's detail page, the `graph` tool |
| Overlay | the state file, or a pending row for a project not yet refreshed | parsed live | `status_projection.compose_status` (`entry_members`) | `status.json`, `keisaku status`, the Projects page, the desk |
| Live | a fresh derivation merged in memory with the file's judgments | parsed live | `live.compose_live`, `live.compose_focused` (`live_entry_records`) | the `overview`, `needs_me`, `drift` and `work_state` tools |

No read writes anything. The hot layer is always parsed at read time by `ingest/closeout.load_state_block` and laid onto the record by `overlay.overlay_live`, which also derives the headline (`headline.py`) unless one was authored. A read-only project is derived fresh in every feed and carries no judgments.

`assemble` then adds the compose-time views, none of which is persisted:

- the family stamps (`family`, `family_role`) from the manifest's families;
- the tag-level checks in `levels.py`: an id outside a declared vocabulary is flagged and dropped, and a companion of a project takes its parent's types, themes and door;
- the companion links: a companion's primary link is placed on its parent's (or its family's) `links`, carrying the companion's role, and the companion edges are added;
- `blocked`, `status_bucket` and the `in_production` default, read from `state` and `usage`;
- the edge list (`infer_edges`), with symmetric edges mirrored and `succeeds` stored as `succeeded_by`;
- the drift report (`DriftReport`): missing and unreadable sources, stale hot state, contract flags, unknown tag ids, graph problems, duplicate ids, and what the feed had to withhold.

## The three projections

`emit.emit_projections` writes three files into the projections folder, `aggregate/` beside the manifest by default, each through `write_atomically`. It refuses a folder inside a read-only project, before it creates the folder or composes anything (`projection_paths`); the watch makes the same check at startup, before it creates the folder, and stops with a configuration error. Every command that writes resolves its destination first, checks the resolved path, and creates folders only by that path, so a path written with `..` after a folder that does not exist yet creates nothing on the way: the state-file writers, the manifest editor, the projections, and `keisaku init`, which refuses to write a manifest inside a project that the manifest it finds registers as read-only.

- `full.json` (`aggregate.full_envelope`): every record with every field, the edge list, the manifest's labels and tag levels, and the drift report. Private.
- `status.json` (`status_projection.status_envelope`): one row per manifest project, twenty-four keys built by `status_row`, and each project's Kamae chain from `chain.read_chain`. Private. The command line, the dashboard and the agent overview use the same row builder. Its contract is [status-projection.md](status-projection.md).
- `public.json` (`projection.public_envelope`): the portfolio feed. Its contract is [portfolio-feed.md](portfolio-feed.md).

## The privacy boundary

`public.json` is the one file meant to leave the machine. What reaches it is decided by keeping, in `projection.py`:

- **Membership.** `aggregate.feed_ids` admits a record only when its `visibility` is `public` (absent means private), it is not a companion, and no other record carries its id.
- **Fields.** `public_projection` serialises with `include=` the public field set, which `public_fields()` reads from the face map at call time. A private field's value is never serialised.
- **Edges.** Only narrative edges whose target is in the feed cross; `articulated_in` crosses only when it names a project in the feed.
- **The remote.** `repo` crosses only when `is_public_address` accepts it: http or https, a host, no credentials, no query.
- **The envelope.** The labels and the type and theme vocabularies cross whole; a door or family crosses only when a work in the feed uses it.

Two rules hold earlier, in the harvesters, so that nothing private reaches a public field in the first place. Every reader of a project's own files removes state-summary blocks first (`ingest/closeout.without_state_summary`), and takes every address with credentials, a query, or a parameter-shaped fragment out of the text (`ingest/addresses.without_secret_addresses`).

Three values cross on purpose, each coarse: `status_bucket` is read from the stage, `in_production` defaults from `usage`, and a companion's link on its parent carries the companion's role.

The tests that hold the boundary:

- `test_feed_boundary.py` composes seven invented projects with planted private text in every private source, serialises the feed, and searches it for every planted string and private key; a control finds the same strings in `full.json` and `status.json`. It also builds a sentinel for every private field that can hold text and runs it through `assemble` and the projection.
- `test_projection.py` plants a sentinel in every private field, read from `face_map()`, and checks none survives.
- `test_block_in_cold_sources.py`, `test_harvested_addresses.py` and `test_harvested_text.py` cover the harvesters' removals.
- `test_feed_docs.py` fails when a public field or a status row key is added without its contract naming it.

## The identity resolver

Several faces address a project by id, and two folders can derive or declare the same id. `live.py` holds the one rule. `identity(entry)` gives the ids an entry answers to: the ids of the valid records in its state file, the ids a live read would give it, and, while it has no readable record or its folder cannot be read, its registered id. `answering_entries(manifest, id)` lists every entry that answers to an id, and `shared_ids` lists the ids more than one entry answers to.

Every id-addressed read and write goes through it. `home_entry` returns the one entry a write lands on and raises when more than one answers, and `one_project` does the same for a manifest edit that names a project. The reads show every project that answers, the dashboard marks a shared id in place of its controls, and the feed withholds both records (`duplicate-id-withheld`).

The check sits inside the two writers, under their locks, so no caller can skip it or judge it against an older manifest:

- **The manifest editor.** Every editor that names a project (adding a family member, naming a lead, a companion's target, the project a companion edit or stop-tracking acts on) resolves the id against the manifest parsed from the document it is about to replace, inside `apply_edit`'s lock. Exactly one registered project must answer. A new registration (`add_project`) is judged exactly as it will be saved, its `read_only` flag included (a read-only registration answers to its registered id alone and ignores any state file in its folder), and is refused when any id it would answer to is already answered by another project, so registering cannot create a collision. Taking an id out of a family's roster is the one edit that does not ask: it removes the roster entry as written, so an id that has come to name two projects, or none, can be cleaned out, and nothing is attributed to either project.
- **The state-file writer.** `editorial.write_editorial` and `write_tags` take the manifest's lock, read the manifest again from its file, resolve the id against it, and only then take the state file's lock and write, so the id is judged against the same revision every manifest edit is. A write by an id the state file carries but the live read no longer gives (the declaration changed or was removed, and no refresh has run) is refused before anything is written, with the instruction to refresh; so a write lands only where the file and the live read agree, and its reply can be read back by the id it wrote. A change of id is judged by every id the project will answer to once saved, the live read's included (an id equal to the recorded default reads as derived and gives way to the declared or folder id), and is refused when any of them is another project's. A write that would give a record an id another project already answers to is refused, and so is an edge in `relationships` whose target or `articulated_in` names an id more than one project answers to. `--path FOLDER` on `keisaku set` names the registration as well as the id, which is how one of two projects sharing an id is given another (`keisaku set ID id null --path FOLDER` withdraws its id judgment).

`tests/test_one_identity.py`, `tests/test_duplicate_id_writes.py` and `tests/test_identity_writes.py` cover it.

## The editorial write path

`editorial.write_editorial` (and `write_tags` for types and themes) is the one way a judgment reaches a state file; the command line's `set`, the `set_editorial` tool and every dashboard control call it. It refuses a derived field, a read-only project, an ambiguous id, a type, theme or door id the manifest does not declare when it declares any, more than three types or themes, a `visibility` on a companion, and a door, type or theme on a companion of a project. It validates the result through `WorkRecord` and writes under `state_edit`. It reads the records it writes from the state file, never from a composed feed, so a derived headline is never saved as if it were authored. A null or empty value withdraws the judgment.

## The manifest and its editor

`manifest.py` loads `keisaku.yaml` into `KeisakuManifest`. `locate_manifest` finds it: `--manifest`, then `KEISAKU_MANIFEST`, then `./keisaku.yaml`, then `~/.config/keisaku/keisaku.yaml`. `ProjectEntry.root()` resolves a project path: `~` expands, a relative path resolves against the manifest's folder, and `KEISAKU_ROOT_MAP` rewrites a leading prefix. The `labels` keys are a fixed set (`LABEL_KEYS`); any other key fails the load.

`manifest_edit.py` writes the manifest without losing what a person wrote in it. Every editor goes through `apply_edit`, which loads the file in ruamel's round-trip mode, changes one section, validates the result as a manifest, and replaces the file atomically under a lock. It refuses, and leaves the file as it was, when:

- the file is not valid YAML or not a mapping;
- it holds a comment the YAML library cannot write back (inside a flow-style collection written over several lines), naming its line (`_require_faithful`);
- the section being changed shares a node with another place through an anchor and alias, or takes values through a merge key (`_require_unshared`);
- the result would change any section the edit does not name (`_require_untouched`);
- the result is not a valid manifest;
- the manifest lies inside a folder it registers as read-only;
- the file changed on disk during the edit, or since the revision a confirmation was shown for.

The editors themselves refuse what would be wrong in meaning: a second manifest where one exists (`new_manifest`), a folder already registered or an id another project already answers to (`add_project`), and family, member, lead and companion changes that name something that does not exist, or a project id that more than one registered project answers to. `tests/test_manifest_edit.py`, `tests/test_manifest_fidelity.py` and `tests/test_manifest_in_read_only.py` cover them.

`tracking.py` removes a registration. It refuses while a family, a companion or a relationship still names the project by any id the registration answers to (the one asked for, the one in its state file, and the one its manifest entry gives it), or while the id is ambiguous, and never touches the project's folder.

## The faces

- **Command line** (`cli.py`): a typer app. `init` and `add` write the manifest through `manifest_edit`; `refresh` calls `refresh_all`; `status` prints `compose_status` rows; `aggregate` calls `emit_projections`; `set` calls `write_editorial`; `mcp`, `watch` and `serve` start the other faces.
- **MCP server** (`mcp_server.py`): six tools over stdio, five that read and `set_editorial` that writes. The manifest is read again at every call. Its description is [mcp-face.md](mcp-face.md).
- **Watch** (`watch.py`, the `watch` extra): watches each project's state-summary file and state file and the manifest, debounces, calls `emit_projections`, and runs one configured command through `/bin/sh -c`. It holds no address and no credential. SIGTERM and SIGINT reach it through `StopRequest`, whose handler only sets a flag and writes a byte to a pipe the loop sleeps on, so a signal never waits on a lock. Its description is [watch.md](watch.md).
- **Dashboard** (`web/`, the `server` extra): a FastAPI app built by `web.create_app`. The Projects page (`web/judge.py`, rendered by `status_page.py` from the status envelope), a project's detail page (`web/__init__.py`), the desk (`web/desk.py`), the families editor (`web/families.py`) and stop-tracking (`web/tracking.py`). Templates are in `templates/` and `web/templates/`. Every screen reads the manifest through one `ManifestHolder` (`web/common.py`), which reads the file's bytes at every request and returns the manifest parsed from exactly those bytes, keyed by content rather than by modification time or by which edit finished last, so the dashboard never acts on a manifest older than the file. The chain pane's inventory comes from `chain.py`, and its document links from `chain_documents.py`.

## The local server's guards

The dashboard shows every project's private text and writes judgments, so it accepts only requests it can attribute to its own pages on this computer. The guards are in `web/common.py` and run on every request through a FastAPI dependency, `require_trusted_request`.

- **Binding.** `keisaku serve` listens on `127.0.0.1` unless `--host` names another address.
- **Host.** Every request, reads included, must name a trusted host exactly, with an optional port: the loopback names, and the `--host` the server was started with unless it is a wildcard (`editor_hosts`, `trusted_authority`). A page elsewhere that resolves its own name to this computer (DNS rebinding) is refused with 403.
- **Writes.** A request other than GET, HEAD or OPTIONS must carry no `Origin` other than the dashboard's own, and a `Sec-Fetch-Site` of `cross-site` or `same-site` is refused.
- **Surface.** FastAPI's documentation pages and schema are off, and the only static route serves the vendored htmx file from the package (`web/static/`), so no page loads anything from another host.
- **Opening documents.** `POST /chain-doc/{key}` (`web/judge.py`) opens a file in the computer's default application only when the client and the address are loopback, no proxy header is present, an `Origin` is sent, and the key is one the last render handed out. `chain_documents.py` decides which files may have a key at all (Markdown, regular, not executable, inside the process folder or named by the chain, no hidden part, no symlink along the path), and the file is checked again when it is opened.
- **Stop tracking.** The confirmation page carries a signature made with a key that lives only in the server's memory, over the project, its registration, and the manifest's SHA-256. The removal checks the signature and that the manifest is still that revision.

`tests/test_web.py`, `tests/test_web_documents.py` and `tests/test_web_tracking.py` cover the guards.

## The clock

`clock.py` is the only place the current time is read: every `generated_at`, every `age_days`, the repository ages on the Projects page, and the future-date check on a state memory. `KEISAKU_NOW`, an ISO 8601 date-time, fixes it, so the demo workspace and its screenshots come out the same on every run.

## The scripts

`scripts/make_demo.py` builds a workspace of six invented Ho projects (their documents are in `scripts/demo_projects.py`) through keisaku's own functions, with fixed commit dates and a fixed clock, so two builds are byte-identical. `scripts/capture_screenshots.py` serves that workspace, photographs the dashboard with Playwright and the installed Chrome, checks the layout at several widths, and writes `docs/images/`. `tests/test_browser.py` runs the same checks as slow tests.
