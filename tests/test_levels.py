"""The tag levels at compose: ids checked against the manifest's
vocabularies, unknown ones flagged and dropped, and a companion of a project
given its parent's classification."""

from pathlib import Path
from typing import Any

from keisaku.aggregate import DriftReport, RepoOrigin, assemble
from keisaku.levels import classify, companion_parent, records_by_id
from keisaku.manifest import DoorEntry, KeisakuManifest, ProjectEntry, ThemeEntry
from keisaku.models import WorkRecord

VOCABULARIES: dict[str, Any] = {
    "types": {"instrument": "Instrument", "tool": "Tool"},
    "themes": {"light": ThemeEntry(label="Light"), "craft": ThemeEntry(label="Craft")},
    "doors": [
        DoorEntry(id="making", number=1, name="Making"),
        DoorEntry(id="seeing", number=2, name="Seeing"),
    ],
}


def _work(work_id: str, **extra: Any) -> WorkRecord:
    return WorkRecord.model_validate({"id": work_id, "name": work_id.title(), **extra})


def _companion(work_id: str, target: str, **extra: Any) -> WorkRecord:
    record = _work(work_id, **extra)
    record.companion_of = target
    record.companion_role = "sales"
    return record


def test_known_ids_pass_and_unknown_ones_are_flagged_and_dropped() -> None:
    record = _work(
        "lantern",
        types=["instrument", "gadget", "instrument"],
        themes=["light", "dusk"],
        door="hidden",
    )
    issues: list[str] = []
    classify(KeisakuManifest(**VOCABULARIES), [record], issues)
    assert (record.types, record.themes, record.door) == (["instrument"], ["light"], None)
    assert issues == [
        "unknown-type: lantern (gadget)",
        "unknown-theme: lantern (dusk)",
        "unknown-door: lantern (hidden)",
    ]


def test_an_undeclared_level_accepts_any_id() -> None:
    record = _work("lantern", types=["gadget"], themes=["dusk"], door="hidden")
    issues: list[str] = []
    classify(KeisakuManifest(), [record], issues)
    assert (record.types, record.themes, record.door) == (["gadget"], ["dusk"], "hidden")
    assert issues == []


def test_a_known_door_and_an_absent_one_pass_silently() -> None:
    records = [_work("a", door="seeing"), _work("b")]
    issues: list[str] = []
    classify(KeisakuManifest(**VOCABULARIES), records, issues)
    assert [r.door for r in records] == ["seeing", None]
    assert issues == []


def test_a_companion_of_a_project_takes_its_parents_classification() -> None:
    parent = _work("lantern", types=["instrument", "gadget"], themes=["craft"], door="making")
    # The companion's own ids are replaced, so an unknown one there is not flagged.
    site = _companion("lantern-site", "lantern", types=["tool"], themes=["stray"], door="seeing")
    issues: list[str] = []
    classify(KeisakuManifest(**VOCABULARIES), [site, parent], issues)
    assert (site.types, site.themes, site.door) == (["instrument"], ["craft"], "making")
    assert site.types is not parent.types  # a copy, not the parent's list
    assert issues == ["unknown-type: lantern (gadget)"]


def test_a_companion_of_a_family_keeps_its_own() -> None:
    about = _companion("about", "family:lamps", types=["tool"], door="seeing")
    classify(KeisakuManifest(**VOCABULARIES), [about], [])
    assert (about.types, about.door) == (["tool"], "seeing")


def test_an_unresolved_companion_carries_no_classification() -> None:
    lost = _companion("lost", "ghost", types=["tool"], themes=["light"], door="seeing")
    loop = _companion("loop", "lost", types=["tool"])
    classify(KeisakuManifest(**VOCABULARIES), [lost, loop], [])
    for record in (lost, loop):
        assert (record.types, record.themes, record.door) == ([], [], None)


def test_companion_parent_resolution() -> None:
    parent = _work("app")
    twins = [_work("twin"), _work("twin")]
    site = _companion("site", "app")
    selfish = _companion("selfish", "selfish")
    chained = _companion("chained", "site")
    doubled = _companion("doubled", "twin")
    family = _companion("about", "family:lamps")
    parents = records_by_id([parent, *twins, site, selfish, chained, doubled, family])
    assert companion_parent(site, parents) is parent
    for record in (selfish, chained, doubled, family):
        assert companion_parent(record, parents) is None
    assert companion_parent(parent, parents) is None  # not a companion


def test_assemble_flags_into_the_levels_ledger() -> None:
    record = _work("lantern", types=["gadget"])
    agg = assemble(KeisakuManifest(**VOCABULARIES), [(record, "r")], DriftReport())
    assert agg.drift.levels == ["unknown-type: lantern (gadget)"]
    assert agg.records[0].types == []


def test_a_companion_composed_from_its_entry_inherits(tmp_path: Path) -> None:
    entry = ProjectEntry(path=tmp_path, companion_of="lantern", role="demo")
    site = _work("site", links=[{"label": "Demo", "url": "https://demo.example"}])
    site.companion_of, site.companion_role = entry.companion_of, entry.role
    parent = _work("lantern", themes=["light"], door="seeing")
    agg = assemble(
        KeisakuManifest(**VOCABULARIES), [(parent, "p"), (site, RepoOrigin(entry))], DriftReport()
    )
    by_id = {r.id: r for r in agg.records}
    assert (by_id["site"].themes, by_id["site"].door) == (["light"], "seeing")
    assert [link.url for link in by_id["lantern"].links] == ["https://demo.example"]
