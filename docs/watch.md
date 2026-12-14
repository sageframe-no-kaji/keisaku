---
type: spec
project: keisaku
status: living
---

# The watch — `keisaku watch`

An optional long-running process that keeps the projections current. It sits on the hot sources, and when one changes it rewrites the three projections (`full.json`, `public.json`, `status.json`) through `emit_projections`, the same function `keisaku aggregate` calls, then runs one command you configure. That command is where any push to a consumer lives: a copy to a server, a message to a phone, a rebuild of a site. Keisaku hands it paths in its environment and knows nothing else. There is no HTTP, no address, no credential, and no network listener anywhere in keisaku; the address and the credential live with your command.

It needs the `watch` extra (`watchdog`, `loguru`): in a checkout, `uv sync --extra watch`; installed as a tool, the README's `uv tool install` line, which names both extras. Without it, every other command works, and `keisaku watch` says `watch needs the 'watch' extra`, gives both ways to add it, and exits 1.

It finds the manifest the way every command does: `--manifest`, then `KEISAKU_MANIFEST`, then `./keisaku.yaml`, then `~/.config/keisaku/keisaku.yaml`. Project paths resolve as the manifest describes, `KEISAKU_ROOT_MAP` included, so the watch can run on a second machine against a synced copy of your projects.

## Flags

| Flag | Default | Meaning |
|---|---|---|
| `--manifest` | found by the usual lookup | The manifest. Reloaded from disk at every regeneration. |
| `--out` | `aggregate/` beside the manifest | Where the three projections land. Checked, then created, at startup: a folder inside a project the manifest registers as read-only, or one that cannot be created, is a configuration error, and nothing is created. |
| `--once` | off | One regeneration, one run of the command, then exit. No observer, no loop. |
| `--after` | `$KEISAKU_AFTER_REGENERATE` | The command to run after every regeneration. |
| `--after-timeout` | 120 | Seconds before the command is killed. |
| `--debounce` | 3.0 | Seconds of quiet before a regeneration. |
| `--poll` | off (filesystem events) | Check file times every SECONDS instead of listening for events. |
| `--refresh` | off | Refresh every project's `.keisaku.json` (git included) before each regeneration. Never on a machine where the projects have no `.git`. |

## Hot sources

The hot sources are, for each project in the manifest, its state-summary file and its `.keisaku.json`, and the manifest itself. The state-summary file is found the way the closeout ingest finds it: the project folder joined with `contract_path` when the entry declares one, else the first `ho-process-private/kamae-6-*-state-memory.md`, else the first `ho-process/kamae-6-*-state-memory.md` (`docs/state-summary-contract.md`). A read-only project's `.keisaku.json` is not a hot source: keisaku ignores any state file in a read-only folder, so a change to one changes nothing.

Both event backends watch folders, not files, and a project may have no Kamae 6 yet, so the watch set is a set of **folders, watched without recursion**: each project's folder, and the folder that holds or will hold its state-summary file (the declared file's folder, else `ho-process-private/` and `ho-process/`). When that folder does not exist, its nearest existing ancestor stands in (the project folder, for a project with no `ho-process/` yet). When the project folder itself does not exist, or is not a folder keisaku can read, the project is skipped and logged once: `watch: root missing <path>`. The manifest's folder is watched too. A folder shared by two projects is watched once.

An event counts only when its path is:

- a resolved state-summary file;
- a file named `kamae-6-*-state-memory.md` inside the process folder of a project that declares no `contract_path` (a Kamae 6 appearing for the first time);
- the manifest, or a writable project's exact `.keisaku.json`;
- a holder folder that did not exist at resolution, or an ancestor of one, appearing, so the next resolution can watch it. The macOS backend drops the creation of a child folder under a non-recursive watch and reports only the watched folder as modified, so that event counts too, but only while a missing holder below it has started to exist.

Everything else in those folders is ignored: `kamae-4-*.md`, `hos/`, a stray file, a watched folder's own modified event. Some names are ignored wherever they are, a declared path included:

- anything containing `.sync-conflict-`: the conflict copies a file-sync tool makes when two machines edit one file. Regenerating on one would read a file nobody chose. Logged at debug: `watch: ignored conflict file <path>`.
- any other dotfile. Sync tools and editors write a temporary dotfile and rename it onto the real name; the rename lands as an event on the real name, which counts. Editor swap files fall under the same rule.

Only content events count: created, deleted, modified, moved, closed after a write, attributes changed. Opens and read-only closes (inotify reports both) never count; the regeneration reads every Kamae 6, and counting its own reads would loop forever. A move counts when either end passes, because a write-then-rename puts the real name in the destination.

README, description, and git changes are cold sources and are picked up with the next regeneration. When `--refresh` writes a state file, the watch records the file's modification time before it emits, and both backends skip the event for that exact version; a later judgment written to the same file triggers a regeneration.

## Two mechanisms

**Filesystem events (the default).** `watchdog`'s native observer: FSEvents on macOS, inotify on Linux, one watch per folder. The process sleeps until something moves; when nothing is pending the loop checks the observer's flag once a second, so a change waits at most that on top of the debounce window.

**`--poll SECONDS`.** No observer. Every SECONDS the loop reads the modification time of each existing state-summary file, each Kamae 6 in each project's process folders, each `.keisaku.json`, and the manifest. A file appearing, disappearing, or changing its time is a change. Use it when events do not arrive: on a network mount (inotify does not see writes another machine makes over NFS or SMB), or when the event backend drops events under heavy churn. Same rule, same debounce, same regeneration.

## Debounce

Each qualifying event moves one deadline to now plus `--debounce` (3.0 seconds by default). When the deadline passes, the loop regenerates once and clears it. A burst (a sync tool delivering a folder over several seconds, an editor's write, rename and attribute change, a sweep across many projects) is one regeneration after the last event settles. Events that arrive while a regeneration runs are served by exactly one more after it. Regenerations never overlap: the observer thread only filters and flags, and every regeneration runs on the main thread.

## The regeneration

Once at startup, before the first wait, so a consumer that starts with the watch gets a current file and a restarted watch catches up on what it missed. Then once per debounced burst:

1. The manifest is reloaded and the watch set resolved again; new folders are watched and dropped ones released. A manifest that fails to load (half-saved YAML, a validation error, a file that cannot be read mid-replace) is logged at error, the previous watch set stays, and that regeneration is skipped, so a bad save never stops the watch or empties its projections. A manifest that has lost its `projects` key after holding projects is treated as an incomplete save. The explicit `projects: []` written when the last project is removed is accepted. The next valid save resolves the set and regenerates.
2. With `--refresh`, every project's state file is refreshed (below).
3. `emit_projections` writes `full.json`, `public.json`, and `status.json` into `--out`, each to a temporary file in the same folder and then renamed onto its name, readable by every user. A failure before the rename leaves the previous file exactly as it was; a consumer never sees a truncated or missing projection.
4. The command runs.

A regeneration that raises (a Kamae 6 that is not UTF-8, a project folder that vanished mid-read, a full disk) is logged at error with its traceback; the loop goes back to waiting, and the next qualifying event tries again. The watch never dies on data.

## The command

**Configuration.** `--after CMD`; when the flag is absent, `KEISAKU_AFTER_REGENERATE`; when both are absent, nothing runs. The flag wins over the variable, and an empty `--after ''` switches an inherited variable off. One command, not a list: a second step belongs inside one script.

**Execution.** Through the shell, `/bin/sh -c`. The command is your configuration (a service definition, a compose file), never input keisaku reads from a project, and the shell is what expands `$KEISAKU_STATUS_PATH` and carries pipes and redirections. Its output and errors flow into the watch's own. It runs in its own session, so a terminal's Ctrl-C reaches the watch and not the command.

**Environment.** The watch's own environment plus three variables:

| Variable | Value |
|---|---|
| `KEISAKU_STATUS_PATH` | the absolute path of `status.json` |
| `KEISAKU_AGGREGATE_DIR` | the absolute output folder; `full.json` and `public.json` sit beside the status file |
| `KEISAKU_GENERATED_AT` | the emission's `generated_at`, an ISO time to the second |

**Timeout.** `--after-timeout` (120 seconds by default). When it passes, the command's whole process group is killed, so nothing it started is orphaned, and the kill is logged at error. A push hanging on a dead consumer never hangs the watch.

**Failure.** A non-zero exit, a timeout (reported as exit code 124), a command that cannot be started (127), or one stopped under `--once` (143) is logged at error with its code and never stops the watch. The projections it was told about are already on disk and whole. The next regeneration runs the command again, so a push missed while the consumer was down lands with the next edit.

## `--refresh`

Off by default, and a property of the machine, named on the command line; there is no environment variable for it. When it is on, every regeneration (the startup one, each debounced one, the single `--once` one) first runs the same refresh as `keisaku refresh`: for every writable project whose folder exists inside a git repository, derive the record from its files (git history included), merge it over the state file on disk so judgments win as in every refresh, seat a declared `id`, and write the `.keisaku.json` **only when its content changed**, `generated_at` aside. A refresh with no cold change touches nothing; without that rule every Kamae 6 edit would rewrite every project's state file, and a sync tool would ship them all. Each write is atomic. Missing project folders are skipped. A folder with no git repository is skipped too, logged once per run as `watch: refresh skipped <n> entr(ies) with no git repository`, and a git date the derivation cannot find never overwrites one the file already holds. It writes and never commits. The log says `watch: refreshed <n> state file(s)`.

It exists because the git-derived facts (`last_updated`, `created`) otherwise stay as the last `keisaku refresh` left them.

**Never on a machine without `.git`.** Against a synced copy with no git history, the derivation finds no repository and returns no git facts, and the refresh would have nothing true to write. Leave the flag off there; the watch then reads the state files the copy carries.

A refresh failure in one project (a `.keisaku.json` that is not exactly a state file's envelope, a record in it that does not validate, or that a rewrite would not reproduce whole (a key keisaku does not know at any depth, a key written twice in one object, a value it would write in another form or cannot read at all), or a project path that is not a folder keisaku can read) is logged at error with its path (`watch: refresh failed for <path> (left as it was)`) and the rest refresh. The projections still emit, and the drift report names the unreadable file.

## `--once` and exit codes

`keisaku watch --once` performs one regeneration and one run of the command, then exits. It is the shape for a scheduled job, and the way to prove a configuration before running the watch for good.

| Code | When |
|---|---|
| 0 | `--once`: the projections were written and the command (if any) exited 0. Long-running: stopped by SIGTERM or SIGINT. |
| 1 | `--once`: the regeneration raised, or the command failed, timed out, or was stopped by SIGTERM or SIGINT. Either mode: a configuration error before the first regeneration, such as no manifest found, a manifest that does not load at startup, an output folder inside a read-only project or one that cannot be created, a bad `KEISAKU_LOG_LEVEL`, or the extra missing. |

The long-running mode never exits on a data failure or a command failure.

## Signals

SIGTERM (a service manager stopping the watch) and SIGINT (Ctrl-C) request a stop. The loop finishes what it is doing (a regeneration in progress completes, and a running command is waited on up to its timeout), then stops the observer, logs `watch: stopped`, and exits 0. No partial files, no orphaned child.

The handler takes no lock and calls nothing that can block: it sets a flag and writes one byte to a pipe the loop sleeps on (`watch.StopRequest`). A signal can land at any point in the loop's wait, and a handler that waited on a lock the interrupted thread already held would wedge the process for good, deaf to every later signal.

Under `--once` the same handlers are installed, with one difference: a stop request does not wait out the command. A command not yet started is skipped; a running one has its process group killed; either is reported as 143, and the watch exits 1. The command runs in its own session, so without this a SIGTERM to `--once` would leave it running alone. There is no pid file and no lock file: run one watch per manifest under whatever supervises it.

## Logging

`loguru`, one sink on stderr, at the level `KEISAKU_LOG_LEVEL` names (`INFO` by default). No log file: a service manager captures stderr. One line per event worth stopping for:

- `watch: started — <n> directories, <m> contract files, <mechanism>, debounce <s>s`
- `watch: refreshed <n> state file(s)` (with `--refresh`)
- `watch: regenerated <rows> status rows, <records> records in <s>s -> <out>`
- `watch: after-command exited <code> in <s>s`, at error when non-zero; `timed out after <s>s and was killed`; `could not start`
- `watch: watch set re-resolved — <n> directories`, `watch: root missing <path>`
- `watch: regeneration failed` with the traceback; `watch: manifest failed to load; keeping the previous watch set`
- at debug: each counted change, each ignored conflict file
- `watch: stopped`

## What the watch is not

Not a server: nothing listens. Not a scheduler: it regenerates on change and at startup, never on a clock. Not a pusher: it knows a path and a command, never an address or a credential. Not a watcher of cold sources. Not a second derivation: it calls the same `emit_projections` that `keisaku aggregate` calls, so a projection the watch writes and one written by hand are the same bytes for the same inputs.

The code is `src/keisaku/watch.py`; the command is in `src/keisaku/cli.py`.
