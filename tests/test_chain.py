"""The chain reader: one project's Kamae documents, hos and agent tasks, read
from its process folder, with only relative paths in the result."""

import json
from datetime import date
from pathlib import Path

from conftest import make_project, write_state
from keisaku.chain import parse_document, process_root, read_chain
from keisaku.emit import emit_projections
from keisaku.manifest import KeisakuManifest, ProjectEntry
from keisaku.status_projection import (
    chain_source_entries,
    chain_source_root,
    compose_status,
    status_envelope,
)


def doc(root: Path, name: str, text: str = "") -> Path:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_numeric_union_and_tasks(tmp_path: Path) -> None:
    root = tmp_path
    process = root / "ho-process"
    plan = doc(
        process,
        "kamae-4-x-ho-overview.md",
        """---
roadmap:
  - {ho: "07", title: Split task, phase: Alpha, disposition: split}
  - {ho: "07.2", title: Initial name, phase: Alpha}
  - {ho: "07.10", title: Future work, phase: Beta}
  - {ho: "08", title: Dropped, phase: Beta, disposition: abandoned}
---
""",
    )
    spec = doc(
        process,
        "hos/ho-7.2-implement.md",
        """---
ho: 7.2
kamae: 5
type: ho-document
status: in-progress
commit: abc..def
---
# ho-7.2 — Reworked name

### Ho-07.2-AT-02 — Inline task
## Specified elsewhere (ho-07.2-AT-01)
""",
    )
    at = doc(process, "agent-tasks/Ho-07.2-AT-01.md", "# Ho-07.2-AT-01 — Full spec\n")
    doc(process, "agent-tasks/Ho-99-AT-01.md")
    doc(process, "agent-tasks/Ho-07.2-AT-04.md", "---\nparent-ho: '08'\n---\n")
    doc(process, "hos/ho-07.2-findings.md", "---\ntype: findings\n---\n")
    doc(process, "hos/ho-07.1-older.md", "---\nstatus: graded\n---\n# Historical work\n")
    doc(process, "hos/ho-07.2x-review.md", "---\nstatus: done\nho: '07.2x'\n---\n")
    c = read_chain(ProjectEntry(path=root))
    assert c["source_known"] and c["roadmap_known"]
    assert c["process"] == "ho-process"
    assert c["docs"]["K4"] == str(plan.relative_to(root))
    assert c["docs"]["K2"] is None
    assert [h["id"] for h in c["hos"]] == ["07", "07.1", "7.2", "07.2x", "07.10", "08"]
    assert [h["status"] for h in c["hos"]] == [
        "split",
        "graded",
        "in-progress",
        "done",
        "planned",
        "abandoned",
    ]
    row = c["hos"][2]
    assert row["phase"] == "Alpha" and row["title"] == "Reworked name"
    assert row["commit"] == "abc..def" and row["plan"] == c["docs"]["K4"]
    assert row["tasks"] == [
        {"n": "01", "title": "Full spec", "path": str(at.relative_to(root)), "inside": False},
        {"n": "02", "title": "Inline task", "path": str(spec.relative_to(root)), "inside": True},
    ]
    assert any("Conflicting parent" in issue for issue in c["issues"])
    assert any("No recorded parent" in issue for issue in c["issues"])


def test_an_overview_without_a_roadmap_is_read_from_its_phase_headings(tmp_path: Path) -> None:
    root = tmp_path
    private = root / "ho-process-private"
    doc(root, "README.md")
    doc(root, "ho-process/kamae-1-x-seed.md")
    doc(root, "x-seed.md")
    doc(root, ".gitignore", "/ho-process-private/\n")
    c = read_chain(ProjectEntry(path=root))
    # The private folder is declared but absent: the public copy is not read,
    # and the chain says why.
    assert not c["source_known"] and c["docs"]["K1"] is None
    assert c["process"] == "ho-process-private"
    assert c["issues"] == [
        "This project keeps its process documents in ho-process-private/, which this copy "
        "does not have. Its ho-process/ is a published derivative and is not read as the chain."
    ]
    assert c["docs"]["K3"] == "README.md"
    doc(
        private,
        "kamae-4-x-ho-overview.md",
        """## Phase 1 — Design
### ho-00 — Scaffold
**Status:** complete
### ho-01 — In two
**Status:** split into children
## Build record
### ho-99 — Ignore this
""",
    )
    doc(private, "explicit.md")
    entry = ProjectEntry(path=root, contract_path=Path("ho-process-private/explicit.md"))
    c = read_chain(entry)
    assert c["docs"]["K6"] == "ho-process-private/explicit.md"
    assert c["docs"]["K1"] is None and c["source_known"] and not c["roadmap_known"]
    assert [h["status"] for h in c["hos"]] == ["complete (K4)", "split"]
    assert all(h["path"] is None for h in c["hos"])


def test_the_private_folder_comes_before_the_public_one(tmp_path: Path) -> None:
    doc(tmp_path, "ho-process/kamae-2-x-system-design.md")
    doc(tmp_path, "ho-process-private/kamae-2-x-system-design.md")
    c = read_chain(ProjectEntry(path=tmp_path))
    assert c["process"] == "ho-process-private"
    assert c["docs"]["K2"] == "ho-process-private/kamae-2-x-system-design.md"


def test_a_contract_path_outside_the_project_never_names_the_process_folder(
    tmp_path: Path,
) -> None:
    root = tmp_path / "project"
    doc(root, "ho-process/hos/ho-01-a.md", "# One\n")
    doc(tmp_path, "ho-process/kamae-6-x-state-memory.md")
    for contract in (Path("../ho-process/kamae-6-x-state-memory.md"), tmp_path / "ho-process"):
        entry = ProjectEntry(path=root, contract_path=contract)
        assert process_root(root.resolve(), entry) == root.resolve() / "ho-process"
        c = read_chain(entry)
        assert c["process"] == "ho-process" and c["docs"]["K6"] is None
        assert [h["id"] for h in c["hos"]] == ["01"]


def test_project_instructions_can_declare_an_unavailable_private_source(tmp_path: Path) -> None:
    doc(
        tmp_path,
        "AGENTS.md",
        "Canonical Ho documents for this project live in `ho-process-private/`.\n",
    )
    doc(tmp_path, "ho-process/kamae-4-x-ho-overview.md")
    chain = read_chain(ProjectEntry(path=tmp_path))
    assert not chain["source_known"] and chain["docs"]["K4"] is None


def test_fresh_files_ambiguous_slots_and_root_seed(tmp_path: Path) -> None:
    repo = tmp_path / "example"
    outside = doc(tmp_path, "other/hidden.md", "# Outside")
    doc(repo, "example-seed.md")
    file = doc(
        repo,
        "ho-process/hos/ho-07.10-progress.md",
        """---
ho: 07.10
status: draft
description: broken: yaml
---
# First
""",
    )
    (file.parent / "ho-09-link.md").symlink_to(outside)
    entry = ProjectEntry(path=repo)
    c = read_chain(entry)
    assert c["docs"]["K1"] == "example-seed.md"
    assert [h["id"] for h in c["hos"]] == ["07.10"]  # the link out of the project is not read
    assert c["hos"][0]["title"] == "First"
    file.write_text("---\nstatus: complete\n---\n# Renamed\n", encoding="utf-8")
    doc(repo, "second-seed.md")
    c = read_chain(entry)
    assert c["docs"]["K1"] is None and c["issues"]
    assert c["hos"][0]["title"] == "Renamed" and c["hos"][0]["status"] == "complete"


def test_unreadable_plan_preserves_hos_and_explicit_task_parent(tmp_path: Path) -> None:
    process = tmp_path / "ho-process"
    plan = doc(process, "kamae-4-x-ho-overview.md")
    plan.write_bytes(b"\xff\xff")
    doc(process, "hos/ho-01-a.md", "---\nstatus: {bad: value}\n---\n# One")
    doc(process, "agent-tasks/subtask.md", "---\nparent-ho: '01'\ntask: 02\ntitle: Named\n---\n")
    c = read_chain(ProjectEntry(path=tmp_path))
    assert not c["roadmap_known"] and c["source_known"]
    assert any(plan.name in issue for issue in c["issues"])
    assert c["hos"][0]["status"] == "status unrecorded"
    assert c["hos"][0]["tasks"][0]["title"] == "Named"


def test_task_files_that_disagree_with_their_names_are_reported(tmp_path: Path) -> None:
    process = tmp_path / "ho-process"
    doc(process, "hos/ho-01-a.md", "# One\n\n## AT-03 — Inline\n## Ho-04-AT-01 — Another ho's\n")
    doc(process, "hos/ho-zz.md", "---\nho: not-an-address\n---\n")
    doc(process, "hos/ho-02-b.md", "---\nho: bad!\n---\n")
    doc(process, "agent-tasks/Ho-01-AT-02.md", "---\ntask: '07'\n---\n")
    doc(process, "agent-tasks/Ho-01-AT-03.md", "# Ho-01-AT-03 — From its own file\n")
    doc(process, "agent-tasks/Ho-01-AT-05.md", "# Five\n")
    doc(process, "agent-tasks/second-five.md", "---\nparent-ho: '01'\ntask: '5'\n---\n")
    doc(process, "agent-tasks/notes.md", "Unrelated.\n")
    c = read_chain(ProjectEntry(path=tmp_path))
    issues = " ".join(c["issues"])
    assert "Conflicting task number" in issues
    assert "Unrecognized ho identifier" in issues
    assert "Duplicate task number" in issues
    tasks = c["hos"][0]["tasks"]
    assert [(t["n"], t["title"], t["inside"]) for t in tasks] == [
        ("03", "From its own file", False),  # a task file outranks the inline mention
        ("05", "Five", False),
    ]


def test_a_roadmap_with_bad_rows_and_duplicate_slots_is_not_trusted(tmp_path: Path) -> None:
    doc(
        tmp_path,
        "ho-process/kamae-4-x-ho-overview.md",
        """---
roadmap:
  - {ho: "01", title: One, phase: A}
  - {ho: "01", title: Again, phase: A}
  - {ho: "02", title: Two, phase: A, disposition: maybe}
  - {ho: "x!", title: Bad, phase: A}
  - just text
---
""",
    )
    c = read_chain(ProjectEntry(path=tmp_path))
    assert not c["roadmap_known"]
    assert [h["status"] for h in c["hos"]] == ["planned", "disposition unrecorded"]
    assert any("Duplicate roadmap slot ho-01" in issue for issue in c["issues"])
    assert any("could not be read" in issue for issue in c["issues"])


def test_two_documents_for_one_ho_and_a_missing_folder(tmp_path: Path) -> None:
    doc(tmp_path, "ho-process/hos/ho-03-a.md", "# A\n")
    doc(tmp_path, "ho-process/hos/ho-03-b.md", "# B\n")
    c = read_chain(ProjectEntry(path=tmp_path))
    assert [h["title"] for h in c["hos"]] == ["A"]
    assert any("Several ho documents identify ho-03" in issue for issue in c["issues"])
    gone = read_chain(ProjectEntry(path=tmp_path / "gone"))
    assert not gone["source_known"] and gone["hos"] == [] and gone["docs"]["K3"] is None


def test_an_unreadable_folder_is_reported_not_raised(tmp_path: Path) -> None:
    (tmp_path / "ho-process").write_text("a file where the folder should be", encoding="utf-8")
    doc(tmp_path, "AGENTS.md", "\xff")
    (tmp_path / "AGENTS.md").write_bytes(b"\xff\xfe not text")
    c = read_chain(ProjectEntry(path=tmp_path))
    assert not c["source_known"] and c["hos"] == []


def test_a_ho_document_or_task_that_cannot_be_decoded_is_an_issue(tmp_path: Path) -> None:
    doc(tmp_path, "ho-process/hos/ho-01-a.md", "# A\n")
    (tmp_path / "ho-process/hos/ho-02-b.md").write_bytes(b"\xff\xfe")
    (tmp_path / "ho-process/agent-tasks").mkdir()
    (tmp_path / "ho-process/agent-tasks/Ho-01-AT-01.md").write_bytes(b"\xff\xfe")
    c = read_chain(ProjectEntry(path=tmp_path))
    issues = " ".join(c["issues"])
    assert "Could not inspect ho-process/hos/ho-02-b.md" in issues
    assert "Could not inspect ho-process/agent-tasks/Ho-01-AT-01.md" in issues


def test_every_document_loses_its_state_summary_block(tmp_path: Path) -> None:
    block = (
        "**STATE-SUMMARY**\n"
        "- **COMPLETED** — planted-completed-zq\n"
        "- **NEXT** — planted-next-zq\n"
        "  planted-wrapped-zq\n"
        "- **ACTION ITEMS / BLOCKS** — none\n"
        "- **PROJECT LIFECYCLE** — dev\n"
    )
    ho = doc(tmp_path, "ho-process/hos/ho-01-a.md", f"---\nstatus: complete\n---\n{block}\n# A\n")
    plain = doc(tmp_path, "ho-process/hos/ho-02-b.md", f"{block}\n# B\n")
    for path, title in ((ho, "A"), (plain, "B")):
        _meta, body = parse_document(path)
        assert "planted" not in body and "STATE-SUMMARY" not in body
        assert f"# {title}" in body
    assert parse_document(ho)[0] == {"status": "complete"}
    assert "planted" not in json.dumps(read_chain(ProjectEntry(path=tmp_path)))


def test_unambiguous_source_map_and_private_envelope(tmp_path: Path) -> None:
    root = tmp_path / "project"
    doc(root, "README.md")
    entry = ProjectEntry(path=root, id="chosen")
    manifest = KeisakuManifest(projects=[entry])
    assert chain_source_root(manifest, "chosen") == root
    status = compose_status(manifest)
    assert status.chain_roots == {"chosen": root}
    assert status.chains["chosen"]["docs"]["K3"] == "README.md"
    envelope = status_envelope(status, date(2026, 11, 8))
    assert envelope["chains"] == status.chains
    assert str(tmp_path) not in json.dumps(envelope)  # no folder ever crosses
    assert chain_source_entries(KeisakuManifest(projects=[entry, entry])) == {}
    assert chain_source_root(manifest, "unregistered") is None
    twice = compose_status(KeisakuManifest(projects=[entry, entry]))
    assert twice.chains == {} and twice.chain_roots == {}


def test_chain_text_reaches_status_json_and_never_the_feed(tmp_path: Path) -> None:
    root = make_project(tmp_path, "lantern")
    doc(root, "ho-process/hos/ho-01-wick.md", "---\nstatus: in-progress\n---\n# chain-title-zq\n")
    write_state(root, {"id": "lantern", "name": "Lantern", "visibility": "public"})
    manifest = KeisakuManifest(projects=[ProjectEntry(path=root)])
    out = tmp_path / "out"
    emit_projections(manifest, out)
    status = (out / "status.json").read_text(encoding="utf-8")
    assert "chain-title-zq" in status and "ho-process/hos/ho-01-wick.md" in status
    assert str(tmp_path) not in status
    public = (out / "public.json").read_text(encoding="utf-8")
    assert '"lantern"' in public  # the project is in the feed
    assert "chain-title-zq" not in public and "ho-process" not in public
    assert '"chains"' not in public


def test_a_process_folder_that_leaves_the_project_is_not_read(tmp_path: Path) -> None:
    root = tmp_path / "lantern"
    doc(tmp_path, "elsewhere/hos/ho-01-a.md", "# Outside\n")
    root.mkdir()
    (root / "ho-process").symlink_to(tmp_path / "elsewhere")
    doc(root, ".gitignore", "aggregate/\n")
    c = read_chain(ProjectEntry(path=root))
    assert c["process"] == "ho-process" and not c["source_known"] and c["hos"] == []


def test_a_symlink_loop_is_skipped(tmp_path: Path) -> None:
    doc(tmp_path, "ho-process/hos/ho-01-a.md", "# One\n")
    loop = tmp_path / "ho-process" / "hos" / "ho-02-loop.md"
    loop.symlink_to(loop)
    c = read_chain(ProjectEntry(path=tmp_path))
    assert [h["id"] for h in c["hos"]] == ["01"]


def test_an_unreadable_instruction_file_is_an_issue_not_an_exception(tmp_path: Path) -> None:
    ignore = doc(tmp_path, ".gitignore", "aggregate/\n")
    ignore.chmod(0o000)
    try:
        c = read_chain(ProjectEntry(path=tmp_path))
    finally:
        ignore.chmod(0o644)
    assert not c["source_known"]
    assert c["issues"] == ["Part of the project's process folder could not be read."]


def test_a_contract_path_outside_the_process_folders_keeps_the_default(tmp_path: Path) -> None:
    doc(tmp_path, "notes/state.md")
    doc(tmp_path, "ho-process/kamae-6-x-state-memory.md")
    c = read_chain(ProjectEntry(path=tmp_path, contract_path=Path("notes/state.md")))
    assert c["process"] == "ho-process" and c["docs"]["K6"] == "notes/state.md"


def test_a_declared_private_folder_with_no_public_one_raises_no_explanation(
    tmp_path: Path,
) -> None:
    doc(tmp_path, ".gitignore", "/ho-process-private/\n")
    c = read_chain(ProjectEntry(path=tmp_path))
    assert c["process"] == "ho-process-private" and c["issues"] == []


def test_ho_documents_at_the_top_of_the_process_folder_are_read(tmp_path: Path) -> None:
    process = tmp_path / "ho-process"
    doc(process, "kamae-1-lamp-seed.md")
    doc(
        process,
        "ho-00-orientation.md",
        "---\nho: ho-00\nstatus: complete\n---\n# ho-00 — Orientation\n",
    )
    doc(process, "ho-01-wiring.md", "---\nstatus: in-progress\n---\n# ho-01 — Wiring\n")
    doc(process, "hos/ho-02-polish.md", "---\nstatus: draft\n---\n# ho-02 — Polish\n")
    doc(process, "ho-overview-notes.md", "Not a ho document.\n")
    c = read_chain(ProjectEntry(path=tmp_path))
    assert [(h["id"], h["title"], h["status"], h["path"]) for h in c["hos"]] == [
        ("00", "Orientation", "complete", "ho-process/ho-00-orientation.md"),
        ("01", "Wiring", "in-progress", "ho-process/ho-01-wiring.md"),
        ("02", "Polish", "draft", "ho-process/hos/ho-02-polish.md"),
    ]
    assert c["issues"] == []
    doc(process, "ho-02-again.md", "# ho-02 — Again\n")  # one ho in both places
    c = read_chain(ProjectEntry(path=tmp_path))
    assert any("Several ho documents identify ho-02" in issue for issue in c["issues"])


def test_a_task_that_declares_its_whole_address_is_read(tmp_path: Path) -> None:
    process = tmp_path / "ho-process"
    doc(process, "hos/ho-02-chains.md", "# ho-02 — Chains\n")
    doc(process, "hos/ho-03-later.md", "# ho-03 — Later\n")
    doc(process, "agent-tasks/Ho-02-AT-01.md", "---\ntask: Ho-02-AT-01\ntitle: Floor\n---\n")
    doc(process, "agent-tasks/Ho-02-AT-02.md", "---\ntask: ho-02-at-2\n---\n# Second\n")
    doc(process, "agent-tasks/Ho-02-AT-03.md", "---\ntask: Ho-02-AT-07\n---\n")
    doc(process, "agent-tasks/Ho-02-AT-04.md", "---\ntask: Ho-03-AT-04\n---\n")
    doc(process, "agent-tasks/Ho-02-AT-05.md", "---\nparent-ho: '03'\ntask: Ho-02-AT-05\n---\n")
    doc(process, "agent-tasks/Ho-02-AT-06.md", "---\nparent-ho: Ho-02\ntask: '06'\n---\n# Six\n")
    doc(process, "agent-tasks/loose.md", "---\ntask: Ho-03-AT-01\ntitle: Loose\n---\n")
    c = read_chain(ProjectEntry(path=tmp_path))
    two, three = c["hos"]
    assert [(t["n"], t["title"]) for t in two["tasks"]] == [
        ("01", "Floor"),
        ("02", "Second"),
        ("06", "Six"),
    ]
    assert [(t["n"], t["title"], t["path"]) for t in three["tasks"]] == [
        ("01", "Loose", "ho-process/agent-tasks/loose.md")
    ]
    assert sorted(c["issues"]) == [
        "Conflicting parent for ho-process/agent-tasks/Ho-02-AT-04.md.",
        "Conflicting parent for ho-process/agent-tasks/Ho-02-AT-05.md.",
        "Conflicting task number for ho-process/agent-tasks/Ho-02-AT-03.md.",
    ]
