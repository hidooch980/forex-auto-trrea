"""Persisted technical-hypothesis intake and analyst-controlled MIEDS assembly.

The discovery path replays journaled provider records through the canonical
GFIMAC source-health and fusion gates. Conversion to a MIEDS opportunity is
strictly analyst-authored: prices, entry map, score, trigger confirmation and
counter-evidence review are never invented here.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from typing import Mapping

from mgx.gfimac import FreshnessPolicy
from mgx.mieds import Opportunity
from mgx.mieds_opportunity_builder import (
    OpportunityAssemblyResult,
    assemble_persisted_opportunity,
)
from mgx.persisted_evidence_intake import (
    PersistedEvidenceError,
    PersistedEvidenceSnapshot,
    build_persisted_evidence_snapshot,
)
from mgx.session_calendar import SessionDefinition
from mgx.technical_hypothesis_generator import (
    HypothesisGenerationError,
    HypothesisGenerationReport,
    StructureHypothesis,
    generate_structure_hypotheses,
)
from mgx.structural_hypothesis import (
    StructuralHypothesisError,
    StructuralHypothesisReport,
    generate_structural_hypotheses_from_snapshot,
)


class TechnicalResearchPipelineError(ValueError):
    """Persisted technical research cannot safely advance to MIEDS assembly."""


@dataclass(frozen=True)
class TechnicalResearchIntake:
    snapshot: PersistedEvidenceSnapshot
    generation: HypothesisGenerationReport
    structural_generation: StructuralHypothesisReport | None = None
    human_review_required: bool = True
    execution_allowed: bool = False


@dataclass(frozen=True)
class TechnicalResearchAssembly:
    hypothesis: StructureHypothesis
    assembly: OpportunityAssemblyResult
    reviewer_ref: str
    counter_evidence_reviewed: bool
    evidence_hash: str
    snapshot_as_of_utc: str
    snapshot_record_ids: tuple[str, ...]
    related_structural_hypothesis_ids: tuple[str, ...] = ()
    human_review_required: bool = True
    execution_allowed: bool = False


def discover_persisted_structure_hypotheses(
    store,
    *,
    symbol: str,
    asset_class: str,
    market_scope: str,
    policies: Mapping[str, FreshnessPolicy],
    as_of_utc: str,
    pivot_left: int = 2,
    pivot_right: int = 2,
) -> TechnicalResearchIntake:
    """Load canonical journal records, fuse them, then derive structure hypotheses."""
    structural_report = None
    try:
        snapshot = build_persisted_evidence_snapshot(
            store,
            symbol=symbol,
            asset_class=asset_class,
            market_scope=market_scope,
            categories=("ohlc_candles",),
            policies=policies,
            as_of_utc=as_of_utc,
        )
        if snapshot.disposition != "READY_FOR_ANALYST_ASSEMBLY":
            report = HypothesisGenerationReport(
                instrument_id=symbol,
                timeframe=None,
                as_of_utc=snapshot.as_of_utc,
                input_record_count=len(snapshot.records),
                confirmed_pivot_count=0,
                hypotheses=(),
                status=snapshot.disposition,
                reasons=snapshot.reasons,
            )
        else:
            report = generate_structure_hypotheses(
                snapshot, pivot_left=pivot_left, pivot_right=pivot_right,
            )
            structural_report = generate_structural_hypotheses_from_snapshot(
                snapshot, pivot_left=pivot_left, pivot_right=pivot_right,
            )
    except (PersistedEvidenceError, HypothesisGenerationError, StructuralHypothesisError) as exc:
        raise TechnicalResearchPipelineError("persisted_technical_discovery_failed") from exc
    return TechnicalResearchIntake(
        snapshot=snapshot, generation=report, structural_generation=structural_report,
    )


def assemble_structure_hypothesis_for_mieds(
    store,
    intake: TechnicalResearchIntake,
    hypothesis: StructureHypothesis,
    analyst_draft: Opportunity,
    *,
    supporting_record_ids: tuple[str, ...],
    counter_record_ids: tuple[str, ...],
    counter_evidence_reviewed: bool,
    reviewer_ref: str,
    session_definitions: tuple[SessionDefinition, ...],
    now_utc: str,
    trigger_confirmed: bool,
    max_age_seconds: int = 300,
) -> TechnicalResearchAssembly:
    """Bind one generated hypothesis to an analyst-authored MIEDS opportunity.

    The analyst must explicitly attest that a counter-case was reviewed.
    An empty counter_record_ids tuple is permitted only as an explicit reviewed
    finding of no qualifying counter-record in this snapshot. reviewer_ref is
    an audit attribution label, not an authenticated identity.
    """
    if not isinstance(intake, TechnicalResearchIntake):
        raise TechnicalResearchPipelineError("technical_research_intake_required")
    if intake.execution_allowed or not intake.human_review_required:
        raise TechnicalResearchPipelineError("intake_authority_invariant_failed")
    if intake.snapshot.disposition != "READY_FOR_ANALYST_ASSEMBLY":
        raise TechnicalResearchPipelineError("persisted_snapshot_not_ready")
    if hypothesis not in intake.generation.hypotheses:
        raise TechnicalResearchPipelineError("hypothesis_not_in_generation_report")
    try:
        canonical_generation = generate_structure_hypotheses(intake.snapshot)
        canonical_structural_generation = generate_structural_hypotheses_from_snapshot(
            intake.snapshot
        )
    except (HypothesisGenerationError, StructuralHypothesisError) as exc:
        raise TechnicalResearchPipelineError("persisted_snapshot_replay_failed") from exc
    if hypothesis not in canonical_generation.hypotheses:
        raise TechnicalResearchPipelineError("hypothesis_not_reproduced_from_snapshot")
    if not isinstance(analyst_draft, Opportunity):
        raise TechnicalResearchPipelineError("analyst_authored_mieds_draft_required")
    if analyst_draft.opportunity_id != hypothesis.hypothesis_id:
        raise TechnicalResearchPipelineError("opportunity_hypothesis_identity_mismatch")
    if analyst_draft.instrument_id != hypothesis.instrument_id:
        raise TechnicalResearchPipelineError("opportunity_instrument_mismatch")
    if analyst_draft.direction != hypothesis.direction:
        raise TechnicalResearchPipelineError("opportunity_direction_mismatch")
    if analyst_draft.setup_type != hypothesis.setup_type:
        raise TechnicalResearchPipelineError("opportunity_setup_type_mismatch")
    if analyst_draft.entry_timeframe != hypothesis.timeframe:
        raise TechnicalResearchPipelineError("opportunity_timeframe_mismatch")
    if analyst_draft.entry_map is None or analyst_draft.entry_map.side != hypothesis.direction:
        raise TechnicalResearchPipelineError("analyst_entry_map_direction_mismatch")
    if hypothesis.invalidation_condition not in analyst_draft.invalidation_conditions:
        raise TechnicalResearchPipelineError("hypothesis_invalidation_not_preserved")
    if not isinstance(counter_evidence_reviewed, bool) or counter_evidence_reviewed is not True:
        raise TechnicalResearchPipelineError("explicit_counter_evidence_review_required")
    if not isinstance(reviewer_ref, str) or not reviewer_ref.strip():
        raise TechnicalResearchPipelineError("reviewer_attribution_required")
    if (not isinstance(supporting_record_ids, tuple) or not isinstance(counter_record_ids, tuple)
            or any(not isinstance(item, str) or not item.strip()
                   for item in supporting_record_ids + counter_record_ids)
            or len(supporting_record_ids) != len(set(supporting_record_ids))
            or len(counter_record_ids) != len(set(counter_record_ids))):
        raise TechnicalResearchPipelineError("evidence_ids_must_be_unique_nonempty_string_tuples")
    if not set(hypothesis.supporting_record_ids).issubset(set(supporting_record_ids)):
        raise TechnicalResearchPipelineError("generated_supporting_records_must_be_preserved")
    try:
        assembly = assemble_persisted_opportunity(
            store,
            intake.snapshot,
            analyst_draft,
            supporting_record_ids=supporting_record_ids,
            counter_record_ids=counter_record_ids,
            session_definitions=session_definitions,
            now_utc=now_utc,
            trigger_confirmed=trigger_confirmed,
            max_age_seconds=max_age_seconds,
        )
    except (ValueError, TypeError) as exc:
        raise TechnicalResearchPipelineError("mieds_persisted_assembly_rejected") from exc
    if assembly.execution_allowed or not assembly.human_review_required:
        raise TechnicalResearchPipelineError("mieds_assembly_authority_invariant_failed")
    return TechnicalResearchAssembly(
        hypothesis=hypothesis,
        assembly=assembly,
        reviewer_ref=reviewer_ref.strip(),
        counter_evidence_reviewed=True,
        evidence_hash=intake.snapshot.fusion.evidence_hash,
        snapshot_as_of_utc=intake.snapshot.as_of_utc,
        snapshot_record_ids=intake.snapshot.record_ids,
        related_structural_hypothesis_ids=tuple(sorted(
            item.hypothesis_id for item in canonical_structural_generation.hypotheses
        )),
    )


def persist_technical_research_assembly(store, result: TechnicalResearchAssembly):
    """Atomically append lifecycle and counter-review attestation as one Phase 3 event.

    The reviewer reference is an attribution label only. The event preserves
    the explicit counter-review attestation, both evidence sets and the exact
    GFIMAC evidence hash in the same append-only journal record.
    """
    if not isinstance(result, TechnicalResearchAssembly):
        raise TechnicalResearchPipelineError("technical_research_assembly_required")
    if result.execution_allowed or not result.human_review_required:
        raise TechnicalResearchPipelineError("assembly_authority_invariant_failed")
    if (not isinstance(result.hypothesis, StructureHypothesis)
            or not isinstance(result.assembly, OpportunityAssemblyResult)
            or result.assembly.execution_allowed
            or not result.assembly.human_review_required
            or result.counter_evidence_reviewed is not True
            or not isinstance(result.reviewer_ref, str) or not result.reviewer_ref.strip()
            or not isinstance(result.evidence_hash, str) or len(result.evidence_hash) != 64
            or not isinstance(result.snapshot_record_ids, tuple)
            or len(result.snapshot_record_ids) != len(set(result.snapshot_record_ids))
            or not isinstance(result.related_structural_hypothesis_ids, tuple)
            or len(result.related_structural_hypothesis_ids) != len(set(result.related_structural_hypothesis_ids))):
        raise TechnicalResearchPipelineError("assembly_audit_manifest_invalid")
    try:
        journal = store.phase3
    except AttributeError as exc:
        raise TechnicalResearchPipelineError("phase3_journal_unavailable") from exc

    opportunity = result.assembly.opportunity
    # Persist the exact point-in-time GFIMAC evidence manifest alongside the
    # hypothesis and analyst counter-review attestation.
    evidence_ids = tuple(sorted(
        item.evidence_id for item in
        opportunity.supporting_evidence + opportunity.contradictory_evidence
    ))
    payload = {
        "schema_version": "mgx.technical_research_assembly.v1",
        "opportunity_id": opportunity.opportunity_id,
        "lifecycle": {
            "previous_state": None,
            "new_state": "DISCOVERED",
            "occurred_at_utc": result.assembly.session_snapshot.as_of_utc,
            "reason": "persisted_technical_hypothesis_assembled_for_mieds",
            "evidence_ids": list(evidence_ids),
        },
        "hypothesis": {
            "hypothesis_id": result.hypothesis.hypothesis_id,
            "instrument_id": result.hypothesis.instrument_id,
            "market_scope": result.hypothesis.market_scope,
            "timeframe": result.hypothesis.timeframe,
            "direction": result.hypothesis.direction,
            "setup_type": result.hypothesis.setup_type,
            "break_time_utc": result.hypothesis.break_time_utc,
            "pivot_time_utc": result.hypothesis.pivot_time_utc,
            "pivot_price": result.hypothesis.pivot_price,
            "supporting_record_ids": list(result.hypothesis.supporting_record_ids),
        },
        "supporting_record_ids": [
            item.evidence_id for item in opportunity.supporting_evidence
        ],
        "counter_evidence_record_ids": [
            item.evidence_id for item in opportunity.contradictory_evidence
        ],
        "counter_evidence_reviewed": result.counter_evidence_reviewed,
        "reviewer_ref": result.reviewer_ref,
        "recorded_snapshot_as_of_utc": result.snapshot_as_of_utc,
        "snapshot_record_ids": list(result.snapshot_record_ids),
        "related_structural_hypothesis_ids": list(result.related_structural_hypothesis_ids),
        "gfimac_evidence_hash": result.evidence_hash,
        "human_review_required": True,
        "execution_allowed": False,
    }
    identity = hashlib.sha256(json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")).hexdigest()
    return journal.append(
        event_id=f"mgx-technical-research-{identity[:32]}",
        event_type="analysis_run",
        subject_id=opportunity.opportunity_id,
        actor_ref=result.reviewer_ref,
        recorded_at_utc=result.assembly.session_snapshot.as_of_utc,
        idempotency_key=f"mgx-technical-research:{identity}",
        payload=payload,
    )
