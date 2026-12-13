# 警策 keisaku

*The truth, derived — never maintained.*

Keisaku shows where every one of your [Ho System](https://github.com/sageframe-no-kaji/ho-system) projects stands, on one page, without being told. It reads what each project already keeps — the README, the git history, the Kamae chain, the state-summary block you write when you close a session — and derives the rest. Nothing is fed. Nothing drifts.

![The Projects page: six projects, one blocked, one stale, each with its stage and next step](docs/images/projects-light.png)

**Status:** beta. I have run my own work on the private build this came from since July 2026. This public cut is new, and its interface may still move.

## What's broken

A practitioner with one Ho project knows where it stands. A practitioner with six does not. Each project is individually legible: its Kamae 6 says what was just completed, what comes next, and what is blocked. Collectively they are invisible. There is no page that reads all of them at once, so the aggregate lives in your head, and every cold start — yours or an agent's — pays to rebuild it.

The usual answer is a board. A board is a second copy of the truth, and a second copy lies the moment you stop feeding it.

## What keisaku does

It reads the first copy.

- **Where a project stands** comes from its state-summary block: stage, last step, next step, holdup. You already write this at the end of every session. Keisaku reads it fresh at every look and keeps no copy in the project.
- **What a project is** comes from its own files: the name from the README, the dates from git, the license from `LICENSE`, the stack from its package manifest, the description from `metadata/description.md`.
- **What you think of it** is the only thing you enter: how much it matters, whether it is public, what it belongs with. A project's judgments live in its own `.keisaku.json`, and no refresh will ever touch them.

Then it serves that one picture four ways: a local dashboard, a command line, an MCP server for your agents, and an optional public feed for a portfolio site.

The reasoning behind it — one home per fact, derived fields overwritten by design, private until you say otherwise — is in [APPROACH.md](APPROACH.md).

## The dashboard

Open a project and its state is there, as its own Kamae 6 states it.

![A project expanded: last step, next step, and a blocked holdup](docs/images/projects-expanded.png)

Open its chain and the whole build is there: every Kamae document, every ho and its status, each one a click from the file itself.

![The chain pane: a project's Kamae documents and hos, with one ho open on its agent tasks](docs/images/chain-pane.png)

Switch to Edit and the judgments are on the same page. Each control writes to the project's own state file.

![The Projects page in Edit mode, with judgment controls on each project](docs/images/projects-edit.png)

It runs on your machine, answers only to `127.0.0.1`, and loads nothing from any other host. There is a dark theme, and it holds together on a phone.

<p>
  <img src="docs/images/projects-dark.png" alt="The Projects page in the dark theme" width="64%">
  <img src="docs/images/projects-phone.png" alt="The Projects page at phone width" width="26%">
</p>

## Try it in two minutes

The repository builds a demo workspace of six invented Ho projects, the ones in the pictures above.

```sh
git clone https://github.com/sageframe-no-kaji/keisaku
cd keisaku
uv sync --all-extras
uv run python scripts/make_demo.py /tmp/keisaku-demo
KEISAKU_NOW=2026-11-20T16:45:00 uv run keisaku serve --manifest /tmp/keisaku-demo/keisaku.yaml
```

Then open <http://127.0.0.1:8730/>. `KEISAKU_NOW` pins the clock to the day the demo was written for, so its ages read the way the pictures show. You never set it for real work.

## Use it on your own projects

Install it, with the dashboard and the watch:

```sh
uv tool install --python ">=3.11" "keisaku[server,watch] @ git+https://github.com/sageframe-no-kaji/keisaku"
```

Make a manifest and name your projects:

```sh
mkdir ~/keisaku && cd ~/keisaku
keisaku init
keisaku add ~/code/trackfold
keisaku add ~/code/tillroll
```

`add` tells you what it found in each folder:

```text
Added trackfold (/home/you/code/trackfold) to /home/you/keisaku/keisaku.yaml.
Found a README.md, a git repository, and a state-summary block (stage beta).
```

Then read them:

```sh
keisaku refresh     # writes each project's .keisaku.json
keisaku status      # every project, read fresh, in the terminal
keisaku serve       # the dashboard
```

On the demo workspace, `keisaku status` prints this:

```text
project         stage       headline                                                  as of
trackfold       beta        ho-06: finish the FIT developer-field reader (two watch…  2026-11-18
trackfold-docs  dev         ho-03: the cookbook.                                      2026-11-13
   ! holdup: Search covers the guide but not the API pages yet; that is ho-04.
routecut        dev         ho-04: privacy zones.                                     2026-08-21
coop-pantry     dev         Once the board has answered, finish ho-04 with the chos…  2026-11-09
  !! BLOCKED: the co-op board decides on 3 December whether members' email addresses may be kept on a hosted database. Sign-in (ho-04) cannot be finished until then.
birdtally       kamae       Write the system design.                                  2026-11-19
   ! holdup: Walk a survey with the club before designing the sheet; the next one is 6 December.
tillroll        production  ho-09: read the new bank's CSV export before the old ac…  2026-10-03
   ! holdup: The nightly run missed 14 October when the server rebooted for updates; add a catch-up run at start before trusting October's report.
! stale: routecut (as_of 2026-08-21 < last_updated 2026-11-14)
6 project(s) · 5 edge(s) · 1 drift item(s) · read in 0.13s
```

A judgment is one command, or one control in the dashboard:

```sh
keisaku set trackfold importance 8
keisaku set trackfold visibility public
```

## What it reads, and what it writes

It reads, in each project you register:

| File | For |
|---|---|
| `README.md` | the name, and its live and demo links |
| git | the remote, the first and last commit dates |
| `LICENSE`, the package manifest | license, stack, starting tags |
| `metadata/description.md` | the descriptions ([contract](docs/description-contract.md)) |
| `ho-process/kamae-6-<project>-state-memory.md` | the state-summary block ([contract](docs/state-summary-contract.md)) |
| `ho-process/` | the Kamae chain and the hos |

A project that keeps a private process root is read from `ho-process-private/` first.

It writes one file per project: `.keisaku.json` at the root. That file is a build artifact, treated like a lockfile. It holds the derived facts and your judgments, and never the hot state. Mark a project `read_only` in the manifest and keisaku writes nothing there at all.

Beside the manifest it writes `aggregate/`, three composed views. Delete the folder and nothing is lost.

It keeps no database, opens no account, and sends nothing anywhere.

## It needs the Ho System

Keisaku is a companion to the method. It can show where a project stands only because the Ho System has you write that down, in a fixed form, at a fixed path, as part of closing every session:

```markdown
**STATE-SUMMARY**
- **COMPLETED** — 2026-11-18. ho-05 closed: elevation smoothing.
- **NEXT** — ho-06: finish the FIT developer-field reader.
- **ACTION ITEMS / BLOCKS** — none
- **PROJECT LIFECYCLE** — `beta`
```

A repository without that block will show its name and its dates. It will not show where it stands, because nobody wrote that down. If your projects do not run under Ho, this is the wrong tool, and the README of the [Ho System](https://github.com/sageframe-no-kaji/ho-system) is the place to start.

## For your agents

`keisaku mcp` is an MCP server over stdio. An agent starting cold in a project asks one question and gets the state, instead of spending tens of thousands of tokens reconstructing it.

```json
{
  "mcpServers": {
    "keisaku": {
      "command": "keisaku",
      "args": ["mcp", "--manifest", "/home/you/keisaku/keisaku.yaml"]
    }
  }
}
```

Six tools: `overview`, `needs_me`, `work_state`, `graph`, `drift`, and `set_editorial`, the one that writes. It writes judgments only. A derived field refuses. The full description is in [docs/mcp-face.md](docs/mcp-face.md).

## A public feed, if you want one

`keisaku aggregate` writes `aggregate/public.json`: the public half of the record, shaped for a portfolio site to read. A project appears in it only when you have marked it public. Your next steps and holdups are never in it. Neither is any field declared private, or any credential found in a harvested address.

The feed carries your vocabulary with it. Types, themes, sections, families, companions are optional levels of tagging. Their jobs are fixed. Their names are yours:

```yaml
labels:
  door: Section
  family: Range
```

Every key, its type, and the promise about what never appears are in [docs/portfolio-feed.md](docs/portfolio-feed.md).

## Always on

`keisaku watch` sits on your projects' state-summary files and the manifest, rewrites the three views when one changes, and then runs one command you configure. That command is where a push to anything else lives. Keisaku holds no address and no credential. See [docs/watch.md](docs/watch.md).

## How it works

| Part | Job |
|---|---|
| The harvesters | Three deterministic readers: the repository, the state-summary block, the description. They parse and never guess. |
| The record | One schema. Every field declares who may write it and who may read it. |
| The manifest | `keisaku.yaml`, the one file kept by hand: which folders are projects. |
| The aggregate | Composes the per-project records into three views. |
| The faces | Dashboard, command line, MCP server, watch. |

Python 3.11 or newer. pydantic for the record, typer for the command line, FastAPI and HTMX for the dashboard. Files in, files out.

The design is in [ho-process/](ho-process/), the project's own Kamae chain, kept in the open: the seed, the system design, the ho overview, every ho, and the build record.

## Development

```sh
uv sync --all-groups --all-extras
uv run pre-commit install
uv run pytest
```

The stack is ruff, mypy in strict mode, and pytest with coverage held above 90 percent. The pre-commit hook runs all of it.

The screenshots are generated, not taken by hand:

```sh
uv run --group screenshots python scripts/capture_screenshots.py
```

## The name

The keisaku (警策) is the stick carried in a Zen meditation hall. It does no work of its own. It tells you where you are, and it prods where attention has drifted.

## License

MIT. See [LICENSE](LICENSE).

---

*Built by [Andrew Todd Marcus](https://atmarcus.net) under the [Ho System](https://github.com/sageframe-no-kaji/ho-system).*
