"""Companions at compose.

A companion is a site that sells, demos, or explains another project (or a
family). The manifest is the one home of the relation; compose stamps it,
draws its edges, and injects its link into the parent's `links` (a family
target's into the family's links). Nothing of it is persisted, and a
companion is never public. Fixture state files under tmp_path.
"""

import json
from pathlib import Path
from typing import Any

import pytest

from keisaku.aggregate import compose, full_envelope, inject_link, primary_url, url_key
from keisaku.manifest import FamilyEntry, KeisakuManifest, ProjectEntry
from keisaku.models import Link, WorkRecord, is_public


def _site(base: Path, work_id: str, *links: dict[str, Any], **extra: Any) -> Path:
    root = base / work_id
    root.mkdir(parents=True)
    work = {"id": work_id, "name": work_id.title(), **extra}
    if links:
        work["links"] = list(links)
    (root / ".keisaku.json").write_text(json.dumps({"keisaku": 1, "works": [work]}), "utf-8")
    return root


def _link(label: str, url: str, role: str | None = None) -> dict[str, Any]:
    return {"label": label, "url": url, **({"role": role} if role else {})}


@pytest.fixture
def body(tmp_path: Path) -> KeisakuManifest:
    """`app` has two companions that inject (one replacing its own link in
    place), one with no URL, one with a planted `visibility: public`;
    `about` explains the family `fam`; `lost`, `loop` and `self` point nowhere
    useful."""

    def entry(name: str, target: str | None = None, role: str | None = None) -> ProjectEntry:
        return ProjectEntry.model_validate(
            {"path": tmp_path / name, "companion_of": target, "role": role}
        )

    _site(
        tmp_path,
        "app",
        _link("Repo", "https://github.com/example/app"),
        _link("Product", "https://App.example/"),
        visibility="public",
    )
    _site(
        tmp_path,
        "site",
        _link("GitHub", "https://github.com/example/site"),
        _link("Home", "http://app.example"),
    )
    _site(
        tmp_path,
        "demo",
        _link("Elsewhere", "https://other.example"),
        _link("Live", "https://demo.example", "live"),
    )
    _site(tmp_path, "bare", _link("GitHub", "https://www.github.com/example/bare"))
    _site(tmp_path, "planted", _link("P", "https://p.example"), visibility="public")
    _site(tmp_path, "about", _link("About", "https://about.example", "informational"))
    _site(tmp_path, "lost", _link("L", "https://l.example"))
    _site(tmp_path, "loop", _link("Loop", "https://loop.example"))
    _site(tmp_path, "self", _link("Self", "https://self.example"))
    _site(tmp_path, "solo", visibility="public")
    return KeisakuManifest(
        projects=[
            entry("app"),
            entry("site", "app", "sales"),
            entry("demo", "app", "demo"),
            entry("bare", "app", "sales"),
            entry("planted", "app", "informational"),
            entry("about", "family:fam", "informational"),
            entry("lost", "ghost", "sales"),
            entry("loop", "site", "sales"),
            entry("self", "self", "demo"),
            entry("solo"),
        ],
        families=[
            FamilyEntry(id="fam", name="The Fam", closeness="suite", lead="app", members=["app"]),
            FamilyEntry(id="peers", name="Peers", members=["solo"]),
        ],
    )


COMPANIONS = {"site", "demo", "bare", "planted", "about", "lost", "loop", "self"}


def _by_id(records: list[WorkRecord]) -> dict[str, WorkRecord]:
    return {record.id: record for record in records}


def test_every_companion_is_stamped_and_none_is_public(body: KeisakuManifest) -> None:
    agg = compose(body)
    records = _by_id(agg.records)
    assert {r.id for r in agg.records if r.companion_of is not None} == COMPANIONS
    assert {r.id for r in agg.records if is_public(r)} == {"app", "solo"}
    assert {work["id"] for work in full_envelope(agg)["works"]} >= COMPANIONS
    assert (records["site"].companion_of, records["site"].companion_role) == ("app", "sales")
    assert records["about"].companion_of == "family:fam"
    assert records["app"].companion_of is None


def test_a_planted_public_visibility_is_ignored_and_flagged(body: KeisakuManifest) -> None:
    agg = compose(body)
    assert "companion-visibility: planted (authored visibility: public ignored)" in agg.drift.graph
    assert not is_public(_by_id(agg.records)["planted"])


def test_a_project_target_draws_one_edge_and_its_mirror_a_family_none(
    body: KeisakuManifest,
) -> None:
    agg = compose(body)
    view = [(e.source, e.target, e.type, e.inferred) for e in agg.edges]
    for companion in ("site", "demo", "bare", "planted"):
        assert (companion, "app", "companion_of", False) in view
        assert ("app", companion, "has_companion", True) in view
    edge = next(e for e in agg.edges if e.type == "companion_of")
    assert (edge.edge_class, edge.declared_on, edge.note) == ("operational", "site", "manifest")
    assert not [e for e in agg.edges if "about" in (e.source, e.target)]
    assert sum(1 for e in agg.edges if e.type == "companion_of") == 4
    assert sum(1 for e in agg.edges if e.type == "has_companion") == 4


def test_the_link_is_injected_by_the_url_rule(body: KeisakuManifest) -> None:
    agg = compose(body)
    app = _by_id(agg.records)["app"]
    assert [link.model_dump(exclude_none=True) for link in app.links] == [
        {"label": "Repo", "url": "https://github.com/example/app"},
        # site's first non-code-host URL is app's own Product link: it takes
        # that entry's place (scheme, case and trailing slash aside).
        {"label": "Site", "url": "http://app.example", "role": "sales"},
        # demo's `live` link beats its first URL; a new URL is appended.
        {"label": "Demo", "url": "https://demo.example", "role": "demo"},
        {"label": "Planted", "url": "https://p.example", "role": "informational"},
    ]
    assert agg.injected["app"] == {
        "app.example": "site",
        "demo.example": "demo",
        "p.example": "planted",
    }


def test_the_injection_never_reaches_a_state_file(body: KeisakuManifest, tmp_path: Path) -> None:
    files = sorted(tmp_path.glob("*/.keisaku.json"))
    before = [path.read_bytes() for path in files]
    compose(body)
    assert [path.read_bytes() for path in files] == before


def test_a_family_target_lands_in_the_family(body: KeisakuManifest) -> None:
    agg = compose(body)
    families = {f["id"]: f for f in full_envelope(agg)["families"]}
    assert families["fam"]["links"] == [
        {"label": "About", "url": "https://about.example", "role": "informational"}
    ]
    assert "links" not in families["peers"]  # a family without links has no key


def test_broken_pointers_are_drift_and_inject_nothing(body: KeisakuManifest) -> None:
    agg = compose(body)
    assert "companion-parent-unknown: lost -> ghost" in agg.drift.graph
    assert "companion-chain: loop -> site" in agg.drift.graph
    assert "companion-chain: self -> self" in agg.drift.graph
    assert "companion-no-url: bare" in agg.drift.graph
    site = _by_id(agg.records)["site"]
    assert [link.url for link in site.links] == [
        "https://github.com/example/site",
        "http://app.example",
    ]
    assert not [e for e in agg.edges if {"lost", "loop", "self"} & {e.source, e.target}]


def test_a_companion_url_from_the_manifest_supplies_a_missing_link(tmp_path: Path) -> None:
    _site(tmp_path, "app")
    _site(tmp_path, "shop", _link("GitHub", "https://github.com/example/shop"))
    manifest = KeisakuManifest(
        projects=[
            ProjectEntry(path=tmp_path / "app"),
            ProjectEntry(
                path=tmp_path / "shop",
                companion_of="app",
                role="sales",
                companion_url="https://shop.example/",
            ),
        ]
    )
    (app, _) = compose(manifest).records
    assert [(link.label, link.url, link.role) for link in app.links] == [
        ("Shop", "https://shop.example/", "sales")
    ]


def test_two_parents_with_one_id_resolve_to_none(tmp_path: Path) -> None:
    for name in ("one", "two"):
        root = tmp_path / name
        root.mkdir()
        (root / ".keisaku.json").write_text(
            json.dumps({"keisaku": 1, "works": [{"id": "app", "name": "App"}]}), "utf-8"
        )
    _site(tmp_path, "site", _link("Home", "https://site.example"))
    manifest = KeisakuManifest(
        projects=[
            ProjectEntry(path=tmp_path / "one"),
            ProjectEntry(path=tmp_path / "two"),
            ProjectEntry(path=tmp_path / "site", companion_of="app", role="sales"),
        ]
    )
    agg = compose(manifest)
    assert "companion-parent-unknown: site -> app" in agg.drift.graph
    assert all(not record.links for record in agg.records if record.id == "app")


# ── the helpers ──────────────────────────────────────────────────────────────


def test_url_key_ignores_scheme_case_and_trailing_slash() -> None:
    assert url_key("HTTPS://Lantern.Example.org/") == url_key("http://lantern.example.org")
    assert url_key("https://a.example/x") != url_key("https://a.example/y")


def test_primary_url_prefers_live_then_a_non_code_host() -> None:
    def record(*entries: dict[str, Any]) -> WorkRecord:
        return WorkRecord.model_validate({"id": "x", "name": "X", "links": list(entries)})

    assert primary_url(record(_link("G", "https://gitlab.com/x"), _link("S", "https://s.x"))) == (
        "https://s.x"
    )
    assert primary_url(record(_link("C", "https://codeberg.org/x"))) is None
    assert primary_url(record({"label": "no url", "role": "live"})) is None
    assert primary_url(record(_link("A", "https://a.x"), _link("L", "https://l.x", "live"))) == (
        "https://l.x"
    )


def test_inject_link_replaces_in_place_or_appends() -> None:
    own = [Link(label="A", url="https://a.x"), Link(label="B", url="https://b.x/")]
    link = Link(label="Site", url="https://B.x", role="sales")
    assert [entry.label for entry in inject_link(own, link)] == ["A", "Site"]
    other = Link(label="C", url="https://c.x", role="demo")
    assert [entry.label for entry in inject_link(own, other)] == ["A", "B", "C"]
    assert [entry.label for entry in own] == ["A", "B"]  # a new list; the input is untouched
