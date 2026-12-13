"""Deriving a record from a project's documents, and the merge with its state file."""

import json
from pathlib import Path

from keisaku.merge import merge
from keisaku.models import KeisakuProvenance
from keisaku.refresh import derive_record
from keisaku.statefile import read_state_file, state_file_path, write_state_file
from test_description import write_description

_SAMPLE = """# fixture — description

One sentence saying what it is.

First full paragraph, two sentences long. It keeps going.

Second full paragraph.
"""


def test_derive_record_composes_real_sources(repo: Path) -> None:
    record = derive_record(repo)
    assert record.name == "Fixture Project"
    assert record.repo == "https://github.com/example/fixture"
    assert record.state is not None and record.state.stage == "dev"
    assert record.provenance is not None
    assert record.provenance.sources["readme"] == "README.md"
    assert record.provenance.sources["contract"].endswith("kamae-6-fixture-state-memory.md")
    assert record.provenance.contract_issues == []
    assert record.state.as_of is not None  # C9 wired through the record
    assert record.headline is None  # a read-time view, never derived here


def test_derive_record_degrades_with_no_sources(tmp_path: Path) -> None:
    record = derive_record(tmp_path)
    assert record.name == tmp_path.resolve().name
    assert record.state is None
    assert record.provenance is not None and record.provenance.sources == {}
    assert record.provenance.contract_issues == ["no-contract-source", "readme-missing"]


def test_derive_record_honors_a_declared_contract_path(repo: Path) -> None:
    (repo / "STATUS.md").write_text(
        "**STATE-SUMMARY**\n- **PROJECT LIFECYCLE** — beta\n", encoding="utf-8"
    )
    record = derive_record(repo, contract_path=Path("STATUS.md"))
    assert record.state is not None and record.state.stage == "beta"
    assert record.provenance is not None
    assert record.provenance.sources["contract"] == "STATUS.md"
    assert "missing-label: COMPLETED" in record.provenance.contract_issues


def test_provenance_without_contract_issues_validates() -> None:
    provenance = KeisakuProvenance.model_validate(
        {"generated_at": "2026-07-10T00:00:00", "generator_version": "1"}
    )
    assert provenance.contract_issues == []


def test_derive_record_records_override_defaults(repo: Path) -> None:
    (repo / "pyproject.toml").write_text(
        '[project]\nname = "fixture"\ndependencies = ["typer"]\n', encoding="utf-8"
    )
    (repo / "README.md").write_text(
        "# Fixture Project\n\nSee the [live demo](https://x.example.com).\n", encoding="utf-8"
    )
    record = derive_record(repo)
    assert record.tags == ["python", "typer"]
    assert record.links[0].url == "https://x.example.com"
    assert record.provenance is not None
    defaults = record.provenance.derived_defaults
    assert defaults["id"] == record.id and defaults["name"] == "Fixture Project"
    assert defaults["tags"] == ["python", "typer"]
    assert defaults["created"] == record.created
    assert defaults["links"] == [{"label": "live demo", "url": "https://x.example.com"}]
    assert "headline" not in defaults


def test_derive_record_reports_the_first_manifest_found(repo: Path) -> None:
    for name in ("Package.swift", "Cargo.toml", "package.json", "requirements.txt"):
        (repo / name).write_text("", encoding="utf-8")
        record = derive_record(repo)
        assert record.provenance is not None
        assert record.provenance.sources["manifest"] == name
    (repo / "pyproject.toml").write_text('[project]\nname = "x"\n', encoding="utf-8")
    assert derive_record(repo).provenance.sources["manifest"] == "pyproject.toml"  # type: ignore[union-attr]  # derive_record always sets provenance


# ── the description wiring (D6: override-class derived defaults) ─────────────


def test_derive_record_carries_prose_defaults_and_source(repo: Path) -> None:
    write_description(repo, _SAMPLE)
    record = derive_record(repo)
    assert record.short_description == "One sentence saying what it is."
    assert len(record.substantive_description) == 2
    assert record.provenance is not None
    assert record.provenance.sources["description"] == "metadata/description.md"
    defaults = record.provenance.derived_defaults
    assert defaults["short_description"] == record.short_description
    assert defaults["substantive_description"] == record.substantive_description


def test_empty_description_flags_in_contract_issues(repo: Path) -> None:
    write_description(repo, "\n")
    record = derive_record(repo)
    assert record.provenance is not None
    assert "description-empty" in record.provenance.contract_issues


def test_a_state_file_judgment_beats_the_file_default(repo: Path) -> None:
    # A judgment with no recorded default survives the field's regeneration.
    write_description(repo, _SAMPLE)
    path = state_file_path(repo)
    write_state_file(path, [derive_record(repo)])
    envelope = read_state_file(path) or {}
    envelope["works"][0]["substantive_description"] = ["The curator's own paragraph."]
    envelope["works"][0]["_keisaku"].pop("derived_defaults", None)
    path.write_text(json.dumps(envelope), encoding="utf-8")

    merged = merge(read_state_file(path), [derive_record(repo)])
    assert merged[0].substantive_description == ["The curator's own paragraph."]


def test_a_recorded_default_yields_to_a_changed_file(repo: Path) -> None:
    # Yesterday's derivation (value equal to its recorded default) follows the file.
    write_description(repo, "Old one-liner.\n\nOld body.\n")
    path = state_file_path(repo)
    write_state_file(path, [derive_record(repo)])

    write_description(repo, "New one-liner.\n\nNew body.\n")
    merged = merge(read_state_file(path), [derive_record(repo)])
    assert merged[0].short_description == "New one-liner."
    assert merged[0].substantive_description == ["New body."]


def test_judged_tags_beat_the_derived_seed(repo: Path) -> None:
    (repo / "pyproject.toml").write_text(
        '[project]\nname = "fixture"\ndependencies = ["typer"]\n', encoding="utf-8"
    )
    path = state_file_path(repo)
    write_state_file(path, [derive_record(repo)])
    envelope = read_state_file(path) or {}
    envelope["works"][0]["tags"] = ["cli", "infrastructure"]  # a judgment replaces wholesale
    path.write_text(json.dumps(envelope), encoding="utf-8")

    merged = merge(read_state_file(path), [derive_record(repo)])
    assert merged[0].tags == ["cli", "infrastructure"]
    assert merged[0].provenance is not None
    assert merged[0].provenance.derived_defaults["tags"] == ["python", "typer"]  # drift visible
