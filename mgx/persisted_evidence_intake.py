"""Point-in-time, store-backed evidence intake for MGX research.

This layer prepares auditable evidence snapshots. It deliberately does not
invent MIEDS opportunities, create trade signals, or grant execution authority.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Mapping

from mgx.gfimac import (
    DataRecord,
    FreshnessPolicy,
    FusionResult,
    SourceStatus,
)


class PersistedEvidenceError(ValueError):
    """Invalid persisted-evidence intake request or store response."""


@dataclass(frozen=True)
class PersistedEvidenceSnapshot:
    symbol: str
    asset_class: str
    market_scope: str
    as_of_utc: str
    requested_categories: tuple[str, ...]
    record_ids: tuple[str, ...]
    records: tuple[DataRecord, ...]
    source_ids: tuple[str, ...]
    source_revisions: tuple[tuple[str, int], ...]
    source_health_states: tuple[tuple[str, str], ...]
    fusion: FusionResult | None
    disposition: str
    reasons: tuple[str, ...]
    human_review_required: bool = True
    execution_allowed: bool = False


def _utc(value: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise PersistedEvidenceError("as_of_utc_required")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise PersistedEvidenceError("as_of_utc_invalid") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise PersistedEvidenceError("as_of_utc_must_be_utc")
    return parsed.astimezone(timezone.utc)


def build_persisted_evidence_snapshot(
    store,
    *,
    symbol: str,
    asset_class: str,
    market_scope: str,
    categories: tuple[str, ...],
    policies: Mapping[str, FreshnessPolicy],
    as_of_utc: str,
    conflict_tolerance: Mapping[str, float] | None = None,
    time_tolerance_seconds: Mapping[str, int] | None = None,
) -> PersistedEvidenceSnapshot:
    """Fuse only journal-persisted records matching one explicit market scope.

    Source contract, health and revision are resolved at the same fixed
    point-in-time cutoff used for replay and fusion. Caller-supplied raw
    records or caller-supplied source-health maps are never accepted.
    """
    cutoff = _utc(as_of_utc)
    canonical_cutoff = cutoff.isoformat().replace("+00:00", "Z")
    for name, value in (("symbol", symbol), ("asset_class", asset_class),
                        ("market_scope", market_scope)):
        if not isinstance(value, str) or not value.strip() or value == "UNSPECIFIED":
            raise PersistedEvidenceError(f"{name}_must_be_explicit")
    if (not isinstance(categories, tuple) or not categories
            or any(not isinstance(item, str) or not item.strip() for item in categories)
            or len(categories) != len(set(categories))):
        raise PersistedEvidenceError("categories_must_be_unique_nonempty_tuple")
    if not isinstance(policies, Mapping):
        raise PersistedEvidenceError("freshness_policies_must_be_mapping")
    for category in categories:
        policy = policies.get(category)
        if not isinstance(policy, FreshnessPolicy) or policy.category != category:
            raise PersistedEvidenceError("freshness_policy_missing_or_mismatched:" + category)
        policy.validate()

    registry, health, revisions = store.gfimac_snapshot_details(as_of_utc=canonical_cutoff)
    records = store.load_provider_records(as_of_utc=canonical_cutoff)
    if not isinstance(records, tuple) or any(not isinstance(row, DataRecord) for row in records):
        raise PersistedEvidenceError("store_returned_invalid_persisted_records")
    selected = tuple(
        row for row in records
        if row.symbol == symbol and row.asset_class == asset_class
        and row.market_scope == market_scope and row.category in categories
    )
    source_ids = tuple(sorted({row.source_id for row in selected}))
    revision_rows = []
    health_rows = []
    reasons = []
    for source_id in source_ids:
        try:
            source = registry.get(source_id)
        except (KeyError, ValueError, TypeError):
            reasons.append("source_not_registered:" + source_id)
            continue
        revision = revisions.get(source_id)
        state = health.get(source_id, "SOURCE_HEALTH_MISSING")
        if revision is None:
            reasons.append("source_revision_missing:" + source_id)
        else:
            revision_rows.append((source_id, revision))
        health_rows.append((source_id, state))
        if source.status is not SourceStatus.REVIEWED:
            reasons.append("source_not_reviewed:" + source_id)
        if state != "RECENT_SUCCESS_REPORTED":
            reasons.append("source_health_not_recent_success:" + source_id)

    base = dict(
        symbol=symbol,
        asset_class=asset_class,
        market_scope=market_scope,
        as_of_utc=canonical_cutoff,
        requested_categories=categories,
        record_ids=tuple(sorted(row.record_id for row in selected)),
        records=tuple(sorted(selected, key=lambda row: row.record_id)),
        source_ids=source_ids,
        source_revisions=tuple(sorted(revision_rows)),
        source_health_states=tuple(sorted(health_rows)),
        human_review_required=True,
        execution_allowed=False,
    )
    if not selected:
        return PersistedEvidenceSnapshot(
            **base, fusion=None, disposition="INSUFFICIENT_DATA",
            reasons=("no_persisted_records_match_requested_scope",),
        )
    if reasons:
        return PersistedEvidenceSnapshot(
            **base, fusion=None, disposition="BLOCKED",
            reasons=tuple(sorted(set(reasons))),
        )

    fusion = store.fuse_evidence(
        selected,
        policies={category: policies[category] for category in categories},
        as_of_utc=canonical_cutoff,
        conflict_tolerance=conflict_tolerance,
        time_tolerance_seconds=time_tolerance_seconds,
    )
    all_ids = {row.record_id for row in selected}
    accepted = set(fusion.accepted_record_ids)
    warned = set(fusion.warning_record_ids)
    rejected = set(fusion.rejected_record_ids)
    if fusion.conflicts or warned:
        disposition = "WAIT_REVIEW_REQUIRED"
        result_reasons = ("evidence_conflict_or_quality_warning",)
    elif rejected or accepted != all_ids:
        disposition = "BLOCKED"
        result_reasons = ("one_or_more_persisted_records_not_accepted",)
    else:
        disposition = "READY_FOR_ANALYST_ASSEMBLY"
        result_reasons = ()
    return PersistedEvidenceSnapshot(
        **base,
        fusion=fusion,
        disposition=disposition,
        reasons=result_reasons,
    )
