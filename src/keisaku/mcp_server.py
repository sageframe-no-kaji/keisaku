"""The agent face: `keisaku mcp`, an MCP server over stdio.

Six tools over the engine. Five read and one writes. The reads serve current
truth: each derives what it returns at call time and persists nothing. The
one writer, `set_editorial`, writes a judgment into a project's state file
through the editorial path, where the ownership map is the whole permission
model: derived fields refuse, judgment fields accept.

This face serves the private picture: hot state, provenance, operational
edges. It is for the agents of the person who runs it, on their own machine.
The public feed is a different artifact (`public.json`); nothing returned
here becomes public by being served.

The overview's rows are `status.json`'s rows, built by the same function
(`status_row`), so an agent's answer and the status projection read the same
fields.

The manifest is loaded on every tool call, not once at start: a server lives
as long as an agent session, the manifest is edited by hand between
sessions, and a manifest held in memory would be the only cache in a system
that keeps none.
"""

import re
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP

from keisaku import clock
from keisaku.aggregate import compose, families_dump
from keisaku.editorial import write_editorial
from keisaku.live import compose_focused, compose_live
from keisaku.manifest import KeisakuManifest, load_manifest, locate_manifest, no_manifest_message
from keisaku.models import dump_record
from keisaku.status_projection import StatusAggregate, family_names, needs_me_order, status_row

INSTRUCTIONS = (
    "警策 keisaku reports where each of the user's Ho System projects stands. It derives "
    "everything from the documents each project already keeps (its README, its git "
    "history, and the state-summary block in its Kamae 6), and every read is derived at "
    "the moment of the call, so what you read is current. "
    "overview() is every project, one row each, with the same fields as status.json. "
    "A row with companion_of set is a companion: a site that sells, demos or explains its "
    "parent, its role saying which. Mention it under its parent, never as a project of "
    "its own. "
    "needs_me() answers 'what needs me': the rows that are blocked, stale, or touched in "
    "the last 14 days, blocked first, then stale, then newest. "
    "work_state(work_id) is one project in full, in one call: its hot state, cold facts, "
    "judgments, edges, and status fields. Use it before working on a project. "
    "graph() is the relationship graph and drift() lists the sources that need attention. "
    "To answer 'what is the status of X' or 'what needs me', give one line per project: "
    "name — stage — headline, qualified by blocked, stale and age_days (for example "
    "'blocked', 'stale', '3 days'). Quote the raw next and holdup only when asked for "
    "detail. "
    "set_editorial writes judgment fields only (importance, hero, visibility, types, "
    "themes, door, relationships and the like). Fields keisaku derives refuse writes, "
    "because the next refresh owns them."
)

server = FastMCP("keisaku", instructions=INSTRUCTIONS)

# Set by `keisaku mcp`; None means the manifest is looked up at each call.
_manifest_override: Path | None = None


def configure(manifest_path: Path) -> None:
    """Point every tool at one manifest (the command line's `--manifest`)."""
    global _manifest_override
    _manifest_override = manifest_path


def _manifest() -> KeisakuManifest:
    path = _manifest_override or locate_manifest()
    if path is None:
        raise ValueError(no_manifest_message())
    return load_manifest(path)


def _mentions(item: str, work_id: str) -> bool:
    # Drift items are formatted strings with ids inside them. A bare `in`
    # would match one id inside a longer one (`lantern` inside
    # `lantern-site`), so the id must stand alone: no word character or
    # hyphen touching it on either side.
    return re.search(rf"(?<![\w-]){re.escape(work_id)}(?![\w-])", item) is not None


# How recently a project must have been touched to count as needing you.
NEEDS_ME_DAYS = 14

# The fields `work_state` carries under `status`: the row builder's views of
# the hot layer that the record itself does not hold, plus `headline` and
# `blocked`, so one sub-object answers.
WORK_STATUS_FIELDS = ("headline", "last_headline", "last_date", "blocked", "age_days", "stale")


def _rows(agg: StatusAggregate) -> list[dict[str, Any]]:
    today = clock.today()
    names = family_names(agg)
    return [status_row(record, today, names) for record in agg.members]


def _needs_me(row: dict[str, Any]) -> bool:
    age = row["age_days"]
    return (
        row["blocked"] is True or row["stale"] is True or (age is not None and age <= NEEDS_ME_DAYS)
    )


def _compose_live() -> StatusAggregate:
    return compose_live(_manifest())


@server.tool()
def overview() -> dict[str, Any]:
    """Every project at a glance: one row per manifest project, exactly a
    status.json row (id, name, stage, headline, last_headline, last_date,
    next, holdup, blocked, stale, age_days, and the rest), plus the families,
    the drift report, and counts. Derived fresh at call time.
    """
    agg = _compose_live()
    rows = _rows(agg)
    return {
        "works": rows,
        "families": families_dump(agg),
        "drift": agg.drift.dump(),
        "counts": {
            "records": len(agg.records),
            "works": len(rows),
            "edges": len(agg.edges),
            "drift": len(agg.drift.items()),
        },
        "generated_at": agg.generated_at,
    }


@server.tool()
def needs_me() -> dict[str, Any]:
    """What needs me: the overview's rows that are blocked, stale, or touched
    in the last 14 days, blocked first, then stale, then the newest as_of.
    The same rows as overview().
    """
    agg = _compose_live()
    rows = needs_me_order([row for row in _rows(agg) if _needs_me(row)])
    return {
        "works": rows,
        "count": len(rows),
        "window_days": NEEDS_ME_DAYS,
        "generated_at": agg.generated_at,
    }


@server.tool()
def work_state(work_id: str) -> dict[str, Any]:
    """One project's full current state in one call: the complete record (hot
    state, cold facts, judgments, provenance), its status fields (headline,
    last_headline, last_date, blocked, age_days, stale), its edges in both
    directions, and the drift items that name it. The call to make before
    working on a project.
    """
    agg = compose_focused(_manifest(), work_id)
    record = next((r for r in agg.records if r.id == work_id), None)
    if record is None:
        raise ValueError(f"unknown project id {work_id!r}; overview() lists every project")
    row = status_row(record, clock.today(), family_names(agg))
    return {
        "work": dump_record(record),
        "status": {name: row[name] for name in WORK_STATUS_FIELDS},
        "edges": [edge.dump() for edge in agg.edges if work_id in (edge.source, edge.target)],
        "drift": [item for item in agg.drift.items() if _mentions(item, work_id)],
    }


@server.tool()
def graph(work_id: str | None = None) -> dict[str, Any]:
    """The relationship graph: the edge list (the whole graph, or the edges
    touching one project), the families, and the graph's drift flags.
    Operational edges included: this is a private face.
    """
    # Read from the state files, deliberately: relationships are judgments,
    # so a state file carries a project's declared edges exactly as a fresh
    # derivation would, and the persisted read is current truth for edges.
    agg = compose(_manifest())
    edges = [
        edge.dump()
        for edge in agg.edges
        if work_id is None or work_id in (edge.source, edge.target)
    ]
    return {
        "edges": edges,
        "families": families_dump(agg),
        "graph_flags": agg.drift.graph,
    }


@server.tool()
def drift() -> dict[str, Any]:
    """The full drift report, derived fresh: sources that are missing or
    stale, malformed state-summary blocks, unknown tag ids, and problems in
    the graph. What needs attention.
    """
    agg = _compose_live()
    return {"count": len(agg.drift.items()), **agg.drift.dump()}


@server.tool()
def set_editorial(work_id: str, field: str, value: Any = None) -> dict[str, Any]:
    """Write one judgment (importance, hero, visibility, types, themes, door,
    relationships, and the like) into the project's state file, where it
    survives every refresh. Derived fields refuse writes: the refresh owns
    them. A null value or an empty list withdraws the judgment. Returns the
    project's work_state, the write included, under the id the project
    carries after the write: a write to `id` answers with the new id, and
    withdrawing an id judgment with the id it falls back to.
    """
    written = write_editorial(_manifest(), work_id, field, value)
    # The reply reads the project by the id the written record carries, not
    # the id the call named, which a write to `id` has just retired. The
    # SDK's tool decorator erases the wrapped signature to Callable[..., Any];
    # the annotation restores the known shape.
    payload: dict[str, Any] = work_state(written)
    return payload
