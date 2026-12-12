"""The derived and editorial merge: the three-class engine.

Regeneration is a total function with no per-file judgment, driven by the
ownership map introspected from the record's own field declarations:

- **derived**: the fresh value wins, unconditionally. Hand edits are
  overwritten by design.
- **editorial**: the existing value carries forward verbatim,
  unconditionally. Ingests never touch it; it is absent until judged.
- **override**: judgment is detected against recorded defaults.
  `_keisaku.derived_defaults` always records what the ingest computed. An
  existing value equal to its previously recorded default is yesterday's
  derivation, and the fresh value replaces it. An existing value that differs
  is a judgment: it carries forward, and the fresh default lands in
  `derived_defaults` beside it, so the drift between judgment and evidence
  stays visible. There is no separate override flag to maintain.

A prior record with no recorded defaults (one written by hand, or by an
editorial write before any refresh) has no baseline. An existing value that
differs from the fresh derivation is then treated as an override: the merge
errs toward never destroying a person's judgment.

Records match by id, keyed on the *recorded default* id, so an id override
does not orphan its record: the default keeps naming what the ingest derives
while the override names what the person chose. Prior records with no derived
counterpart carry forward verbatim, because they are someone's data and
destroying an unmatched record is the one unforgivable merge behaviour. Fresh
records with no prior counterpart pass through unchanged.
"""

from typing import Any

from keisaku.models import (
    Ownership,
    WorkRecord,
    field_key,
    is_empty_declaration,
    ownership_map,
)


def _prior_derived_defaults(prior: dict[str, Any]) -> dict[str, Any]:
    """A prior record's recorded defaults: empty when it records none (no
    `_keisaku`, or none there); ValueError when either is there but not a
    mapping, an empty list included, which is a wrong type and not an
    absence."""
    provenance = prior.get("_keisaku")
    if provenance is None:
        return {}
    if not isinstance(provenance, dict):
        raise ValueError(f"record {prior.get('id', '?')!r}: _keisaku is not a mapping")
    defaults = provenance.get("derived_defaults")
    if defaults is None:
        return {}
    if not isinstance(defaults, dict):
        raise ValueError(f"record {prior.get('id', '?')!r}: derived_defaults is not a mapping")
    return defaults


def _default_id(work: dict[str, Any]) -> Any:
    """The id the ingest derived for a prior record: its recorded default when
    one exists, else its record id."""
    return _prior_derived_defaults(work).get("id", work.get("id"))


def merge_record(prior: dict[str, Any] | None, derived: WorkRecord) -> WorkRecord:
    """Merge one on-disk record (hand edits included) with its freshly derived
    counterpart. With no prior record the derived record passes through
    unchanged, editorial fields absent until judged.

    Reads the raw prior dict because the editorial surface is whatever is
    actually in the file.
    """
    if prior is None:
        return derived
    prior_defaults = _prior_derived_defaults(prior)

    # Work in serialized form so prior (raw JSON) and fresh compare like for
    # like, then re-validate: the merged record is a model, not a patched dict.
    data = derived.model_dump(mode="json", by_alias=True)

    for field_name, ownership in ownership_map().items():
        if ownership is Ownership.DERIVED:
            continue  # the fresh value stands; hand edits are overwritten by design
        key = field_key(field_name)
        prior_value = prior.get(key)
        if prior_value is None or is_empty_declaration(prior_value):
            continue  # nothing was ever judged here

        if ownership is Ownership.EDITORIAL:
            data[key] = prior_value
        else:  # Ownership.OVERRIDE
            baseline = prior_defaults.get(key, data[key])
            if prior_value != baseline:
                data[key] = prior_value  # a judgment beats the derived default

    return WorkRecord.model_validate(data)


def merge(
    existing_envelope: dict[str, Any] | None, derived_records: list[WorkRecord]
) -> list[WorkRecord]:
    """Merge a project's freshly derived records with its on-disk envelope.

    Raises ValueError, before merging anything, when an entry in the
    envelope is not a record or its provenance is not a mapping.

    Output order: derived records first (merged with their id-keyed prior
    where one exists), then unmatched prior records carried forward verbatim.

    Single-record fallback: when the file holds exactly one record, the ingest
    derived exactly one, and no id match landed (a judged id on a record with
    no recorded defaults), the pair merges positionally, so a judged id can
    never split one work into two records.
    """
    prior_works: list[dict[str, Any]] = (existing_envelope or {}).get("works") or []
    for work in prior_works:
        # A raw entry the merge cannot read stops the merge: the caller keeps
        # the file as it is rather than rewrite someone's records around it.
        if not isinstance(work, dict):
            raise ValueError(f"a state-file entry is not a record: {work!r:.40}")
        _prior_derived_defaults(work)
    pairs: dict[int, dict[str, Any]] = {}
    used: set[int] = set()

    for d_index, derived in enumerate(derived_records):
        for p_index, work in enumerate(prior_works):
            if p_index not in used and _default_id(work) == derived.id:
                pairs[d_index] = work
                used.add(p_index)
                break

    if not pairs and len(derived_records) == 1 and len(prior_works) == 1:
        pairs[0] = prior_works[0]
        used.add(0)

    merged = [
        merge_record(pairs.get(index), derived) for index, derived in enumerate(derived_records)
    ]
    merged.extend(
        WorkRecord.model_validate(work)
        for index, work in enumerate(prior_works)
        if index not in used
    )
    return merged
