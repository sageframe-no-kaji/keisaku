"""The three projections over one invented body of work, and the privacy
boundary of the one that leaves the machine.

The body exercises every tag level: types, themes, three doors (two used by
public projects, one only by a private one) with a featured project, a family
with a lead, a member and an attached project, a second family only private
projects use, and a companion. Around them sit everything the feed must
never show: hot state in every Kamae 6 with planted text, a `BLOCKED:`
holdup, an authored headline, `usage`, operational edges, a private project,
an unjudged project, a read-only project with a planted state file, a
companion with a hand-planted `visibility: public`, and a remote that names a
private host. Two public projects keep their state-summary block in a file
the cold harvesters also read for public fields: one in its description, one
in its README.

The boundary is tested twice. Once here over the files on disk: the
serialised `public.json` is searched for every planted string as well as
checked key by key. Once driven by the classification itself: for every
field the face map calls private, a record carrying a sentinel in that field
goes through composition and the feed, and the sentinel must not appear. A
private field added later is covered without editing either test.
"""

import json
import types
from datetime import date
from enum import Enum
from pathlib import Path
from typing import Any, Literal, Union, get_args, get_origin

import pytest
from pydantic import BaseModel

from conftest import git, make_project
from keisaku.aggregate import DriftReport, assemble
from keisaku.editorial import write_editorial
from keisaku.emit import emit_projections
from keisaku.manifest import FamilyEntry, KeisakuManifest, load_manifest, projections_dir
from keisaku.models import Face, WorkRecord, face_map, field_key, is_public
from keisaku.projection import public_envelope
from keisaku.refresh import refresh_all
from test_overlay import write_k6

TODAY = date(2026, 12, 1)

MANIFEST = """\
version: 1
projects:
  - path: lantern
  # wick keeps its block in its description, lantern-viewer in its README:
  # the files the cold harvesters read for public fields.
  - path: wick
    contract_path: metadata/description.md
  - path: lantern-viewer
    contract_path: README.md
  - path: lantern-site
    companion_of: lantern
    role: sales
  - path: cinder
  - path: smudge
  - path: wick-vendored
    read_only: true
labels:
  door: Section
  family: Range
  lead: Keeper
types:
  instrument: Instrument
  tool: Tool
themes:
  light:
    label: Light
    description: Making things visible.
  craft:
    label: Craft
doors:
  - id: making
    number: 1
    name: Making
    intro: Things made by hand.
  - id: seeing
    number: 2
    name: Seeing
  - id: back-room
    number: 3
    name: Back Room
families:
  - id: lamps
    name: The Lamps
    closeness: bonded
    lead: lantern
    members: [lantern, wick]
    attached: [lantern-viewer]
  - id: kiln
    name: The Kiln
    members: [cinder, smudge]
"""

# Every project's Kamae 6 carries text found nowhere else; the feed may show
# none of it. `-zq` is the mark the sweep searches for.
HOT = ("completed", "next", "holdup", "link")


def _hot(name: str, part: str) -> str:
    return f"hot-{name}-{part}-zq"


PLANTED_PRIVATE = (
    "private-headline-zq",
    "private-edge-note-zq",
    "cinder-hero-zq",
    "smudge-hero-zq",
    "vendored-hero-zq",
    "companion-hero-zq",
    "git.internal.lan",
)

PROJECTS = (
    "lantern",
    "wick",
    "lantern-viewer",
    "lantern-site",
    "cinder",
    "smudge",
    "wick-vendored",
)


def _plant(root: Path, **fields: Any) -> None:
    """Write fields straight into a state file's one record, the way a hand
    edit would, past every check the editorial path makes."""
    path = root / ".keisaku.json"
    envelope = json.loads(path.read_text("utf-8"))
    envelope["works"][0].update(fields)
    path.write_text(json.dumps(envelope, indent=2) + "\n", "utf-8")


def _block(name: str) -> str:
    """A project's block as its Kamae 6 would hold it, every value planted."""
    return (
        "**STATE-SUMMARY**\n"
        f"- **COMPLETED** — {_hot(name, 'completed')}\n"
        f"- **NEXT** — {_hot(name, 'next')} at [live demo](https://{_hot(name, 'link')}.example)\n"
        f"- **ACTION ITEMS / BLOCKS** — {_hot(name, 'holdup')}\n"
        "- **PROJECT LIFECYCLE** — dev\n"
    )


# Public prose kept in the same files as a block, which the feed does carry.
WICK_DESCRIPTION = "A wick that trims itself."
VIEWER_LINK = "https://viewer.example"


@pytest.fixture
def body(tmp_path: Path) -> Path:
    for name in PROJECTS:
        root = make_project(tmp_path, name)
        holdup = _hot(name, "holdup")
        write_k6(
            root,
            completed=_hot(name, "completed"),
            next_text=_hot(name, "next"),
            holdup=f"BLOCKED: {holdup}" if name == "lantern" else holdup,
            stage="production" if name == "lantern" else "dev",
        )
    # The two blocks that live in cold sources. Their Kamae 6 files are not
    # read (a declared contract_path is authoritative), so they hold nothing.
    for name in ("wick", "lantern-viewer"):
        write_k6(tmp_path / name)
    (tmp_path / "wick" / "metadata").mkdir()
    (tmp_path / "wick" / "metadata" / "description.md").write_text(
        f"{WICK_DESCRIPTION}\n\n{_block('wick')}", "utf-8"
    )
    (tmp_path / "lantern-viewer" / "README.md").write_text(
        f"# Lantern-Viewer\n\n{_block('lantern-viewer')}\nLive demo: [viewer]({VIEWER_LINK})\n",
        "utf-8",
    )
    git(tmp_path / "wick", "remote", "set-url", "origin", "git@git.internal.lan:team/wick.git")
    # The companion's own live link, which its parent carries in every projection.
    (tmp_path / "lantern-site" / "README.md").write_text(
        "# Lantern-Site\n\nLive demo: [shop](https://companion.example)\n", "utf-8"
    )
    path = tmp_path / "keisaku.yaml"
    path.write_text(MANIFEST, encoding="utf-8")
    manifest = load_manifest(path)
    refresh_all(manifest)

    def judge(work_id: str, **fields: Any) -> None:
        for field, value in fields.items():
            write_editorial(manifest, work_id, field, value)

    judge(
        "lantern",
        visibility="public",
        door="making",
        featured=True,
        types=["instrument"],
        themes=["light", "craft"],
        importance=9,
        usage="me",
        headline="private-headline-zq",
        extra={"palette": "amber", "order": [3, 1, 2], "nested": {"deep": True, "none": None}},
        relationships=[
            {"target": "wick", "type": "paired_with"},
            {"target": "cinder", "type": "descends_from"},
            {"target": "wick", "type": "documents", "articulated_in": "cinder"},
            {
                "target": "wick",
                "type": "part_of",
                "edge_class": "operational",
                "note": "private-edge-note-zq",
            },
        ],
    )
    judge("wick", visibility="public", door="seeing", types=["tool"], usage="others")
    judge("lantern-viewer", visibility="public", door="seeing", prominent=False)
    judge("cinder", visibility="private", door="back-room", hero="cinder-hero-zq")
    judge("smudge", hero="smudge-hero-zq")  # unjudged visibility: private
    _plant(tmp_path / "lantern-site", visibility="public", hero="companion-hero-zq")
    (tmp_path / "wick-vendored" / ".keisaku.json").write_text(
        json.dumps(
            {
                "keisaku": 1,
                "works": [
                    {
                        "id": "wick-vendored",
                        "name": "Vendored",
                        "visibility": "public",
                        "hero": "vendored-hero-zq",
                    }
                ],
            }
        ),
        "utf-8",
    )
    return path


def _emit(path: Path) -> dict[str, dict[str, Any]]:
    out = projections_dir(path)
    emit_projections(load_manifest(path), out, TODAY)
    return {
        name: json.loads((out / f"{name}.json").read_text("utf-8"))
        for name in ("full", "status", "public")
    }


# ── full.json ────────────────────────────────────────────────────────────────


def test_the_full_projection_carries_every_level_as_expected(body: Path) -> None:
    full = _emit(body)["full"]
    works = {work["id"]: work for work in full["works"]}
    assert list(works) == [
        "lantern",
        "wick",
        "lantern-viewer",
        "lantern-site",
        "cinder",
        "smudge",
        "wick-vendored",
    ]
    lantern = works["lantern"]
    assert (lantern["family"], lantern["family_role"]) == ("lamps", "lead")
    assert (lantern["door"], lantern["featured"]) == ("making", True)
    assert (lantern["types"], lantern["themes"]) == (["instrument"], ["light", "craft"])
    assert (lantern["status_bucket"], lantern["blocked"], lantern["in_production"]) == (
        "production",
        True,
        True,
    )
    assert lantern["state"]["holdup"] == "BLOCKED: " + _hot("lantern", "holdup")  # private, kept
    assert lantern["headline"] == "private-headline-zq"
    assert lantern["links"] == [
        {"label": "Lantern-Site", "url": "https://companion.example", "role": "sales"}
    ]
    assert (works["wick"]["family_role"], works["lantern-viewer"]["family_role"]) == (
        "member",
        "attached",
    )
    assert works["wick"]["repo"] == "git@git.internal.lan:team/wick.git"  # private: kept here
    site = works["lantern-site"]
    assert (site["companion_of"], site["companion_role"]) == ("lantern", "sales")
    assert (site["door"], site["types"], site["themes"]) == (
        "making",
        ["instrument"],
        ["light", "craft"],
    )
    assert works["wick-vendored"]["name"] == "Wick-Vendored"  # derived, the planted file ignored
    assert "visibility" not in works["wick-vendored"]
    assert full["labels"] == {"door": "Section", "family": "Range", "lead": "Keeper"}
    assert full["types"] == {"instrument": "Instrument", "tool": "Tool"}
    assert [door["id"] for door in full["doors"]] == ["making", "seeing", "back-room"]
    assert [family["id"] for family in full["families"]] == ["lamps", "kiln"]
    edges = {(e["source"], e["target"], e["type"], e["inferred"]) for e in full["edges"]}
    assert edges == {
        ("lantern", "wick", "paired_with", False),
        ("wick", "lantern", "paired_with", True),
        ("lantern", "cinder", "descends_from", False),
        ("lantern", "wick", "documents", False),
        ("lantern", "wick", "part_of", False),
        ("lantern-site", "lantern", "companion_of", False),
        ("lantern", "lantern-site", "has_companion", True),
    }
    assert full["drift"]["graph"] == [
        "companion-visibility: lantern-site (authored visibility: public ignored)",
        "edge-to-private: lantern -> cinder (descends_from)",
        "articulated-in-private: lantern -> cinder",
    ]
    assert full["drift"]["levels"] == []


# ── public.json: the boundary over the files on disk ─────────────────────────


def test_the_feed_holds_only_public_projects_and_public_fields(body: Path) -> None:
    public = _emit(body)["public"]
    assert [work["id"] for work in public["works"]] == ["lantern", "wick", "lantern-viewer"]
    private_keys = {field_key(n) for n, face in face_map().items() if face is Face.PRIVATE}
    for work in public["works"]:
        assert not private_keys & set(work), work["id"]
        for edge in work.get("relationships", []):
            assert set(edge) <= {"target", "type", "strength", "articulated_in", "note"}
            assert edge["target"] in {"lantern", "wick", "lantern-viewer"}
    lantern = public["works"][0]
    assert lantern["relationships"] == [
        {"target": "wick", "type": "paired_with"},
        {"target": "wick", "type": "documents", "strength": 1},
    ]
    assert lantern["links"] == [
        {"label": "Lantern-Site", "url": "https://companion.example", "role": "sales"}
    ]
    assert "repo" not in public["works"][1]  # the private host's remote stays private
    assert public["works"][2]["prominent"] is False
    # Public prose that shares a file with a block still crosses.
    assert public["works"][1]["short_description"] == WICK_DESCRIPTION
    assert public["works"][2]["links"] == [{"label": "viewer", "url": VIEWER_LINK}]


def test_the_feed_envelope_lists_only_what_its_works_use(body: Path) -> None:
    public = _emit(body)["public"]
    assert list(public) == [
        "keisaku",
        "generated_at",
        "labels",
        "types",
        "themes",
        "doors",
        "families",
        "works",
    ]
    assert [door["id"] for door in public["doors"]] == ["making", "seeing"]
    assert public["families"] == [
        {"id": "lamps", "name": "The Lamps", "closeness": "bonded", "lead": "lantern"}
    ]
    assert public["labels"] == {"door": "Section", "family": "Range", "lead": "Keeper"}
    assert public["themes"]["light"] == {"label": "Light", "description": "Making things visible."}


def test_nothing_private_appears_anywhere_in_the_serialised_feed(body: Path) -> None:
    _emit(body)
    text = (projections_dir(body) / "public.json").read_text("utf-8")
    hot = [_hot(name, part) for name in PROJECTS for part in HOT]
    for planted in (*hot, *PLANTED_PRIVATE):
        assert planted not in text, planted
    assert "zq" not in text  # every planted private string carries the mark
    for word in (
        "BLOCKED",
        "cinder",
        "Cinder",
        "smudge",
        "vendored",
        "Kiln",
        "back-room",
        "Back Room",
        '"usage"',
        '"visibility"',
        '"state"',
        '"headline"',
        '"blocked"',
        '"companion_of"',
        '"_keisaku"',
        '"edge_class"',
        '"edges"',
        '"drift"',
        "operational",
        "part_of",
        str(body.parent),  # no local path
    ):
        assert word not in text, word


def test_the_private_projections_still_carry_what_the_feed_withholds(body: Path) -> None:
    # The control for the sweep above: the planted strings are really there,
    # in the projections that stay home.
    _emit(body)
    out = projections_dir(body)
    full = (out / "full.json").read_text("utf-8")
    status = (out / "status.json").read_text("utf-8")
    for planted in (_hot("lantern", "next"), "private-headline-zq", "git.internal.lan"):
        assert planted in full
    # The blocks kept in a description and a README were parsed from there.
    works = {work["id"]: work for work in json.loads(full)["works"]}
    for name in ("wick", "lantern-viewer"):
        assert works[name]["state"]["last"] == _hot(name, "completed")
        assert _hot(name, "link") in works[name]["state"]["next"]
    assert _hot("lantern", "holdup") in status and "cinder" in status


def test_extra_reaches_the_feed_as_written(body: Path) -> None:
    public = _emit(body)["public"]
    assert public["works"][0]["extra"] == {
        "palette": "amber",
        "order": [3, 1, 2],
        "nested": {"deep": True, "none": None},
    }


def test_the_status_projection_rows_every_project(body: Path) -> None:
    status = _emit(body)["status"]
    rows = {row["id"]: row for row in status["works"]}
    assert list(rows) == list(PROJECTS)
    assert rows["lantern"]["blocked"] is True and rows["lantern"]["family_name"] == "The Lamps"
    assert [rows[p]["visibility"] for p in PROJECTS] == [
        "public",
        "public",
        "public",
        "private",
        "private",
        "private",
        "private",
    ]


# ── the boundary, driven by the classification, through composition ─────────


def _slot(annotation: Any, sentinel: str) -> Any:
    """A valid value for `annotation` that carries `sentinel` as free text,
    or None when the type has no free-text slot (a closed vocabulary, a
    boolean, a number). Raises on a type it does not know, so a new kind of
    private field cannot pass this test unexamined."""
    origin = get_origin(annotation)
    args = get_args(annotation)
    if annotation is str or annotation is Any:
        return sentinel
    if origin in (Union, types.UnionType):
        for arg in args:
            if arg is not type(None):
                value = _slot(arg, sentinel)
                if value is not None:
                    return value
        return None
    if origin is list:
        item = _slot(args[0], sentinel)
        return None if item is None else [item]
    if origin is dict:
        item = _slot(args[1], sentinel)
        return None if item is None else {sentinel: item}
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        values: dict[str, Any] = {}
        for name, info in annotation.model_fields.items():
            value = _slot(info.annotation, f"{sentinel}-{name}")
            if value is not None:
                values[name] = value
            elif info.is_required():
                return None
        return annotation.model_validate(values)
    if origin is Literal or (
        isinstance(annotation, type) and issubclass(annotation, Enum | bool | int)
    ):
        return None
    raise TypeError(f"no sentinel rule for {annotation!r}: teach _slot this type")


PRIVATE = sorted(name for name, face in face_map().items() if face is Face.PRIVATE)
WITH_SLOT = [name for name in PRIVATE if _slot(WorkRecord.model_fields[name].annotation, "s")]


def test_most_private_fields_can_carry_free_text() -> None:
    # The fields without a slot (closed vocabularies and booleans) are
    # covered by the key checks and by the unvalidated sweep in
    # test_projection.py; this floor keeps the sweep below meaningful.
    assert {"state", "headline", "provenance", "companion_of"} <= set(WITH_SLOT)


def _composed_feed(subject: WorkRecord) -> tuple[str, list[str]]:
    peer = WorkRecord(id="peer", name="Peer", visibility="public")
    manifest = KeisakuManifest(
        families=[FamilyEntry(id="pair", name="Pair", lead="subject", members=["subject", "peer"])]
    )
    agg = assemble(manifest, [(subject, "s"), (peer, "p")], DriftReport())
    envelope = public_envelope(agg)
    return json.dumps(envelope, ensure_ascii=False), [w["id"] for w in envelope["works"]]


def _public_subject() -> WorkRecord:
    return WorkRecord.model_validate(
        {
            "id": "subject",
            "name": "Subject",
            "visibility": "public",
            "hero": "a public line",
            "links": [{"label": "Home", "url": "https://subject.example"}],
            "relationships": [{"target": "peer", "type": "paired_with"}],
            "usage": "others",
        }
    )


@pytest.mark.parametrize("field_name", WITH_SLOT)
def test_a_sentinel_in_a_private_field_never_survives_composition(field_name: str) -> None:
    sentinel = f"sentinel-{field_name}-zq"
    subject = _public_subject()
    value = _slot(WorkRecord.model_fields[field_name].annotation, sentinel)
    setattr(subject, field_name, value)
    text, ids = _composed_feed(subject)
    assert sentinel not in text
    assert ("subject" in ids) is is_public(subject)


@pytest.mark.parametrize("field_name", PRIVATE)
def test_no_private_key_survives_composition(field_name: str) -> None:
    _, ids = _composed_feed(_public_subject())
    assert "subject" in ids
    envelope = public_envelope(
        assemble(KeisakuManifest(), [(_public_subject(), "s")], DriftReport())
    )
    for work in envelope["works"]:
        assert field_key(field_name) not in work


def test_the_composed_sweep_can_see_a_planted_string() -> None:
    subject = _public_subject()
    subject.hero = "sentinel-hero-zq"
    text, _ = _composed_feed(subject)
    assert "sentinel-hero-zq" in text
