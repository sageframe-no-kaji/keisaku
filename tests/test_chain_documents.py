"""Document links: which names on the chain pane may open a local file, and
the allowlist the server keeps behind them. Only the project's process folder
and the chain's own documents are ever openable."""

import json
from pathlib import Path
from typing import Any

from keisaku.chain_documents import Document, document_links

K6 = "ho-process/kamae-6-lantern-state-memory.md"


def _touch(root: Path, name: str) -> Path:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch()
    return path


def _chain(**docs: str | None) -> dict[str, Any]:
    return {"docs": {"K6": K6, **docs}, "hos": [], "process": "ho-process"}


def _links(root: Path, row: dict[str, Any], chain: dict[str, Any]) -> tuple[Any, Any]:
    return document_links({"works": [row], "chains": {row["id"]: chain}}, {row["id"]: root})


def test_doc_map_and_state_text_resolve_relative_to_their_sources(tmp_path: Path) -> None:
    repo = tmp_path / "lantern"
    _touch(repo, K6)
    source = _touch(repo, "ho-process/hos/ho-02-wick.md")
    _touch(repo, "README.md")
    bare = "ho-process/hos/ho-02-wick.md"
    text = f"Follow [Inventory](hos/ho-02-wick.md) or `{bare}`. [Docs](https://example.org/docs)."
    envelope = {
        "works": [{"id": "lantern", "next": text, "last": bare}, {"id": "no-chain"}],
        "chains": {
            "lantern": {
                "docs": {"K6": K6, "K3": "README.md"},
                "hos": [{"path": bare, "tasks": [{"path": None}]}],
                "process": "ho-process",
            }
        },
    }
    links, targets = document_links(envelope, {"lantern": repo})
    assert str(repo) not in json.dumps(links)
    href = links["lantern"]["docs"][bare]
    assert targets[href.rsplit("/", 1)[1]].current_path() == source
    assert links["lantern"]["fields"]["Next"] == [
        "Follow ",
        ("Inventory", href),
        " or ",
        (bare, href),
        ". ",
        ("Docs", "https://example.org/docs"),
        ".",
    ]
    assert links["lantern"]["fields"]["Last"] == [(bare, href)]
    assert len(targets) == 3  # the state memory, the README, the ho document


def test_inventory_document_paths_are_literal_and_distinct(tmp_path: Path) -> None:
    names = [
        "ho-process/hos/ho-02-50%20done.md",
        "ho-process/hos/ho-02-50 done.md",
        "ho-process/hos/ho-03-#1.md",
        "ho-process/hos/ho-04-why?.md",
    ]
    for name in names:
        _touch(tmp_path, name)
    chain = {"docs": {}, "hos": [{"path": n, "tasks": []} for n in names], "process": "ho-process"}
    links, targets = _links(tmp_path, {"id": "lantern"}, chain)
    for name in names:
        key = links["lantern"]["docs"][name].rsplit("/", 1)[1]
        assert targets[key].current_path() == tmp_path / name


def test_bare_paths_must_end_before_sentence_punctuation(tmp_path: Path) -> None:
    _touch(tmp_path, "ho-process/notes.md")
    prose = (
        "Keep notes.md.bak, notes.md-copy, notes.md+copy and notes.md/extra. "
        "See notes.md, then (notes.md). Finally: notes.md."
    )
    links, _ = _links(tmp_path, {"id": "lantern", "next": prose}, _chain())
    runs = links["lantern"]["fields"]["Next"]
    assert runs[0] == prose[: prose.index("See ") + 4]
    assert [r for r in runs if isinstance(r, str)] == [runs[0], ", then (", "). Finally: ", "."]
    assert [r[0] for r in runs if isinstance(r, tuple)] == ["notes.md"] * 3


def test_only_scoped_markdown_files_receive_native_actions(tmp_path: Path) -> None:
    root = tmp_path / "lantern"
    process = root / "ho-process"
    process.mkdir(parents=True)
    outside = _touch(tmp_path, "other.md")
    (process / "linked.md").symlink_to(outside)
    _touch(root, "ho-process/instructions.sh")
    executable = _touch(root, "ho-process/tool.md")
    executable.chmod(0o755)
    _touch(root, "ho-process/.private.md")
    _touch(root, "ho-process/demo.app/README.md")
    row = {
        "id": "lantern",
        "next": (
            "See linked.md or .private.md, [outside](../other.md), "
            "[credentials](https://user@example.org/doc.md), [script](instructions.sh), "
            "[bundle](demo.app/README.md), tool.md, or https://example.org/linked.md. "
            "Also `ho-process/.private.md` and `ho-process/tool.md`."
        ),
    }
    chain = {"docs": {"K6": None}, "hos": [], "process": "ho-process"}
    assert _links(root, row, chain) == ({}, {})


def test_nothing_outside_the_process_folder_is_openable(tmp_path: Path) -> None:
    """Markdown elsewhere in the project, a path that climbs out of the
    process folder, and a sibling project's documents get no link."""
    root = tmp_path / "lantern"
    _touch(root, K6)
    _touch(root, "docs/architecture.md")
    _touch(root, "notes.md")
    _touch(tmp_path, "orchard/ho-process/kamae-6-orchard-state-memory.md")
    _touch(tmp_path, "secret.md")
    names = [
        "docs/architecture.md",
        "notes.md",
        "ho-process/../docs/architecture.md",
        "ho-process/../../secret.md",
        "../orchard/ho-process/kamae-6-orchard-state-memory.md",
        "../../secret.md",
        "ho-process",
        str(tmp_path / "secret.md"),
        "~/secret.md",
    ]
    text = " ".join(f"`{name}`" for name in names) + " [up](../../secret.md)"
    row = {"id": "lantern", "next": text, "holdup": "../docs/architecture.md"}
    chain = {
        "docs": {"K6": K6},
        "hos": [{"path": "../secret.md", "plan": "docs/architecture.md", "tasks": []}],
        "process": "ho-process",
    }
    links, targets = _links(root, row, chain)
    assert list(links["lantern"]["docs"]) == [K6]
    assert "fields" not in links["lantern"] or links["lantern"]["fields"] == {}
    assert [doc.relative for doc in targets.values()] == [Path(K6)]


def test_the_chains_own_documents_outside_the_folder_stay_openable(tmp_path: Path) -> None:
    """The README, a seed kept at the root, and a state-summary file declared
    elsewhere are the chain's documents, so each opens."""
    root = tmp_path / "lantern"
    for name in ("README.md", "lantern-seed.md", "notes/state.md", "notes/other.md"):
        _touch(root, name)
    chain = {
        "docs": {"K1": "lantern-seed.md", "K3": "README.md", "K6": "notes/state.md"},
        "hos": [],
        "process": "ho-process",
    }
    links, targets = _links(root, {"id": "lantern", "next": "See other.md."}, chain)
    assert sorted(links["lantern"]["docs"]) == ["README.md", "lantern-seed.md", "notes/state.md"]
    assert links["lantern"]["fields"] == {}  # notes/other.md is neither
    assert len(targets) == 3


def test_a_chain_without_a_process_folder_opens_only_its_named_documents(tmp_path: Path) -> None:
    _touch(tmp_path, "README.md")
    _touch(tmp_path, "ho-process/hos/ho-01-a.md")
    chain = {
        "docs": {"K3": "README.md"},
        "hos": [{"path": "ho-process/hos/ho-01-a.md", "tasks": []}],
    }
    links, _ = _links(tmp_path, {"id": "lantern"}, chain)
    assert list(links["lantern"]["docs"]) == ["README.md"]


def test_odd_hrefs_are_ignored(tmp_path: Path) -> None:
    _touch(tmp_path, K6)
    row = {
        "id": "lantern",
        "next": "[a](//host/x.md) [b](x.md?y=1) [c](ftp://h/x.md) [d](http://[bad/x.md) "
        "[e](<>) `a\\b.md`",
    }
    links, _ = _links(tmp_path, row, _chain())
    assert links["lantern"]["fields"] == {}


def test_a_document_rechecks_its_file(tmp_path: Path) -> None:
    root = tmp_path.resolve()
    path = _touch(root, "ho-process/a.md")
    doc = Document("lantern", root, Path("ho-process/a.md"))
    assert doc.current_path() == path
    path.chmod(0o755)
    assert doc.current_path() is None
    path.chmod(0o644)
    path.unlink()
    assert doc.current_path() is None
