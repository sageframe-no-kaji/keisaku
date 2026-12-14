# Changelog

Each release of keisaku is listed here, newest first. Versions follow [Semantic Versioning](https://semver.org/). The format of each file keisaku writes carries its own version number, named below.

## 0.1.0 (unreleased)

The first release.

### Reading projects

- Registers Ho System projects by path in one hand-kept manifest, `keisaku.yaml`, found through `--manifest`, `KEISAKU_MANIFEST`, `./keisaku.yaml`, or `~/.config/keisaku/keisaku.yaml`. A relative path resolves against the manifest's folder, and `KEISAKU_ROOT_MAP` rewrites a path prefix for a synced copy on another machine. A project marked `read_only` is read and never written.
- Reads each project's state-summary block (state-summary contract 1) from `kamae-6-*-state-memory.md` in `ho-process-private/` or `ho-process/`, or from a file the manifest names. The block gives the stage, last step, next step and holdup; it is parsed at every read and never stored in the project's state file. A malformed block yields flags and an absent value, never an error.
- Derives the name from the README, the remote and dates from git, the licence from the licence file, the stack and starting tags from Python, JavaScript, Rust and Swift package manifests, live and demo links from the README, and the descriptions from `metadata/description.md` (description contract 1).
- Removes state-summary blocks, and addresses with credentials or queries, from every project file before deriving a field from it.

### The record

- One record per project, each field classified as derived, editorial or override, and as public or private, on its own declaration.
- Writes one state file per project, `.keisaku.json` (state file version 1), holding derived facts and judgments. A refresh overwrites derived fields, keeps judgments, and records the derived default beside each override. A state file keisaku cannot carry through a rewrite unchanged, at any depth, is left as it is and reported.
- Optional tag levels declared in the manifest: types, themes, doors, families with a lead, members and attached projects, and companions (a site that sells, demos or explains another project). `labels` renames each level for display.
- Fourteen narrative relationship types and three operational ones.

### Projections

- `keisaku aggregate` writes `aggregate/full.json`, `aggregate/status.json` and `aggregate/public.json` (spec 1), each atomically.
- `public.json` is a portfolio feed holding only projects judged public, only public fields, and only narrative edges between projects in the feed.

### Faces

- A command line: `init`, `add`, `refresh`, `status`, `aggregate`, `set`, `mcp`, `watch`, `serve`.
- A write that names a project by id lands only when exactly one registered project answers to the id; `keisaku set ... --path FOLDER` names the registration too, which is how one of two projects sharing an id is given another. A manifest-declared id is recorded as the id's derived default, so changing the declaration takes effect at the next refresh; until then, a write by either id is refused with the instruction to refresh.
- An MCP server over stdio with six tools: `overview`, `needs_me`, `work_state`, `graph`, `drift`, and `set_editorial`, which writes judgments only.
- A local dashboard (the `server` extra) on `127.0.0.1`: the Projects page in View and Edit, a detail page per project, a bulk-edit desk, a families editor, stop-tracking, and a pane showing each project's Kamae chain and hos. Light and dark themes, and a layout that holds at phone width. It loads no script from another host.
- A watch (the `watch` extra) that regenerates the projections when a state-summary file, a state file or the manifest changes, then runs one configured command.

### Tooling

- `KEISAKU_NOW` fixes keisaku's clock for reproducible demonstrations.
- `scripts/make_demo.py` builds a demo workspace of six invented projects; `scripts/capture_screenshots.py` photographs the dashboard from it and checks its layout.

### Known limitations

This release is a beta. It was reviewed four times by an independent reviewer; every finding was repaired, and the last round of repairs was accepted without a further review pass. The limits known at release are filed as issues on the repository. The ones a user is most likely to meet:

- Dependency names of a project marked public appear in the public feed, whether or not its repository is public.
- A link with a query string is not harvested from a README and is removed from a harvested description.
- A state file edited by hand into a form keisaku would write differently stops refresh for that one project until it is fixed.
- After a project's id is changed in the manifest, writes to that project are refused until `keisaku refresh` has run.
- The manifest editor refuses a few hand-written YAML layouts and says which line.
- `refresh` and `status` exit 0 when they report problems.
- The dashboard answers only to host names it trusts, so it cannot be opened from another machine by IP address.
- Windows is not supported.
