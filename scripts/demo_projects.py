"""The six invented projects of keisaku's demo workspace, as file contents
and commits.

Everything here is invented: the projects, the club, the co-op, the
addresses (all under the reserved `example.org` and `example.net`
domains). Together they read as one developer's body of work: a Python
library, a command-line tool built on it, the library's documentation site,
a small web app for a food co-op, a household service that has run in
production for months, and an idea that is still only a seed.

Each project is a list of commits, oldest first. A commit names the files it
writes, with their full text. A file written again by a later commit is
replaced. Inside a file, `<<commit:N>>` stands for the short hash of the
project's N-th commit (counting from 1), which must already exist when the
file is written; it lets a ho document record the commit range it closed.

`scripts/make_demo.py` turns these into git repositories.
"""

from dataclasses import dataclass
from types import MappingProxyType


@dataclass(frozen=True)
class Commit:
    """One commit: when it was made (UTC, ISO 8601), its message, and the
    files it writes, by path relative to the project's folder."""

    when: str
    message: str
    files: MappingProxyType[str, str]


@dataclass(frozen=True)
class DemoProject:
    """One invented project: its folder name and its history."""

    folder: str
    commits: tuple[Commit, ...]


def with_paths(when: str, message: str, files: dict[str, str]) -> Commit:
    """A commit writing `files`, by path relative to the project's folder."""
    return Commit(when, message, MappingProxyType(dict(files)))


MIT = """\
MIT License

Copyright (c) {year} Demo Author

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""

ISC = """\
ISC License

Copyright (c) {year} Demo Author

Permission to use, copy, modify, and/or distribute this software for any
purpose with or without fee is hereby granted, provided that the above
copyright notice and this permission notice appear in all copies.

THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES WITH
REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF MERCHANTABILITY
AND FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR ANY SPECIAL, DIRECT,
INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES WHATSOEVER RESULTING FROM
LOSS OF USE, DATA OR PROFITS, WHETHER IN AN ACTION OF CONTRACT, NEGLIGENCE OR
OTHER TORTIOUS ACTION, ARISING OUT OF OR IN CONNECTION WITH THE USE OR
PERFORMANCE OF THIS SOFTWARE.
"""


def state_memory(project: str, completed: str, next_step: str, holdup: str, stage: str) -> str:
    """A Kamae 6 with its state-summary block."""
    return f"""\
---
type: state-memory
project: {project}
kamae: 6
status: living
---

# {project} — State Memory

**STATE-SUMMARY**
- **COMPLETED** — {completed}
- **NEXT** — {next_step}
- **ACTION ITEMS / BLOCKS** — {holdup}
- **PROJECT LIFECYCLE** — {stage}

Hot and non-canonical: git and the ho documents win on any disagreement.
"""


def ho_document(project: str, ho: str, title: str, status: str, phase: str, body: str) -> str:
    """A per-ho document with its front matter. `body` follows the title."""
    return f"""\
---
type: ho-document
project: {project}
ho: "{ho}"
title: {title}
status: {status}
phase: {phase}
---

# Ho {ho} — {title}

{body}"""


def ho_closed(
    project: str, ho: str, title: str, phase: str, commits: tuple[int, int], body: str
) -> str:
    """A closed ho document, recording the commit range it closed."""
    start, end = commits
    return f"""\
---
type: ho-document
project: {project}
ho: "{ho}"
title: {title}
status: complete
phase: {phase}
commit: <<commit:{start}>>..<<commit:{end}>>
---

# Ho {ho} — {title}

{body}"""


# ── trackfold: the library ───────────────────────────────────────────────────

TF = "trackfold"
TF_P1 = "Phase 1 — Read everything"
TF_P2 = "Phase 2 — Numbers you can trust"

TRACKFOLD_SEED = """\
---
type: seed
project: trackfold
kamae: 1
status: sealed
---

# Trackfold — Seed

## What is broken

Every small tool I write against my rides and hikes starts with a hundred
lines of parsing I have already written twice. The phone exports GPX, the old
bike computer TCX, the watch FIT: three formats, three ideas of what a lap is,
and climbing totals that disagree by half on the same morning.

## For whom

Me first, then anyone writing Python against their own activity files: a
heatmap, a training log, a route planner. Not a fitness platform. A library.

## What done looks like

`read(path)` returns the same `Route` whatever the format. The numbers match
what the device showed, or the documentation says why they do not.

## Not this

No uploading, no accounts, no maps. Drawing the route is someone else's job.
"""

TRACKFOLD_DESIGN = """\
---
type: system-design
project: trackfold
kamae: 2
status: decided
---

# Trackfold — System Design

| # | Decision |
|---|---|
| D1 | Pure Python. lxml for GPX and TCX, fitdecode for FIT, nothing compiled of our own. No numpy: the smoothing is small enough to write. |
| D2 | One immutable `Route` dataclass. Readers produce it; nothing mutates it. Edits return a new route. |
| D3 | Elevation keeps its source. Each point records whether its altitude came from a barometer or from GPS, and smoothing treats the two differently. |
| D4 | Laps are the device's, never inferred. Pause detection is the one inference, and it is optional. |
| D5 | 0.x until the `Route` field names stop moving. 1.0 freezes them. |

Open: whether the GPX writer keeps vendor extensions it does not understand.
Decided in ho-07.
"""

TRACKFOLD_OVERVIEW = """\
---
type: ho-overview
project: trackfold
kamae: 4
status: living
---

# Trackfold — Ho Overview

Two phases. First read every format into the one model; then make the numbers
on it trustworthy enough to quote.

## Phase 1 — Read everything

### ho-01 — Route model and GPX reader
**Status:** complete

### ho-02 — TCX reader and laps
**Status:** complete

### ho-03 — FIT reader
**Status:** complete

### ho-04 — Pauses

## Phase 2 — Numbers you can trust

### ho-05 — Elevation smoothing

### ho-06 — FIT developer fields and the 0.9 release

### ho-07 — GPX writer

### ho-08 — 1.0: freeze the field names
"""

TRACKFOLD_HO04 = ho_closed(
    TF,
    "04",
    "Pauses",
    TF_P1,
    (5, 5),
    """\
A route that sat at a café for forty minutes should not average 9 km/h.

## Deliver

1. `Route.pauses`: spans where speed stays under 0.5 m/s for longer than a
   threshold, 60 seconds by default.
2. `moving_time` and `moving_speed` beside the elapsed ones.
3. Detection is optional: `read(path, pauses=False)` skips it.

## Results

Closed 2026-07-30. The café sample reads 2 h 11 min moving of 2 h 52 min
elapsed, matching the bike computer to the minute. Pauses shorter than the
threshold are merged into the moving time, not dropped.
""",
)

TRACKFOLD_HO05 = ho_closed(
    TF,
    "05",
    "Elevation smoothing",
    TF_P2,
    (7, 8),
    """\
Climbing is the number people quote, and ours is wrong on noisy days: GPS
altitude wanders by ten metres while standing still, and every wobble counts
as climbing.

## Deliver

1. Points carry `altitude_source`: `barometer`, `gps`, or `unknown`.
2. Barometric altitude gets a light filter; GPS altitude a heavier one, then
   a 3 m hysteresis before a rise counts.
3. A route with both sources prefers the barometer and fills its gaps from
   GPS, offset to meet it.

## Acceptance

- The hill-repeat sample reads within 5 percent of the surveyed 400 m.
- A flat riverside loop reads under 20 m of climbing.

## Results

Closed 2026-11-18. Hill repeats: 412 m, down from 790. Riverside loop: 9 m.
`Route.ascent` is renamed `Route.gain_m`; the old name warns until 1.0.
""",
)

TRACKFOLD_HO06 = ho_document(
    TF,
    "06",
    "FIT developer fields and the 0.9 release",
    "in-progress",
    TF_P2,
    """\
Some watches write power, cadence and running dynamics as developer fields,
whose meaning is declared inside the file itself. Today trackfold skips them.

## Deliver

### AT-01 — Read developer-field definitions
Read the field description messages and attach each developer field to the
points under its declared name and units.

### AT-02 — Two failing samples
`tests/samples/watch-a-intervals.fit` and `watch-b-trail.fit` fail on field
254. Find out whether the files or the reader are wrong.

### AT-03 — Release 0.9.0
Changelog, the migration note for `gain_m`, and a tag. Publishing waits until
the docs site has the new reference pages.

## Acceptance

- Every sample in `tests/samples/` reads without a warning.
- `pip install trackfold==0.9.0` from a local build passes the doctests.
""",
)

TRACKFOLD_HO07 = ho_document(
    TF,
    "07",
    "GPX writer",
    "draft",
    TF_P2,
    """\
Write a `Route` back out as GPX 1.1, so routecut and anything else built on
trackfold can save what it changed.

## Open

Whether to keep vendor extensions trackfold does not understand. Keeping them
is kinder to the next tool; dropping them is the only way to promise the file
is valid. Leaning towards keeping them behind `keep_extensions=True`.
""",
)

TRACKFOLD_README = """\
# Trackfold — one route model for GPX, FIT and TCX

Trackfold reads the track files that phones, bike computers and watches
export, and folds them into one typed `Route`: points, laps, pauses, and an
elevation profile you can trust.

```python
from trackfold import read

route = read("saturday-loop.fit")
print(route.distance_km, route.gain_m, route.moving_time)
```

## Install

    pip install trackfold

Python 3.11 or newer. No compiled code of its own.

## What it does

- Reads GPX 1.1, TCX, and FIT.
- Keeps the device's laps and finds the pauses, so moving time is honest.
- Smooths barometric and GPS elevation separately, so a climbing total stops
  doubling on a noisy day.

## Status

Beta. The `Route` model is settling for 1.0; the changelog lists every renamed
field. The documentation site has the guide, the API reference and recipes.
"""

TRACKFOLD_DESCRIPTION = """\
# trackfold — description

Trackfold is a Python library that reads GPX, TCX and FIT track files into one typed route model.

It handles the parts that make track files tedious: laps and pauses as the
device recorded them, and elevation that comes from two sources of different
quality. Barometric and GPS altitude are smoothed separately, so a total climb
no longer doubles on a windy day. The library has no compiled code of its own
and is the base that routecut and the documentation site build on.
"""

TRACKFOLD_PYPROJECT = """\
[project]
name = "trackfold"
version = "{version}"
description = "One route model for GPX, FIT and TCX track files"
requires-python = ">=3.11"
license = {{ text = "MIT" }}
dependencies = [
    "lxml>=5.2",
    "fitdecode>=0.10",
]

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"
"""

TRACKFOLD_INIT = '''\
"""Trackfold: one route model for GPX, FIT and TCX track files."""

from trackfold.model import Point, Route
from trackfold.read import read

__all__ = ["Point", "Route", "read"]
__version__ = "{version}"
'''

TRACKFOLD = DemoProject(
    "trackfold",
    (
        with_paths(
            "2026-03-02T19:40:00+00:00",
            "Seed and system design",
            {
                "ho-process/kamae-1-trackfold-seed.md": TRACKFOLD_SEED,
                "ho-process/kamae-2-trackfold-system-design.md": TRACKFOLD_DESIGN,
            },
        ),
        with_paths(
            "2026-03-05T20:12:00+00:00",
            "Route model and GPX 1.1 reader",
            {
                "README.md": TRACKFOLD_README,
                "LICENSE": MIT.format(year=2026),
                "pyproject.toml": TRACKFOLD_PYPROJECT.format(version="0.1.0"),
                "src/trackfold/__init__.py": TRACKFOLD_INIT.format(version="0.1.0"),
                "src/trackfold/model.py": '"""The Route and its points."""\n',
                "src/trackfold/read.py": '"""Read a track file of any supported format."""\n',
                "src/trackfold/gpx.py": '"""GPX 1.1."""\n',
                "ho-process/kamae-4-trackfold-ho-overview.md": TRACKFOLD_OVERVIEW,
            },
        ),
        with_paths(
            "2026-04-18T18:03:00+00:00",
            "TCX reader; keep the device's laps",
            {"src/trackfold/tcx.py": '"""TCX, laps as the device recorded them."""\n'},
        ),
        with_paths(
            "2026-06-07T09:25:00+00:00",
            "FIT reader",
            {"src/trackfold/fit.py": '"""FIT, through fitdecode."""\n'},
        ),
        with_paths(
            "2026-07-12T20:31:00+00:00",
            "Pause detection and moving time",
            {"src/trackfold/pauses.py": '"""Pauses: spans under walking speed."""\n'},
        ),
        with_paths(
            "2026-07-30T19:18:00+00:00",
            "Merge pauses shorter than the threshold into moving time",
            {
                "src/trackfold/pauses.py": '"""Pauses: spans under walking speed, merged."""\n',
                "metadata/description.md": TRACKFOLD_DESCRIPTION,
                "ho-process/hos/ho-04-pauses.md": TRACKFOLD_HO04,
            },
        ),
        with_paths(
            "2026-10-24T08:47:00+00:00",
            "Record where each altitude came from",
            {"src/trackfold/elevation.py": '"""Elevation by source."""\n'},
        ),
        with_paths(
            "2026-11-17T21:05:00+00:00",
            "Smooth barometric and GPS altitude apart; rename ascent to gain_m",
            {
                "src/trackfold/elevation.py": '"""Elevation by source, smoothed apart."""\n',
                "pyproject.toml": TRACKFOLD_PYPROJECT.format(version="0.9.0b2"),
                "src/trackfold/__init__.py": TRACKFOLD_INIT.format(version="0.9.0b2"),
            },
        ),
        with_paths(
            "2026-11-18T07:55:00+00:00",
            "Close ho-05, open ho-06",
            {
                "ho-process/hos/ho-05-elevation-smoothing.md": TRACKFOLD_HO05,
                "ho-process/hos/ho-06-fit-developer-fields.md": TRACKFOLD_HO06,
                "ho-process/hos/ho-07-gpx-writer.md": TRACKFOLD_HO07,
                "ho-process/kamae-6-trackfold-state-memory.md": state_memory(
                    TF,
                    "2026-11-18. ho-05, elevation smoothing: barometric and GPS altitude are "
                    "smoothed apart and merged by source. The hill-repeat sample now reads 412 m "
                    "of climbing, not 790. Tagged 0.9.0b2 locally.",
                    "ho-06: finish the FIT developer-field reader (two watch exports in "
                    "tests/samples still fail on field 254), then write the migration note for "
                    "`Route.gain_m`, which replaces `Route.ascent`.",
                    "none",
                    "`beta`",
                ),
            },
        ),
    ),
)


# ── trackfold-docs: the library's documentation site, a companion ──────────

TD = "trackfold-docs"
TD_P1 = "Phase 1 — A site that builds"
TD_P2 = "Phase 2 — Pages people need"

TRACKFOLD_DOCS = DemoProject(
    "trackfold-docs",
    (
        with_paths(
            "2026-06-10T19:00:00+00:00",
            "Seed and overview for the documentation site",
            {
                "ho-process/kamae-1-trackfold-docs-seed.md": """\
---
type: seed
project: trackfold-docs
kamae: 1
status: sealed
---

# Trackfold docs — Seed

The README has outgrown itself. People asking how to split a ride or why
their climbing total changed between versions are asking questions the README
cannot answer in one page. Trackfold needs a guide, a reference that cannot
drift from the code, and recipes that are tested.

For whom: anyone who has just run `pip install trackfold` and wants the second
step. Not a blog; no news page.
""",
                "ho-process/kamae-4-trackfold-docs-ho-overview.md": """\
---
type: ho-overview
project: trackfold-docs
kamae: 4
status: living
---

# Trackfold docs — Ho Overview

## Phase 1 — A site that builds

### ho-01 — Eleventy site and the getting-started guide
**Status:** complete

### ho-02 — API reference from docstrings

## Phase 2 — Pages people need

### ho-03 — The cookbook

### ho-04 — Search across the guide and the reference

### ho-05 — Versioned docs for 0.9 and 1.0
""",
            },
        ),
        with_paths(
            "2026-06-14T10:30:00+00:00",
            "Eleventy site with the getting-started guide",
            {
                "README.md": """\
# Trackfold docs — the documentation site for trackfold

Source for the trackfold documentation: a getting-started guide, the API
reference generated from trackfold's docstrings, and a cookbook of recipes
that run as tests.

Live at [trackfold.example.org](https://trackfold.example.org/).

## Build

    npm install
    npm run build      # writes _site/
    npm run serve      # rebuilds on save

The API pages are generated by `scripts/api.mjs` from a trackfold checkout;
point `TRACKFOLD_SRC` at it.
""",
                "LICENSE": MIT.format(year=2026),
                "package.json": """\
{
  "name": "trackfold-docs",
  "private": true,
  "scripts": {
    "build": "eleventy",
    "serve": "eleventy --serve"
  },
  "dependencies": {
    "@11ty/eleventy": "^3.0.0",
    "markdown-it-anchor": "^9.2.0"
  }
}
""",
                "src/index.md": "# Trackfold\n\nOne route model for GPX, FIT and TCX.\n",
                "src/guide/getting-started.md": "# Getting started\n",
            },
        ),
        with_paths(
            "2026-11-12T20:40:00+00:00",
            "API reference generated from trackfold's docstrings",
            {
                "scripts/api.mjs": "// Generate the API pages from trackfold's docstrings.\n",
                "src/api/index.md": "# API reference\n",
                "ho-process/hos/ho-01-site-and-guide.md": ho_closed(
                    TD,
                    "01",
                    "Eleventy site and the getting-started guide",
                    TD_P1,
                    (2, 2),
                    """\
## Results

Closed 2026-06-14. The site builds in under two seconds and deploys from the
main branch. The guide walks from `pip install` to a printed climbing total.
""",
                ),
                "metadata/description.md": """\
# trackfold-docs — description

The documentation site for trackfold: a guide, an API reference generated from the code, and tested recipes.

The reference pages are generated from trackfold's docstrings at build time,
so they cannot drift from the release they describe. The cookbook's recipes
run as doctests against the current release.
""",
            },
        ),
        with_paths(
            "2026-11-13T08:15:00+00:00",
            "Close ho-02",
            {
                "ho-process/hos/ho-02-api-reference.md": ho_closed(
                    TD,
                    "02",
                    "API reference from docstrings",
                    TD_P1,
                    (3, 3),
                    """\
## Results

Closed 2026-11-13. Every public name in trackfold 0.9 has a page, generated
from its docstring, with a link to the line that defines it.
""",
                ),
                "ho-process/hos/ho-03-cookbook.md": ho_document(
                    TD,
                    "03",
                    "The cookbook",
                    "ready",
                    TD_P2,
                    """\
Three recipes first, each a page and a doctest:

1. Split a ride at a café stop.
2. Join the two halves of a hike recorded on different devices.
3. Smooth a barometric profile and compare it with the raw one.
""",
                ),
                "ho-process/kamae-6-trackfold-docs-state-memory.md": state_memory(
                    TD,
                    "2026-11-13. ho-02, the API reference: every public name in trackfold 0.9 "
                    "has a page generated from its docstring, linked to its source line.",
                    "ho-03: the cookbook. Three recipes first: split a ride at a café stop, join "
                    "two halves of a hike recorded on different devices, and smooth a "
                    "barometric profile. Each one runs as a doctest against trackfold 0.9.0b2.",
                    "Search covers the guide but not the API pages yet; that is ho-04.",
                    "`dev`",
                ),
            },
        ),
    ),
)


# ── routecut: the command-line tool, attached to trackfold; its state is stale ──

RC = "routecut"
RC_P1 = "Phase 1 — The everyday edits"
RC_P2 = "Phase 2 — Safe to share"

ROUTECUT_README_FIRST = """\
# routecut — trim, split and join track files from the shell

`routecut` is a small command-line tool built on trackfold. It does the edits
I kept opening a map editor for:

    routecut trim ride.fit --start 0:04:30 --end 2:15:00 -o ride-trimmed.gpx
    routecut split hike.gpx --at-pause 20m

## Install

    pipx install routecut
"""

ROUTECUT_README = """\
# routecut — trim, split and join track files from the shell

`routecut` is a small command-line tool built on trackfold. It does the four
edits I kept opening a map editor for:

    routecut trim ride.fit --start 0:04:30 --end 2:15:00 -o ride-trimmed.gpx
    routecut split hike.gpx --at-pause 20m
    routecut join morning.gpx afternoon.fit -o day.gpx
    routecut mask ride.gpx --zone home -o ride-public.gpx

`mask` drops every point inside a privacy zone named in
`~/.config/routecut/zones.toml`, so a track can be shared without showing
where you live.

## Install

    pipx install routecut
"""

ROUTECUT_PYPROJECT = """\
[project]
name = "routecut"
version = "{version}"
description = "Trim, split, join and mask track files from the shell"
requires-python = ">=3.11"
license = {{ text = "MIT" }}
dependencies = [
    "trackfold>=0.9.0b1",
    "click>=8.1",
]

[project.scripts]
routecut = "routecut.cli:main"
"""

ROUTECUT = DemoProject(
    "routecut",
    (
        with_paths(
            "2026-05-04T21:10:00+00:00",
            "Seed",
            {
                "ho-process/kamae-1-routecut-seed.md": """\
---
type: seed
project: routecut
kamae: 1
status: sealed
---

# routecut — Seed

Four edits account for nearly every time I open a map editor: cut the drive
to the trailhead off the start, split a two-day hike, join a ride whose watch
battery died halfway, and hide where I live before posting a track. Each takes
ten minutes of clicking and should take one command.

For whom: people who keep their tracks as files. Built on trackfold, so it
reads whatever trackfold reads.
""",
            },
        ),
        with_paths(
            "2026-05-06T20:02:00+00:00",
            "System design and ho overview",
            {
                "ho-process/kamae-2-routecut-system-design.md": """\
---
type: system-design
project: routecut
kamae: 2
status: decided
---

# routecut — System Design

| # | Decision |
|---|---|
| D1 | click for the command line; one subcommand per edit. |
| D2 | Every edit is a function from trackfold `Route` to `Route`; the command line only reads, calls, and writes. |
| D3 | Output format follows the output file's extension. `--format` overrides it. |
| D4 | Privacy zones live in a TOML file, never on the command line, so they never land in shell history. |
""",
                "ho-process/kamae-4-routecut-ho-overview.md": """\
---
type: ho-overview
project: routecut
kamae: 4
status: living
---

# routecut — Ho Overview

## Phase 1 — The everyday edits

### ho-01 — trim and split
**Status:** complete

### ho-02 — join

### ho-03 — Output formats

## Phase 2 — Safe to share

### ho-04 — Privacy zones

### ho-05 — Batch mode for a folder of tracks
""",
            },
        ),
        with_paths(
            "2026-05-11T19:45:00+00:00",
            "trim and split",
            {
                "README.md": ROUTECUT_README_FIRST,
                "LICENSE": MIT.format(year=2026),
                "pyproject.toml": ROUTECUT_PYPROJECT.format(version="0.1.0"),
                "src/routecut/__init__.py": '"""routecut."""\n',
                "src/routecut/cli.py": '"""The routecut command line."""\n',
                "metadata/description.md": """\
# routecut — description

A command-line tool that trims, splits, joins and masks GPS track files.

routecut does the four edits that otherwise send someone to a map editor:
cutting the start or end off a track, splitting it at a long pause, joining
tracks recorded on two devices, and removing every point inside a private
zone before a track is shared. It reads whatever trackfold reads and writes
GPX or FIT.
""",
            },
        ),
        with_paths(
            "2026-06-22T20:20:00+00:00",
            "join: merge tracks recorded on two devices",
            {"src/routecut/join.py": '"""Join two routes, ordered by time."""\n'},
        ),
        with_paths(
            "2026-08-19T18:30:00+00:00",
            "Write GPX or FIT by the output file's extension",
            {"src/routecut/output.py": '"""Choose the writer from the extension."""\n'},
        ),
        with_paths(
            "2026-08-21T07:40:00+00:00",
            "Close ho-02 and ho-03",
            {
                "ho-process/hos/ho-02-join.md": ho_closed(
                    RC,
                    "02",
                    "join",
                    RC_P1,
                    (4, 4),
                    """\
## Results

Closed 2026-06-22. Two tracks overlapping in time are joined at the first
point where they come within 20 m of each other; the later device's points
win after that.
""",
                ),
                "ho-process/hos/ho-03-output-formats.md": ho_closed(
                    RC,
                    "03",
                    "Output formats",
                    RC_P1,
                    (5, 5),
                    """\
## Results

Closed 2026-08-21. Every command writes GPX or FIT by the output file's
extension; `--format` overrides it. FIT output keeps laps; GPX output keeps
them as separate track segments.
""",
                ),
                "ho-process/hos/ho-04-privacy-zones.md": ho_document(
                    RC,
                    "04",
                    "Privacy zones",
                    "ready",
                    RC_P2,
                    """\
## Deliver

1. `routecut mask` drops every point within a circle: a centre and a radius.
2. Zones are named in `~/.config/routecut/zones.toml`; `--zone home` uses one.
3. The first and last 300 m can be dropped as well, for tracks that start at
   an address with no zone yet.
""",
                ),
                "ho-process/kamae-6-routecut-state-memory.md": state_memory(
                    RC,
                    "2026-08-21. ho-03, output formats: every command writes GPX or FIT, chosen "
                    "by the output file's extension; `--format` overrides it.",
                    "ho-04: privacy zones. `routecut mask` drops every point inside a circle "
                    "before export, and the zones live in a small TOML file so they never end up "
                    "in shell history.",
                    "none",
                    "`dev`",
                ),
            },
        ),
        with_paths(
            "2026-09-30T20:55:00+00:00",
            "mask: drop points inside a circle",
            {"src/routecut/mask.py": '"""Drop points inside a privacy zone."""\n'},
        ),
        with_paths(
            "2026-10-27T21:15:00+00:00",
            "mask: named zones from zones.toml",
            {
                "src/routecut/zones.py": '"""Read named zones from zones.toml."""\n',
                "README.md": ROUTECUT_README,
            },
        ),
        with_paths(
            "2026-11-14T19:30:00+00:00",
            "Release 0.4.0",
            {
                "pyproject.toml": ROUTECUT_PYPROJECT.format(version="0.4.0"),
                "CHANGELOG.md": "# Changelog\n\n## 0.4.0\n\n- `mask` and named privacy zones.\n",
            },
        ),
    ),
)


# ── coop-pantry: the small web app; blocked ──────────────────────────────────

CP = "coop-pantry"
CP_P1 = "Phase 1 — The list on the cupboard door"
CP_P2 = "Phase 2 — Members"

COOP_PANTRY = DemoProject(
    "coop-pantry",
    (
        with_paths(
            "2026-07-15T21:30:00+00:00",
            "Seed, after the July members' meeting",
            {
                "ho-process/kamae-1-coop-pantry-seed.md": """\
---
type: seed
project: coop-pantry
kamae: 1
status: sealed
---

# Co-op Pantry — Seed

## What is broken

The food co-op's shared pantry is a cupboard at the community centre with a
paper list taped to its door. Nobody can see the list from home, so people
bring a fourth bag of rice and no tins of tomatoes, and the Thursday
collection rota lives in three group chats.

## For whom

The forty-odd members who stock and collect, and the two volunteers who
order in bulk. Most use a phone. Several do not want another account.

## What done looks like

The list on the cupboard door, online: what is on the shelf, what is low,
who is collecting this Thursday. Updated from a phone in front of the shelf.
""",
            },
        ),
        with_paths(
            "2026-07-20T20:05:00+00:00",
            "System design and ho overview",
            {
                "ho-process/kamae-2-coop-pantry-system-design.md": """\
---
type: system-design
project: coop-pantry
kamae: 2
status: decided
---

# Co-op Pantry — System Design

| # | Decision |
|---|---|
| D1 | FastAPI, Jinja2 and HTMX; one process, server-rendered pages that work on an old phone. |
| D2 | SQLite in one file, backed up nightly. Forty members do not need a database server. |
| D3 | Reading the shelf needs no sign-in. Changing it does. |
| D4 | How members sign in is the board's decision, not mine: it decides where their details live. Open until they rule. |
""",
                "ho-process/kamae-4-coop-pantry-ho-overview.md": """\
---
type: ho-overview
project: coop-pantry
kamae: 4
status: living
---

# Co-op Pantry — Ho Overview

## Phase 1 — The list on the cupboard door

### ho-01 — Shelf list and item pages
**Status:** complete

### ho-02 — Low-stock flags and the Thursday rota
**Status:** complete

### ho-03 — Demo with invented data

## Phase 2 — Members

### ho-04 — Sign-in

### ho-05 — Photos of the shelf from a phone

### ho-06 — Bulk-order list for the volunteers
""",
            },
        ),
        with_paths(
            "2026-08-02T19:50:00+00:00",
            "Shelf list and item pages",
            {
                "README.md": """\
# Co-op Pantry — the shared shelf, online

The food co-op's shared pantry lives in a cupboard at the community centre.
This app is the list on the cupboard door, online: what is on the shelf,
what is running low, and who is collecting on Thursday.

A live demo with invented data runs at [pantry-demo.example.net](https://pantry-demo.example.net/).

## Run it

    uv sync
    uv run pantry serve --reload

FastAPI, Jinja2 and HTMX over one SQLite file. Pages are rendered on the
server and work on an old phone.
""",
                "LICENSE": MIT.format(year=2026),
                "pyproject.toml": """\
[project]
name = "coop-pantry"
version = "0.3.0"
requires-python = ">=3.12"
dependencies = [
    "fastapi>=0.115",
    "jinja2>=3.1",
    "uvicorn>=0.30",
    "python-multipart>=0.0.9",
]
""",
                "src/pantry/app.py": '"""The app: shelf, items, rota."""\n',
                "metadata/description.md": """\
# coop-pantry — description

A small web app that puts a food co-op's shared pantry list online.

Members see what is on the shelf, what is running low and who is collecting
on Thursday, from a phone, without signing in. Changing the shelf needs a
sign-in. The app is FastAPI and HTMX over a single SQLite file, sized for a
co-op of forty members and a volunteer who maintains it.
""",
            },
        ),
        with_paths(
            "2026-09-14T20:10:00+00:00",
            "Low-stock flags and the Thursday rota",
            {
                "src/pantry/rota.py": '"""The Thursday collection rota."""\n',
                "ho-process/hos/ho-01-shelf-list.md": ho_closed(
                    CP,
                    "01",
                    "Shelf list and item pages",
                    CP_P1,
                    (3, 3),
                    """\
## Results

Closed 2026-08-02. One page lists the shelf by category; each item has a page
with its count and the date it was last changed.
""",
                ),
            },
        ),
        with_paths(
            "2026-10-19T19:25:00+00:00",
            "Demo deployment with invented data, rebuilt nightly",
            {
                "deploy/demo-data.sql": "-- Invented shelf and members for the demo.\n",
            },
        ),
        with_paths(
            "2026-11-06T21:00:00+00:00",
            "Sign-in: both designs sketched behind a flag",
            {"src/pantry/signin.py": '"""Sign-in: magic link or volunteer PIN."""\n'},
        ),
        with_paths(
            "2026-11-09T10:20:00+00:00",
            "State memory: ho-04 waits on the board",
            {
                "ho-process/hos/ho-03-demo.md": ho_closed(
                    CP,
                    "03",
                    "Demo with invented data",
                    CP_P1,
                    (5, 5),
                    """\
## Results

Closed 2026-10-19. The demo runs with an invented shelf and invented members,
and is wiped and rebuilt every night, so nobody's real details are ever in it.
""",
                ),
                "ho-process/hos/ho-04-sign-in.md": ho_document(
                    CP,
                    "04",
                    "Sign-in",
                    "in-progress",
                    CP_P2,
                    """\
Two designs, both sketched behind `PANTRY_SIGNIN`:

1. **Magic links by email.** Each member has their own sign-in. Needs their
   email addresses stored on the hosted database.
2. **A shared volunteer PIN.** No member details stored at all; anyone who
   knows this week's PIN can change the shelf.

The board chooses. The other branch is deleted.
""",
                ),
                "ho-process/kamae-6-coop-pantry-state-memory.md": state_memory(
                    CP,
                    "2026-11-09. ho-03 closed: the demo runs with invented data, rebuilt nightly. "
                    "ho-04 started: sign-in is sketched both ways behind a flag, magic links by "
                    "email and a shared volunteer PIN.",
                    "Once the board has answered, finish ho-04 with the chosen sign-in and delete "
                    "the other. Meanwhile ho-05, shelf photos from a phone, can go ahead: it "
                    "stores no member data.",
                    "BLOCKED: the co-op board decides on 3 December whether members' email "
                    "addresses may be kept on a hosted database. Sign-in (ho-04) cannot be "
                    "finished until then.",
                    "`dev`",
                ),
            },
        ),
    ),
)


# ── birdtally: still only a seed ─────────────────────────────────────────────

BT = "birdtally"

BIRDTALLY = DemoProject(
    "birdtally",
    (
        with_paths(
            "2026-10-30T20:45:00+00:00",
            "Seed: what the paper sheets get wrong",
            {
                "README.md": """\
# Birdtally — tally sheets for volunteer bird counts

Nothing to install yet. This is the seed of an app for the county bird
club's winter counts: a tally sheet on a phone that works with no signal,
follows the walked route, and hands the totals to the club's recorder as a
spreadsheet.

The planning lives in `ho-process/`.
""",
                "LICENSE": MIT.format(year=2026),
                "package.json": '{\n  "name": "birdtally",\n  "version": "0.0.0",\n'
                '  "private": true\n}\n',
                "metadata/description.md": """\
# birdtally — description

An offline tally sheet for volunteer bird counts, still at the seed stage.

Volunteers on the county bird club's winter counts tally sightings on paper,
section by section along a walked route, and the recorder retypes every
sheet. Birdtally would keep the tally on a phone with no signal needed, tie
each sighting to its stretch of path, and export one spreadsheet.
""",
                "ho-process/kamae-1-birdtally-seed.md": """\
---
type: seed
project: birdtally
kamae: 1
status: draft
---

# Birdtally — Seed

## What is broken

On a winter count, each volunteer walks a fixed route in sections and keeps a
tally on a paper sheet. The tallying is fine. What goes wrong is everything
after: sheets come back wet, sightings are not tied to the section they were
made in, and the recorder spends two evenings retyping forty sheets.

## For whom

The club's thirty or so volunteers, many over seventy, and its one recorder.
Signal on most routes is poor or absent.

## What done looks like

A volunteer taps species against the section they are walking; at the end
the recorder gets one spreadsheet, sections and counts, nothing retyped.

## Not decided

Phone app or a printed sheet that a phone photographs. Whether anything
syncs, or counts leave only as a file.
""",
            },
        ),
        with_paths(
            "2026-11-04T19:30:00+00:00",
            "Notes from the October count",
            {
                "ho-process/birdtally-notes.md": """\
# Notes, October count

- Recorder: the sheets that cause trouble are the ones where a section
  boundary was crossed mid-tally.
- Two volunteers would use a phone app; most would not give up the clipboard.
- Gloves. Whatever it is must work in gloves.
""",
            },
        ),
        with_paths(
            "2026-11-19T21:20:00+00:00",
            "Seed revised with the recorder; state memory",
            {
                "ho-process/kamae-6-birdtally-state-memory.md": state_memory(
                    BT,
                    "2026-11-19. Read the seed through with the club's recorder: the sheet's real "
                    "problem is not tallying but tying each sighting to its stretch of path.",
                    "Write the system design. Two decisions first: a phone app or a printed sheet "
                    "that a phone photographs, and whether counts sync at all or leave only as a "
                    "CSV the recorder imports.",
                    "Walk a survey with the club before designing the sheet; the next one is "
                    "6 December.",
                    "`kamae`",
                ),
            },
        ),
    ),
)


# ── tillroll: shipped and in production ──────────────────────────────────────

TR = "tillroll"
TR_P1 = "Phase 1 — Import and match"
TR_P2 = "Phase 2 — Every night, unattended"

TILLROLL_PYPROJECT = """\
[project]
name = "tillroll"
version = "{version}"
description = "Nightly reconciliation of bank exports against receipts"
requires-python = ">=3.11"
license = {{ text = "ISC" }}
dependencies = [
    "click>=8.1",
    "pdfplumber>=0.11",
    "rapidfuzz>=3.9",
]

[project.scripts]
tillroll = "tillroll.cli:main"
"""

TILLROLL = DemoProject(
    "tillroll",
    (
        with_paths(
            "2025-09-08T20:00:00+00:00",
            "Seed",
            {
                "ho-process/kamae-1-tillroll-seed.md": """\
---
type: seed
project: tillroll
kamae: 1
status: sealed
---

# Tillroll — Seed

Once a month I sit with two bank exports and a shoebox of receipts and try to
work out what each charge was. Twice this year a charge came through twice
and I noticed weeks later. The checking is mechanical; only the odd ones need
me.

What done looks like: every morning, one short report. What matched, what
did not, and anything that looks like a duplicate.
""",
            },
        ),
        with_paths(
            "2025-09-14T10:00:00+00:00",
            "System design and ho overview",
            {
                "ho-process/kamae-2-tillroll-system-design.md": """\
---
type: system-design
project: tillroll
kamae: 2
status: decided
---

# Tillroll — System Design

| # | Decision |
|---|---|
| D1 | The ledger is plain text, one line per transaction, so it diffs and greps. |
| D2 | Receipts are photographed into one folder; text is read from PDFs and images, never typed. |
| D3 | A match is amount within a cent and date within four days, then the payee by fuzzy match. |
| D4 | Runs nightly under a systemd timer on the home server. No network service. |
""",
                "ho-process/kamae-4-tillroll-ho-overview.md": """\
---
type: ho-overview
project: tillroll
kamae: 4
status: living
---

# Tillroll — Ho Overview

## Phase 1 — Import and match

### ho-01 — Import both banks' CSV exports
**Status:** complete

### ho-02 — Read receipts from PDFs and photos
**Status:** complete

### ho-03 — Match by amount, date and payee
**Status:** complete

### ho-04 — The morning report
**Status:** complete

## Phase 2 — Every night, unattended

### ho-05 — Nightly run under a timer
**Status:** complete

### ho-06 — Monthly summary
**Status:** complete

### ho-07 — Categories from past matches

### ho-08 — Duplicate charges

### ho-09 — The new bank's export format
""",
            },
        ),
        with_paths(
            "2025-10-05T19:20:00+00:00",
            "Import CSV exports from both banks",
            {
                "README.md": """\
# Tillroll — nightly reconciliation of bank exports against receipts

Tillroll reads the CSV exports from two bank accounts, matches each line
against receipts photographed into a folder, and keeps a plain-text ledger.
Every morning there is one short report: what matched, what did not, and
anything that looks like a duplicate charge.

It has run every night on a small home server since February.

## Run

    tillroll run --config ~/.config/tillroll/tillroll.toml
    tillroll report --month 2026-10
""",
                "LICENSE": ISC.format(year=2025),
                "pyproject.toml": TILLROLL_PYPROJECT.format(version="0.1.0"),
                "src/tillroll/importers.py": '"""Bank CSV importers."""\n',
                "metadata/description.md": """\
# tillroll — description

A nightly job that reconciles a household's bank exports against photographed receipts.

Tillroll imports CSV exports from two banks into a plain-text ledger, reads
amounts and payees from receipt photos and PDFs, and matches the two by
amount, date and payee. Each morning it writes a short report of what
matched, what did not, and charges that look duplicated. It runs unattended
on a home server.
""",
            },
        ),
        with_paths(
            "2026-01-18T16:40:00+00:00",
            "Match receipts by amount, date window and payee",
            {"src/tillroll/match.py": '"""Match ledger lines to receipts."""\n'},
        ),
        with_paths(
            "2026-02-27T20:30:00+00:00",
            "1.0.0: nightly run under a systemd timer",
            {
                "pyproject.toml": TILLROLL_PYPROJECT.format(version="1.0.0"),
                "deploy/tillroll.timer": "[Timer]\nOnCalendar=*-*-* 03:30\n",
            },
        ),
        with_paths(
            "2026-06-11T19:10:00+00:00",
            "Categories learned from past matches",
            {
                "src/tillroll/categories.py": '"""Categories from past matches."""\n',
            },
        ),
        with_paths(
            "2026-09-21T18:50:00+00:00",
            "Flag duplicate charges",
            {"src/tillroll/duplicates.py": '"""Same payee, same amount, within three days."""\n'},
        ),
        with_paths(
            "2026-10-02T21:35:00+00:00",
            "1.4.1: tolerate a missing receipts folder",
            {"pyproject.toml": TILLROLL_PYPROJECT.format(version="1.4.1")},
        ),
        with_paths(
            "2026-10-03T08:05:00+00:00",
            "Close ho-08",
            {
                "ho-process/hos/ho-07-categories.md": ho_closed(
                    TR,
                    "07",
                    "Categories from past matches",
                    TR_P2,
                    (6, 6),
                    """\
## Results

Closed 2026-06-11. A payee seen three times with the same category keeps it;
the report lists new payees for a category to be chosen by hand.
""",
                ),
                "ho-process/hos/ho-08-duplicate-charges.md": ho_closed(
                    TR,
                    "08",
                    "Duplicate charges",
                    TR_P2,
                    (7, 8),
                    """\
## Results

Closed 2026-10-03. The report flags two charges of the same amount to the
same payee within three days. Released in 1.4.1, with the fix for a receipts
folder that is missing after a reboot.
""",
                ),
                "ho-process/hos/ho-09-new-bank-format.md": ho_document(
                    TR,
                    "09",
                    "The new bank's export format",
                    "draft",
                    TR_P2,
                    """\
The new account's CSV quotes amounts with a thousands separator and puts the
sign in its own column. The old account closes on 31 January; both importers
run side by side until then.
""",
                ),
                "ho-process/kamae-6-tillroll-state-memory.md": state_memory(
                    TR,
                    "2026-10-03. ho-08, duplicate charges: the report flags two charges of the "
                    "same amount to the same payee within three days. Released as 1.4.1, with the "
                    "fix for a missing receipts folder.",
                    "ho-09: read the new bank's CSV export before the old account closes on "
                    "31 January. It quotes amounts with a thousands separator and puts the sign "
                    "in its own column.",
                    "The nightly run missed 14 October when the server rebooted for updates; add "
                    "a catch-up run at start before trusting October's report.",
                    "`production` — 1.4.1, running nightly since February.",
                ),
            },
        ),
    ),
)


PROJECTS: tuple[DemoProject, ...] = (
    TRACKFOLD,
    TRACKFOLD_DOCS,
    ROUTECUT,
    COOP_PANTRY,
    BIRDTALLY,
    TILLROLL,
)
