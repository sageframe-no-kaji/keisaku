---
created: 2026-12-12
status: complete
type: ho-document
project: keisaku
ho: "04"
kamae: 5
title: Command line, agents, watch
---

# Ho 04 — Command line, agents, watch

Port the three faces that need no browser. After this ho a person can install keisaku, name their projects, and read their state in a terminal; an agent can ask for it; and a long-running process can keep the projections current.

## Read first

- `ho-process/kamae-2-keisaku-system-design.md`, whole. §6 is this ho's specification; §8 is binding.
- The Results sections of the three earlier ho documents: what exists and what each deferred to this ho.
- In the source (read only): `src/keisaku/cli.py`, `mcp_server.py`, `watch.py`, their tests (`test_cli.py`, `test_mcp_server.py`, `test_watch.py`, `test_smoke.py`), `docs/watch.md`, `docs/mcp-face.md`, `.env.example`.

## Deliver

In dependency order, each with its tests, each commit green:

1. `cli.py` — `refresh`, `status`, `aggregate`, `set`, plus two new commands:
   - `keisaku init [DIR]` writes a commented starter `keisaku.yaml` in DIR (default: the current folder), refuses to overwrite one, and prints the next step.
   - `keisaku add PATH [--id ID] [--read-only]` appends a project to the manifest through `manifest_edit`, refuses a path that is not a folder or is already registered, and says in one line what keisaku found there (a README, a git history, a state-summary block) and what is missing.
   Every command finds the manifest through the one lookup function in `manifest.py`. When no manifest is found, the message names the four places looked and suggests `keisaku init`. `backfill`, `scan` and `repair` do not port. `serve` is registered here and reports that the dashboard arrives with the `server` extra; ho-05 fills it in.
2. `mcp_server.py` — the six tools of §6. The server's own instructions text, which an agent reads, is rewritten for a general user and names no one's projects.
3. `watch.py` — behind the `watch` extra. It watches each project's state-summary file and the manifest, regenerates through `emit_projections`, then runs the configured command. Anything in the source that exists for one host's container or one consumer is left behind.
4. `docs/watch.md`, `docs/mcp-face.md`, reworded to stand alone. `.env.example` listing every environment variable the tool reads, with one line each.

## Acceptance

- An end-to-end test, in a temporary folder, with no manifest anywhere: `keisaku status` fails with the helpful message; `keisaku init` writes the manifest; `keisaku add` registers two invented Ho projects; `keisaku refresh` writes their state files; `keisaku status` prints one row per project with stage and headline; `keisaku aggregate` writes the three projections; `keisaku set <id> importance 7` lands and survives a refresh.
- The starter manifest written by `init` loads without error and its comments explain each optional block.
- The six MCP tools answer over that same folder, and `set_editorial` refuses a derived field.
- The watch regenerates when a state-summary file changes and when the manifest changes, and runs the configured command with the documented environment; tested without real sleeping where the source's tests managed that.
- `keisaku --help` and each command's help read sensibly to someone who has never seen the tool.
- The full stack passes, coverage at or above 90 percent.
- `git grep -inE "shoshin|peak|RATIFY|works\.json|~/Vaults|sageframe|atmarcus|glean|jodo|jikid|syncthing"` over `src tests docs .env.example` returns nothing.

## Review

Covered by the whole-system review at ho-07.

## Results

Closed 2026-12-12.

### What landed

| Commit | Content |
|---|---|
| `14589a1` | `cli.py`: `init`, `add`, `refresh`, `status`, `aggregate`, `set`, and `serve` registered as a stub. `manifest.no_manifest_message`. The commented starter manifest in `manifest_edit.FRESH_MANIFEST`. `refresh_all` takes an optional `entries`. An autouse fixture in `conftest.py` removes every `KEISAKU_*` variable for each test. `test_cli.py`, `test_first_run.py` (the acceptance run), and new starter tests in `test_manifest_edit.py`. |
| `ca6c0ff` | `mcp_server.py`, the six tools, and the `mcp` command. `aggregate.families_dump`. `status_projection.needs_me_order`. `mcp` capped below 2 in `pyproject.toml`, with `uv.lock` relocked. `test_mcp_server.py`, and the agent half of `test_first_run.py`. |
| `9025af8` | `watch.py`, the `watch` command, and `docs/watch.md`. `test_watch.py`, and the watch step of `test_first_run.py`. |
| `ddf0e78` | `docs/mcp-face.md`, `.env.example`, and `test_face_docs.py`, which fails when an environment variable, a tool, or an overview field is added without the documents naming it. |
| `d4ba15e` | Help text: upper-case argument names, and one-line summaries for `watch` and `mcp`. |

832 tests pass. Line coverage 100 percent (2644 statements); branch coverage 848 of 852, 99.89 percent in total. The four partial branches predate this ho. `ruff format --check`, `ruff check`, and `mypy` (strict) are clean. The acceptance `git grep` over `src tests docs .env.example` returns nothing.

Acceptance, each checked by command:

- `test_first_run.py::test_a_first_run_from_nothing_to_three_projections` uses a temporary folder with an empty home and no manifest anywhere. `status` fails with the four-places message. `init` writes the manifest. `add` registers Lantern and Orchard, two invented Ho projects. `refresh` writes both state files. `status` prints one row per project with stage and headline, with Orchard's `BLOCKED:` holdup under its row. `aggregate` writes the three projections. `set lantern importance 7` lands and is still in the file after the next `refresh`.
- The starter manifest: `test_the_starter_loads_as_an_empty_manifest`; `test_the_starter_explains_each_block_above_it`, which checks `projects` and the five optional levels; and `test_the_starters_examples_are_valid_when_uncommented`, which parses every commented example as a manifest. `test_add_project_to_a_fresh_manifest` checks that the comments survive an edit.
- `test_first_run.py::test_the_six_agent_tools_answer_over_the_same_folder` calls all six tools through the SDK's in-memory session over the folder the first run built, with the manifest found by the lookup. A `set_editorial` on `last_updated` comes back as a tool error naming the field as derived, and the file is unchanged. `test_mcp_server.py::test_set_editorial_refuses_derived_fields_naming_the_class` does the same for every derived field.
- On the watch's virtual clock, `test_one_edit_triggers_exactly_one_regeneration_after_the_window` (a Kamae 6 change) and `test_a_manifest_edit_triggers_a_regeneration` (a manifest change) each regenerate once, with no real sleeping. `test_once_hands_the_command_the_three_variables` checks the command's environment against `docs/watch.md`, and `test_the_watch_keeps_the_same_folder_current` runs `watch --once` over the first-run folder. As in the source, real time is used only by the timeout, signal, and native-event tests.
- Help: `test_every_command_has_help` and `test_the_top_level_help_lists_every_command`. The help output was also read by hand, which led to `d4ba15e`.
- The full stack, run as above.

The command line was also run by hand in a scratch folder, through `.venv/bin/keisaku`, with an empty `HOME` and two git projects. The run covered `status` with no manifest, `init` twice (the second refused), `add` for a full project, a project with `--id`, an empty folder, and a repeat (refused), `refresh`, `status`, `set` on `importance` and `visibility`, `set` on `last_updated` (refused), `refresh` again (importance kept), `aggregate` (`public.json` held only the project judged public), `watch --once --after 'echo …'`, `mcp < /dev/null` (exits 0 when its input closes), and `serve`. Every command behaved as its tests say.

`keisaku --help`, as printed:

```
 Usage: keisaku [OPTIONS] COMMAND [ARGS]...

 警策 keisaku: where each of your Ho System projects stands, derived from the
 documents the projects already keep.

 Start with `keisaku init`, register each project with `keisaku add PATH`,
 then run `keisaku refresh` and `keisaku status`.

╭─ Options ────────────────────────────────────────────────────────────────────╮
│ --install-completion        <bool>  Install completion for the current       │
│                                     shell.                                   │
│ --show-completion           <bool>  Show completion for the current shell,   │
│                                     to copy it or customize the              │
│                                     installation.                            │
│ --help                      <bool>  Show this message and exit.              │
╰──────────────────────────────────────────────────────────────────────────────╯
╭─ Commands ───────────────────────────────────────────────────────────────────╮
│ init       Write a starter keisaku.yaml. Its comments explain each part.     │
│ add        Register a project in the manifest and say what keisaku can read  │
│            in it.                                                            │
│ refresh    Re-derive each project's .keisaku.json from its own files.        │
│ status     Show each project's stage and headline, read fresh. Writes        │
│            nothing.                                                          │
│ aggregate  Write the three projections: full.json, status.json, and          │
│            public.json.                                                      │
│ set        Write one judgment into a project's state file. It survives every │
│            refresh.                                                          │
│ mcp        Serve the agent tools to an MCP client over stdio.                │
│ watch      Keep the projections current as projects change. Needs the        │
│            'watch' extra.                                                    │
│ serve      Serve the local dashboard (not in this version yet).              │
╰──────────────────────────────────────────────────────────────────────────────╯
```

`keisaku status` with no manifest anywhere (exit 1; the scratch paths are shortened here):

```
keisaku: no manifest found. keisaku looked in four places, in this order:
  1. the --manifest option (not given)
  2. the KEISAKU_MANIFEST environment variable (not set)
  3. <scratch>/work/keisaku.yaml
  4. <scratch>/home/.config/keisaku/keisaku.yaml
Run `keisaku init` to write a starter manifest in this folder, or `keisaku init ~/.config/keisaku` to keep one that every folder finds.
```

### Calls made under §8 rule 5

1. **The starter manifest is `manifest_edit.FRESH_MANIFEST`.** `init` writes it through `new_manifest`, which already refused to overwrite. The smaller ho-02 text is replaced, so there is one starter. Every optional level is present and empty (`labels: {}`, `types: {}`, `themes: {}`, `doors: []`, `families: []`). A comment above each level says what it is for and shows a commented example. Writing the levels out empty means the editors fill them in place, under their comments. All of this is tested with `add_project`, `create_family`, `add_member`, and `set_vocabularies`. Its labels comment names `door`, `family`, and `lead` as example keys, because which keys the dashboard reads is ho-05's to fix.
2. **One no-manifest message.** `manifest.no_manifest_message` is shared by the command line and the MCP server. When the manifest named by `--manifest` or `KEISAKU_MANIFEST` does not exist, the message is `manifest not found: <path>` with a hint to run `keisaku init <its folder>`. A manifest that fails to parse is reported in one line, with no traceback.
3. **`set` is new work.** §6 lists it, but the source's command line never had a `set` command. The value is read as JSON when it parses and as plain text otherwise. `null` or an empty list withdraws the judgment. The write goes through `editorial.write_editorial`, the path the agent tool uses.
4. **`status` reads the status projection's feed.** It calls `compose_status` and `status_row`; the source called `compose` and kept only its software records. So `status` has one row per manifest project, a project not yet refreshed included, with the same fields as `status.json` and the agent overview. The columns are project, stage, headline, and as of, because the curatorial status column left with its field. Holdups print under their row, `!!` for blocked as in the source, followed by the drift report and a count line.
5. **`refresh`.** With no PATH it refreshes every manifest project through `refresh_all`. That is the source's `--all` without its write gate, which let the source write only its own state file, a rule of that one instance. With a PATH, a registered project is refreshed as its manifest entry, through `refresh_all`'s new `entries` parameter, so its declared id is seated and the read-only checks still see the whole manifest. An unregistered folder is refreshed on its own, as in the source, and is refused when it lies inside a read-only project. The report lists each file written, each failure, each project skipped for having no git repository, each read-only project, and each missing folder; `refresh_all` skips missing folders without reporting them, so the command line finds those itself. It ends with written and unchanged counts. As in the source, `refresh` exits 0 even when one project failed.
6. **`add` writes a path that means the same from the manifest's folder.** An absolute path, or one starting with `~`, is written as given. A relative path was typed from the current folder, so it is written relative to the manifest's folder when the project sits under it, and as an absolute path otherwise. The one-line survey reports `README.md`, a git repository (a `.git` in the folder or any folder above it), and the state-summary block with its stage. When the block is missing, it says where keisaku looks. `add` takes only `--id` and `--read-only`, as this ho specifies; `add_project` can also write `contract_path`, but `add` does not offer it.
7. **`init`** prints the absolute path it wrote. When the lookup will find the new file from the current folder, it says so; otherwise it names `--manifest` and `KEISAKU_MANIFEST`.
8. **Output folders.** `aggregate --out` and `watch --out` default to `aggregate/` beside the manifest (§4); the source used the current repository's root. A destination inside a read-only project is refused with a message.
9. **`serve`** takes no options yet and exits 1, saying the dashboard arrives with the `server` extra. ho-05 adds its options.
10. **`mcp` finds the manifest once at startup.** With no manifest it fails before serving. A server left unconfigured looks the manifest up again at each call. Both tools that took `source_kind` (`work_state` and `set_editorial`) drop it, because essays and the catalogue are gone. `set_editorial` writes through `write_editorial` alone, since door, featured, visibility, types, and themes all go through it now. The overview drops the writings rollup and the `software` count. An unknown id is reported as `unknown project id`. The server's instructions are rewritten for a general user and name no projects.
11. **`needs_me_order` is in `status_projection.py`.** In the source it lived in `status_page.py`, which belongs to ho-05. Only the ordering function was ported, beside `status_row`, whose rows it orders. ho-05's page should import it from there.
12. **`families_dump`** ports into `aggregate.py`, and `full_envelope` now uses it.
13. **`mcp` is capped below 2.** The target's lock had resolved `mcp` 2.3.0, which no longer provides `FastMCP`, while this repository's pre-commit hook already pins `mcp>=1.28,<2` and says that pin matches the lock. `pyproject.toml` now says `mcp>=1.28.1,<2`, and the relock resolved 1.30.0. The relock also removed `mcp-types` and `truststore` and added `pydantic-settings`.
14. **The watch.** The catalogue source is gone. Project entries replace the source's repository entries, and the incomplete-save guard checks for the `projects` key. Folders are found through `entry.root()`, so `KEISAKU_ROOT_MAP` applies; the source used a vault-root variable that no longer exists. The watch covers both process roots, `ho-process-private/` and `ho-process/`, because the closeout ingest searches both; the source watched only `ho-process/`. A read-only project's state file is not watched, because keisaku ignores any state file in a read-only folder. The ignore rules for conflict copies (`.sync-conflict-`) and dotfiles are kept as general protection for synced folders, which §4 supports, and no sync tool is named. Left behind: the notes about one host's container deployment, and the test that resolved the author's real manifest.
15. **Where the documents landed.** `docs/watch.md` was committed with the watch, because the watch tests check its flag table and wording. `docs/mcp-face.md` and `.env.example` landed together in the next commit, with `test_face_docs.py`.
16. **`.env.example`** lists the four variables keisaku reads: `KEISAKU_MANIFEST`, `KEISAKU_ROOT_MAP`, `KEISAKU_AFTER_REGENERATE`, and `KEISAKU_LOG_LEVEL`. Its comments also name the three variables keisaku sets for the watch's command. The source's `KEISAKU_ENV`, `KEISAKU_HOST` and `KEISAKU_PORT`, and synopsis key are dropped, because nothing reads them.
17. **The registration example in `docs/mcp-face.md`** shows one MCP client's own command (`claude mcp add …`) beside the generic JSON form, as the source's page did. This is a product named in user documentation, not authorship. AGENTS.md's "no AI names in files" is read here as a rule about attribution. Flagged for the owner; the help text no longer names any client.

### Deferred

- `serve`, with its `--host` and `--port`, goes to ho-05.
- The status page's own use of `needs_me_order`, and the status envelope's chain fields that ho-03 deferred, go to ho-05.
- No `add --contract-path`. A project that keeps its block elsewhere is registered and then given `contract_path` by hand.

### Observations for review

- `pyproject.toml`'s `authors` entry carries the author's email address, whose domain is one of the words the acceptance grep looks for. The grep does not cover `pyproject.toml`. Whether it stays in a published package is the owner's call.
- `refresh` and `status` print `!` lines for problems but exit 0, as the source did. A script that needs to detect a failed refresh has to read the output.
