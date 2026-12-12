"""Deriving one project's record from its own documents.

`derive_record` runs the three harvesters over a project root and assembles
the fully derived record: cold facts, the descriptions, and the live hot
layer, with every override-class default recorded. The refresh loop that
merges this with the state file on disk and writes it back is built on top.

The derived record carries the live hot layer (`state`) in memory; the state
file never does. What a refresh persists is cold facts and judgments.
"""

from datetime import datetime
from pathlib import Path
from typing import Any

from keisaku.ingest.closeout import load_state_block
from keisaku.ingest.description import parse_description
from keisaku.ingest.repo import derive_repo_fields
from keisaku.models import SPEC_VERSION, KeisakuProvenance, Link, WorkRecord

# Package manifests in the order the `manifest` source is reported.
_MANIFEST_FILES = (
    "pyproject.toml",
    "requirements.txt",
    "package.json",
    "Cargo.toml",
    "Package.swift",
)


def derive_record(repo_root: Path, contract_path: Path | None = None) -> WorkRecord:
    """Build the fully derived record for a project, with no editorial fields.

    Every override-class value the ingest computes is also recorded in
    `_keisaku.derived_defaults` (in JSON form), so the merge can tell a
    carried-forward derivation from a judgment. `contract_path` is the
    manifest entry's declared location of the state-summary block, when the
    project keeps it somewhere other than its Kamae 6.

    `state` is the live block, for the caller's in-memory use; the writer
    drops it. No headline is derived here: the derived headline is a
    read-time view of the live NEXT (`overlay.py`), and with no recorded
    default the merge keeps any persisted headline as the judgment it is.
    """
    fields = derive_repo_fields(repo_root)
    parse = load_state_block(repo_root, contract_path)
    description = parse_description(repo_root)

    sources: dict[str, str] = {}
    if (repo_root / "README.md").exists():
        sources["readme"] = "README.md"
    if parse.source is not None:
        sources["contract"] = str(parse.source.relative_to(repo_root))
    if description.source is not None:
        sources["description"] = str(description.source.relative_to(repo_root))
    manifest = next((name for name in _MANIFEST_FILES if (repo_root / name).exists()), None)
    if manifest is not None:
        sources["manifest"] = manifest

    work_id = str(fields["id"]) if fields["id"] else repo_root.name
    name = str(fields["name"]) if fields["name"] else repo_root.name
    tags = [tag for tag in _as_list(fields["tags"]) if isinstance(tag, str)]
    links = [link for link in _as_list(fields["links"]) if isinstance(link, Link)]

    # Override-class fields the ingest computes: the recorded defaults are the
    # merge engine's baseline for telling a judgment from a derivation.
    derived_defaults: dict[str, Any] = {"id": work_id, "name": name}
    if fields["created"] is not None:
        derived_defaults["created"] = fields["created"]
    if tags:
        derived_defaults["tags"] = list(tags)
    if links:
        derived_defaults["links"] = [
            link.model_dump(mode="json", exclude_none=True) for link in links
        ]
    if description.short is not None:
        derived_defaults["short_description"] = description.short
    if description.substantive:
        derived_defaults["substantive_description"] = list(description.substantive)

    provenance = KeisakuProvenance(
        generated_at=datetime.now().isoformat(timespec="seconds"),
        generator_version=str(SPEC_VERSION),
        sources=sources,
        derived_defaults=derived_defaults,
        contract_issues=[*parse.issues, *description.issues],
    )
    return WorkRecord(
        id=work_id,
        name=name,
        tags=tags,
        repo=_opt_str(fields["repo"]),
        license=_opt_str(fields["license"]),
        links=links,
        short_description=description.short,
        substantive_description=list(description.substantive),
        tech_stack=_opt_str(fields["tech_stack"]),
        created=_opt_str(fields["created"]),
        last_updated=_opt_str(fields["last_updated"]),
        state=parse.block,
        provenance=provenance,
    )


def _as_list(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _opt_str(value: object) -> str | None:
    return value if isinstance(value, str) else None
