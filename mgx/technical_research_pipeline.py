"""Persisted technical-hypothesis intake and analyst-controlled MIEDS assembly.

The discovery path replays journaled provider records through the canonical
GFIMAC source-health and fusion gates. Conversion to a MIEDS opportunity is
strictly analyst-authored: prices, entry map, score, trigger confirmation and
counter-evidence review are never invented here.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

from mgx.gfimac import FreshnessPolicy
from mgx.mieds import Opportunity
from mgx.mieds_opportunity_builder import (
    OpportunityAssemblyResult,
    assemble_persisted_opportunity,
    persist_opportunity_assembly,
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


class TechnicalResearchPipelineError(ValueError):
    """Persisted technical research cannot safely advance to MIEDS assembly."""


@dataclass(frozen=True)
class TechnicalResearchIntake:
    snapshot: PersistedEvidenceSnapshot
    generation: HypothesisGenerationReport
    human_review_required: bool = True
    execution_allowed: bool = False


@dataclass(frozen=True)
class TechnicalResearchAssembly:
    hypothesis: StructureHypothesis
    assembly: OpportunityAssemblyResult
    reviewer_ref: str
    counter_evidence_reviewed: bool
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
    except (PersistedEvidenceError, HypothesisGenerationError) as exc:
        raise TechnicalResearchPipelineError("persisted_technical_discovery_failed") from exc
    return TechnicalResearchIntake(snapshot=snapshot, generation=report)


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
    if not isinstance(supporting_record_ids, tuple) or not isinstance(counter_record_ids, tuple):
        raise TechnicalResearchPipelineError("evidence_ids_must_be_tuples")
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
    )


def persist_technical_research_assembly(store, result: TechnicalResearchAssembly):
    """Persist the MIEDS DISCOVERED lifecycle event; reviewer_ref is attribution only."""
    if not isinstance(result, TechnicalResearchAssembly):
        raise TechnicalResearchPipelineError("technical_research_assembly_required")
    if result.execution_allowed or not result.human_review_required:
        raise TechnicalResearchPipelineError("assembly_authority_invariant_failed")
    return persist_opportunity_assembly(
        store, result.assembly, actor_ref=result.reviewer_ref,
    )
