"""The refresh loop: derive, parse, merge, write.

`derive_record` runs the three harvesters over a project root and assembles
the fully derived record: cold facts, the descriptions, and the live hot
layer, with every override-class default recorded. `refresh_repo` merges that
with the state file on disk and, when asked, writes it back. `refresh_all`
walks the manifest and does so for every writable project.

The derived record carries the live hot layer (`state`) in memory; the state
file never does. What a refresh persists is cold facts and judgments. A
`read_only` project is derived and never written.
"""

from collections.abc import Sequence
from contextlib import nullcontext
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from keisaku import clock
from keisaku.ingest.closeout import load_state_block
from keisaku.ingest.description import parse_description
from keisaku.ingest.repo import derive_repo_fields, repo_issues
from keisaku.manifest import MISSING, KeisakuManifest, ProjectEntry, folder_id
from keisaku.merge import merge
from keisaku.models import SPEC_VERSION, KeisakuProvenance, Link, WorkRecord
from keisaku.statefile import (
    read_state_file,
    read_state_for_rewrite,
    state_edit,
    state_file_path,
    write_state_file,
    write_state_file_if_changed,
)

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
        sources["contract"] = str(
            parse.source.relative_to(repo_root)
            if parse.source.is_relative_to(repo_root)
            else parse.source
        )
    if description.source is not None:
        sources["description"] = str(description.source.relative_to(repo_root))
    manifest = next((name for name in _MANIFEST_FILES if (repo_root / name).exists()), None)
    if manifest is not None:
        sources["manifest"] = manifest

    work_id = folder_id(repo_root)
    name = str(fields["name"]) if fields["name"] else repo_root.name
    # A name that fell back to the folder's, and a `created` left absent by a
    # shallow clone, are flagged, so neither is silent.
    ingest_issues = repo_issues(repo_root)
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
        generated_at=clock.stamp(),
        generator_version=str(SPEC_VERSION),
        sources=sources,
        derived_defaults=derived_defaults,
        contract_issues=[*parse.issues, *description.issues, *ingest_issues],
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


def derive_entry_record(entry: ProjectEntry, root: Path | None = None) -> WorkRecord:
    """The derived record for a manifest entry: `derive_record` at the
    entry's root (or `root`, when the caller has already resolved it), with
    the entry's declared `id` as the derived id, recorded as the id's
    default. A declaration is a source, like the folder it replaces: the
    merge tells it from an id a person judged in the state file, so a
    changed declaration reaches the record at the next refresh while a
    judgment still beats it.

    A state file written before declarations were recorded this way holds
    the declared id with the folder's id as its default, which reads as a
    judgment. While the declaration is unchanged the next refresh records
    it as the default and the record heals; once the declaration has
    changed, the record keeps the earlier id, the reads flag it
    (`declared-id-not-carried`), and `keisaku set ID id null --path FOLDER`
    gives it its declared id."""
    derived = derive_record(root or entry.root(), entry.contract_path)
    if entry.id is None or derived.provenance is None:
        return derived
    provenance = derived.provenance
    defaults = {**provenance.derived_defaults, "id": entry.id}
    return derived.model_copy(
        update={
            "id": entry.id,
            "provenance": provenance.model_copy(update={"derived_defaults": defaults}),
        }
    )


def resolve_repo_root(start: Path) -> Path:
    """Walk up from `start` to the nearest folder containing `.git`; else `start`."""
    start = start.resolve()
    for candidate in (start, *start.parents):
        if (candidate / ".git").exists():
            return candidate
    return start


def refresh_repo(
    repo_root: Path, *, write: bool, contract_path: Path | None = None
) -> list[WorkRecord]:
    """Derive and merge one project's records; persist only when `write` is
    set. With `write` unset this is a pure read: the merge sees the state
    file's judgments, and nothing on disk changes."""
    path = state_file_path(repo_root)
    derived = derive_record(repo_root, contract_path)
    with state_edit(path) if write else nullcontext():
        existing = (read_state_for_rewrite if write else read_state_file)(path)
        merged = merge(existing, [derived])
        if write:
            write_state_file(path, merged)
    return merged


def run_refresh(repo_root: Path) -> list[WorkRecord]:
    """Regenerate `repo_root`'s `.keisaku.json` under the merge discipline.
    Returns the merged records as derived, the live hot layer included,
    which a read-back of the file would not carry.
    """
    return refresh_repo(repo_root, write=True)


@dataclass
class RefreshReport:
    """What `refresh_all` did: the state files it wrote, the entries that
    failed (path, reason) and were left as they were, the roots skipped
    because no git repository resolves for them, and the read-only roots it
    did not write into."""

    written: list[Path] = field(default_factory=list)
    failed: list[tuple[Path, str]] = field(default_factory=list)
    no_git: list[Path] = field(default_factory=list)
    read_only: list[Path] = field(default_factory=list)


# The git-derived dates: a derivation that finds nothing must never null a
# date the state file already knows.
_GIT_DATES = ("created", "last_updated")


def _keep_known_git_dates(
    merged: list[WorkRecord], prior: dict[str, Any] | None, *, history_found: bool
) -> list[WorkRecord]:
    """The derived record (`merged[0]`) with any null git date restored from
    the same-id record on disk, when the walk found no history.

    When the walk did find history (`created` derived), a null
    `last_updated` is the truth: `last_updated` skips bookkeeping commits, so
    it is null when only bookkeeping ever landed, and restoring a known date
    would pin a bookkeeping date forever. `history_found` is read off the
    derivation, before the merge; an authored `created` is an override and
    survives the merge regardless.
    """
    first, rest = merged[0], merged[1:]
    match = next(
        (w for w in (prior or {}).get("works") or [] if w.get("id") == first.id),
        None,
    )
    if match is not None and not history_found:
        kept = {
            name: match[name]
            for name in _GIT_DATES
            if getattr(first, name) is None and match.get(name)
        }
        if kept:
            first = first.model_copy(update=kept)
    return [first, *rest]


def refresh_all(
    manifest: KeisakuManifest, entries: Sequence[ProjectEntry] | None = None
) -> RefreshReport:
    """Re-derive every writable manifest project from its own files and write
    each one's `.keisaku.json`, only where the content changed
    (`generated_at` aside). A declared `id` is seated, so a project with no
    state file yet gets its declared id. `entries`, when given, limits the
    walk to those of the manifest's projects; the read-only checks still
    consult the whole manifest.

    Guarded per entry: a read-only project, or one whose state file would
    land inside a read-only project's folder, is skipped and reported; a
    missing root is skipped; a root that is not a folder, or cannot be read,
    is reported as failed; a root with no git repository is skipped and
    reported, because its derivation would null the persisted git facts; a
    null git date never overwrites a known one; and an entry that raises (an
    unreadable state file, a broken source) is reported and left untouched
    while the rest refresh.
    """
    report = RefreshReport()
    for entry in manifest.projects if entries is None else entries:
        root = entry.root()
        if entry.read_only or manifest.read_only_source(state_file_path(root)) is not None:
            report.read_only.append(root)
            continue
        problem = entry.root_problem()
        if problem == MISSING:
            continue
        if problem is not None:
            report.failed.append((root, f"unusable project folder: {problem}"))
            continue
        root = root.resolve()
        if not (resolve_repo_root(root) / ".git").exists():
            report.no_git.append(root)
            continue
        path = state_file_path(root)
        try:
            derived = derive_entry_record(entry, root)
            with state_edit(path):
                prior = read_state_for_rewrite(path)
                merged = _keep_known_git_dates(
                    merge(prior, [derived]), prior, history_found=derived.created is not None
                )
                if write_state_file_if_changed(path, merged):
                    report.written.append(path)
        except (ValueError, OSError) as exc:  # JSONDecodeError and ValidationError included
            report.failed.append((path, f"{type(exc).__name__}: {exc}"))
    return report
