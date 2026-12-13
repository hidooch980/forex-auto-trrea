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
    freshness_policies: tuple[tuple[str, FreshnessPolicy], ...] = ()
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
    snapshot: PersistedEvidenceSnapshot
    trigger_confirmed: bool
    freshness_policies: tuple[tuple[str, FreshnessPolicy], ...]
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
        freshness_policies=tuple(sorted(policies.items())),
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
        snapshot=intake.snapshot,
        trigger_confirmed=trigger_confirmed,
        freshness_policies=intake.freshness_policies,
        related_structural_hypothesis_ids=tuple(sorted(
            item.hypothesis_id for item in canonical_structural_generation.hypotheses
        )),
    )



def build_mieds_research_context(
    result: TechnicalResearchAssembly,
    *,
    surveillance_state_by_opportunity: Mapping[str, str],
    max_age_seconds: int = 300,
):
    """Create the central-core MIEDS context from a validated GFIMAC-backed assembly.

    This is a pure adapter: it does not persist, rank, approve, or execute.
    Surveillance is required as an explicit caller-supplied attestation and is
    never inferred from the technical snapshot.
    """
    from mgx.orchestrator import MiedsResearchContext

    if not isinstance(result, TechnicalResearchAssembly):
        raise TechnicalResearchPipelineError("technical_research_assembly_required")
    snapshot = result.snapshot
    opportunity = result.assembly.opportunity
    if (result.execution_allowed or not result.human_review_required
            or result.assembly.execution_allowed
            or not result.assembly.human_review_required
            or result.counter_evidence_reviewed is not True
            or not isinstance(result.reviewer_ref, str) or not result.reviewer_ref.strip()):
        raise TechnicalResearchPipelineError("mieds_context_authority_manifest_invalid")
    if (not isinstance(snapshot, PersistedEvidenceSnapshot)
            or snapshot.disposition != "READY_FOR_ANALYST_ASSEMBLY"
            or snapshot.execution_allowed
            or not snapshot.human_review_required
            or snapshot.fusion is None
            or snapshot.fusion.status != "VALID"
            or snapshot.fusion.warning_record_ids
            or snapshot.fusion.rejected_record_ids
            or snapshot.fusion.conflicts
            or result.evidence_hash != snapshot.fusion.evidence_hash
            or result.snapshot_record_ids != snapshot.record_ids
            or result.snapshot_as_of_utc != snapshot.as_of_utc):
        raise TechnicalResearchPipelineError("mieds_context_gfimac_snapshot_not_valid")
    if (not isinstance(surveillance_state_by_opportunity, Mapping)
            or set(surveillance_state_by_opportunity) != {opportunity.opportunity_id}
            or any(not isinstance(value, str) or not value.strip()
                   for value in surveillance_state_by_opportunity.values())):
        raise TechnicalResearchPipelineError("explicit_mieds_surveillance_state_required")
    evidence_rows = opportunity.supporting_evidence + opportunity.contradictory_evidence
    evidence_ids = tuple(item.evidence_id for item in evidence_rows)
    evidence_sources = {source_id for item in evidence_rows for source_id in item.source_ids}
    if (not evidence_rows or len(evidence_ids) != len(set(evidence_ids))
            or not set(evidence_ids).issubset(set(snapshot.record_ids))
            or not evidence_sources.issubset(set(snapshot.source_ids))):
        raise TechnicalResearchPipelineError("mieds_context_evidence_manifest_mismatch")
    health = dict(snapshot.source_health_states)
    revisions = dict(snapshot.source_revisions)
    if (not evidence_sources.issubset(set(health))
            or not evidence_sources.issubset(set(revisions))
            or any(health.get(source_id) != "RECENT_SUCCESS_REPORTED"
                   for source_id in evidence_sources)):
        raise TechnicalResearchPipelineError("mieds_context_source_health_or_revision_missing")
    if (isinstance(max_age_seconds, bool) or not isinstance(max_age_seconds, int)
            or max_age_seconds < 0):
        raise TechnicalResearchPipelineError("mieds_context_max_age_invalid")
    session_open = bool(result.assembly.session_snapshot.open_session_ids)
    return MiedsResearchContext(
        context_id=f"technical:{opportunity.opportunity_id}:{result.evidence_hash}",
        source_id="GFIMAC_PERSISTED_SNAPSHOT",
        dataset_id=result.evidence_hash,
        as_of_utc=snapshot.as_of_utc,
        opportunities=(opportunity,),
        trigger_confirmations=((opportunity.opportunity_id, result.trigger_confirmed),),
        source_health_states=tuple(sorted(
            (source_id, health[source_id]) for source_id in evidence_sources
        )),
        surveillance_states=tuple(sorted(surveillance_state_by_opportunity.items())),
        session_open_states=((opportunity.opportunity_id, session_open),),
        material_conflicts=tuple(conflict.conflict_key for conflict in snapshot.fusion.conflicts),
        max_age_seconds=max_age_seconds,
        gfimac_evidence_hash=result.evidence_hash,
        gfimac_fusion_result=snapshot.fusion,
        snapshot_record_ids=snapshot.record_ids,
        source_revisions=tuple(sorted(
            (source_id, revisions[source_id]) for source_id in evidence_sources
        )),
        counter_evidence_reviewed=result.counter_evidence_reviewed,
        reviewer_ref=result.reviewer_ref,
        human_review_required=True,
        execution_allowed=False,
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
            or not isinstance(result.snapshot, PersistedEvidenceSnapshot)
            or result.snapshot.disposition != "READY_FOR_ANALYST_ASSEMBLY"
            or result.snapshot.execution_allowed is not False
            or result.snapshot.human_review_required is not True
            or result.snapshot.fusion is None
            or result.snapshot.fusion.status != "VALID"
            or result.snapshot.fusion.warning_record_ids
            or result.snapshot.fusion.rejected_record_ids
            or result.snapshot.fusion.conflicts
            or result.snapshot_record_ids != result.snapshot.record_ids
            or result.snapshot_as_of_utc != result.snapshot.as_of_utc
            or result.evidence_hash != result.snapshot.fusion.evidence_hash
            or not isinstance(result.trigger_confirmed, bool)
            or not isinstance(result.freshness_policies, tuple)
            or not result.freshness_policies
            or any(not isinstance(row, tuple) or len(row) != 2
                   or not isinstance(row[0], str) or not row[0].strip()
                   or not isinstance(row[1], FreshnessPolicy)
                   or row[0] != row[1].category
                   for row in result.freshness_policies)
            or len({row[0] for row in result.freshness_policies}) != len(result.freshness_policies)
            or not isinstance(result.related_structural_hypothesis_ids, tuple)
            or len(result.related_structural_hypothesis_ids) != len(set(result.related_structural_hypothesis_ids))):
        raise TechnicalResearchPipelineError("assembly_audit_manifest_invalid")
    try:
        journal = store.phase3
    except AttributeError as exc:
        raise TechnicalResearchPipelineError("phase3_journal_unavailable") from exc

    snapshot = result.snapshot
    try:
        rebuilt_snapshot = build_persisted_evidence_snapshot(
            store,
            symbol=snapshot.symbol,
            asset_class=snapshot.asset_class,
            market_scope=snapshot.market_scope,
            categories=snapshot.requested_categories,
            policies=dict(result.freshness_policies),
            as_of_utc=snapshot.as_of_utc,
        )
    except (PersistedEvidenceError, TypeError, ValueError) as exc:
        raise TechnicalResearchPipelineError("persisted_snapshot_store_replay_failed") from exc
    if rebuilt_snapshot != snapshot:
        raise TechnicalResearchPipelineError("persisted_snapshot_store_replay_mismatch")
    try:
        canonical_generation = generate_structure_hypotheses(snapshot)
        canonical_structural_generation = generate_structural_hypotheses_from_snapshot(snapshot)
    except (HypothesisGenerationError, StructuralHypothesisError) as exc:
        raise TechnicalResearchPipelineError("persisted_snapshot_replay_failed_at_persistence") from exc
    if result.hypothesis not in canonical_generation.hypotheses:
        raise TechnicalResearchPipelineError("persisted_hypothesis_replay_mismatch")
    canonical_structural_ids = tuple(sorted(item.hypothesis_id for item in canonical_structural_generation.hypotheses))
    if result.related_structural_hypothesis_ids != canonical_structural_ids:
        raise TechnicalResearchPipelineError("structural_hypothesis_manifest_mismatch")
    if (snapshot.symbol != result.hypothesis.instrument_id
            or snapshot.asset_class != result.hypothesis.asset_class
            or snapshot.market_scope != result.hypothesis.market_scope):
        raise TechnicalResearchPipelineError("hypothesis_snapshot_scope_mismatch")

    opportunity = result.assembly.opportunity
    if (opportunity.opportunity_id != result.hypothesis.hypothesis_id
            or opportunity.instrument_id != result.hypothesis.instrument_id
            or opportunity.direction != result.hypothesis.direction
            or opportunity.setup_type != result.hypothesis.setup_type
            or opportunity.entry_timeframe != result.hypothesis.timeframe
            or opportunity.as_of_utc != snapshot.as_of_utc):
        raise TechnicalResearchPipelineError("opportunity_snapshot_identity_mismatch")
    supporting_ids = tuple(item.evidence_id for item in opportunity.supporting_evidence)
    counter_ids = tuple(item.evidence_id for item in opportunity.contradictory_evidence)
    if (not supporting_ids or len(supporting_ids) != len(set(supporting_ids))
            or len(counter_ids) != len(set(counter_ids))
            or set(supporting_ids).intersection(counter_ids)
            or set(supporting_ids).union(counter_ids).difference(snapshot.record_ids)):
        raise TechnicalResearchPipelineError("opportunity_evidence_snapshot_manifest_mismatch")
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
        "freshness_policies": [
            {
                "category": category,
                "max_age_seconds": policy.max_age_seconds,
                "future_tolerance_seconds": policy.future_tolerance_seconds,
            }
            for category, policy in result.freshness_policies
        ],
        "asset_class": snapshot.asset_class,
        "market_scope": snapshot.market_scope,
        "trigger_confirmed": result.trigger_confirmed,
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


@dataclass(frozen=True)
class TechnicalAccountResearchResult:
    """Linked technical, account-survival, ranking and final research-gate outcome."""
    technical_event: object
    research_report: object
    research_gate_event: object
    account_guard_event: object | None = None
    ranking_event: object | None = None
    human_review_required: bool = True
    execution_allowed: bool = False


def evaluate_and_persist_technical_account_research(
    store,
    result: TechnicalResearchAssembly,
    account_risk_context,
    research_packet,
    strategy_validation_report,
    pre_trade_council_envelope,
    *,
    now_utc: str,
    research_gate_event_id: str,
    idempotency_key: str,
    ranking_context,
    dq_evidence_by_opportunity,
    account_guard_event_id: str,
    account_guard_idempotency_key: str,
    ranking_event_id: str,
    ranking_idempotency_key: str,
    ranking_max_age_seconds: int,
) -> TechnicalAccountResearchResult:
    """Run the canonical Account Survival and final gate for one persisted technical assembly.

    MIEDS's pending risk/prop labels are deferred only inside the mandatory
    Account Survival path. Hard BLOCKED/VETO labels remain hard stops. The
    market snapshot, packet, strategy report, council, account context and
    account trade request must all refer to this same opportunity. The final
    research-gate event links both the ranking run and this technical event.
    """
    from datetime import datetime, timezone
    from dataclasses import replace
    from mgx.account_survival import AccountGuardError, AccountType, PermissionStatus
    from mgx.financial_intelligence_architecture import ResearchPacket, ResearchDisposition, ResearchGateResult
    from mgx.gfimac import FusionResult
    from mgx.pre_trade_council import PreTradeCouncilEnvelope
    from mgx.research_pipeline import (
        AccountRiskContext, ResearchPipelineItem, ResearchPipelineReport,
    )
    from mgx.research_opportunity_ranker import ResearchRankingContext
    from mgx.strategy_validation import StrategyValidationReport

    if not isinstance(result, TechnicalResearchAssembly):
        raise TechnicalResearchPipelineError("technical_research_assembly_required")
    if result.execution_allowed is not False or result.human_review_required is not True:
        raise TechnicalResearchPipelineError("technical_research_authority_invariant_failed")
    if not isinstance(account_risk_context, AccountRiskContext):
        raise TechnicalResearchPipelineError("account_risk_context_required")
    if not isinstance(research_packet, ResearchPacket):
        raise TechnicalResearchPipelineError("research_packet_required")
    if not isinstance(strategy_validation_report, StrategyValidationReport):
        raise TechnicalResearchPipelineError("strategy_validation_report_required")
    if not isinstance(pre_trade_council_envelope, PreTradeCouncilEnvelope):
        raise TechnicalResearchPipelineError("pre_trade_council_envelope_required")
    from collections.abc import Mapping
    from mgx.dq_decision_gate import DQEvidenceContext
    opportunity_id = result.assembly.opportunity.opportunity_id
    if not isinstance(dq_evidence_by_opportunity, Mapping):
        raise TechnicalResearchPipelineError("dq_evidence_contexts_required")
    if set(dq_evidence_by_opportunity) != {opportunity_id}:
        raise TechnicalResearchPipelineError("dq_evidence_context_manifest_mismatch")
    if not isinstance(dq_evidence_by_opportunity[opportunity_id], DQEvidenceContext):
        raise TechnicalResearchPipelineError("dq_evidence_context_invalid")
    if not isinstance(research_gate_event_id, str) or not research_gate_event_id.strip():
        raise TechnicalResearchPipelineError("research_gate_event_id_required")
    if not isinstance(idempotency_key, str) or not idempotency_key.strip():
        raise TechnicalResearchPipelineError("research_gate_idempotency_key_required")
    if not isinstance(ranking_context, ResearchRankingContext):
        raise TechnicalResearchPipelineError("research_ranking_context_required")
    if not isinstance(ranking_event_id, str) or not ranking_event_id.strip():
        raise TechnicalResearchPipelineError("research_ranking_event_id_required")
    if not isinstance(ranking_idempotency_key, str) or not ranking_idempotency_key.strip():
        raise TechnicalResearchPipelineError("research_ranking_idempotency_key_required")
    if not isinstance(account_guard_event_id, str) or not account_guard_event_id.strip():
        raise TechnicalResearchPipelineError("account_guard_event_id_required")
    if not isinstance(account_guard_idempotency_key, str) or not account_guard_idempotency_key.strip():
        raise TechnicalResearchPipelineError("account_guard_idempotency_key_required")
    if (isinstance(ranking_max_age_seconds, bool)
            or not isinstance(ranking_max_age_seconds, int)
            or ranking_max_age_seconds < 0):
        raise TechnicalResearchPipelineError("research_ranking_max_age_seconds_invalid")
    if result.trigger_confirmed is not True:
        raise TechnicalResearchPipelineError("entry_trigger_not_confirmed")
    opportunity = result.assembly.opportunity
    snapshot = result.snapshot
    if not isinstance(snapshot, PersistedEvidenceSnapshot) or not isinstance(snapshot.fusion, FusionResult):
        raise TechnicalResearchPipelineError("persisted_market_fusion_required")
    if snapshot.fusion.evidence_hash != result.evidence_hash or snapshot.fusion.status != "VALID":
        raise TechnicalResearchPipelineError("technical_snapshot_fusion_mismatch")
    evidence_rows = opportunity.supporting_evidence + opportunity.contradictory_evidence
    evidence_ids = tuple(sorted(row.evidence_id for row in evidence_rows))
    source_ids = tuple(sorted({source_id for row in evidence_rows for source_id in row.source_ids}))
    if (not evidence_ids or len(evidence_ids) != len(set(evidence_ids))
            or set(evidence_ids).difference(snapshot.fusion.accepted_record_ids)
            or not source_ids or any(not isinstance(value, str) or not value.strip() for value in source_ids)):
        raise TechnicalResearchPipelineError("technical_opportunity_evidence_not_in_clean_fusion")
    if (research_packet.instrument_id != opportunity.instrument_id
            or research_packet.timeframe != opportunity.entry_timeframe
            or research_packet.as_of_utc != opportunity.as_of_utc
            or research_packet.dataset_hash != snapshot.fusion.evidence_hash
            or not isinstance(research_packet.source_ids, tuple)
            or tuple(sorted(research_packet.source_ids)) != source_ids
            or len(research_packet.source_ids) != len(set(research_packet.source_ids))
            or not isinstance(research_packet.evidence_ids, tuple)
            or tuple(sorted(research_packet.evidence_ids)) != evidence_ids
            or len(research_packet.evidence_ids) != len(set(research_packet.evidence_ids))):
        raise TechnicalResearchPipelineError("research_packet_not_pinned_to_technical_snapshot")
    try:
        account_risk_context.validate()
    except (AccountGuardError, TypeError, ValueError) as exc:
        raise TechnicalResearchPipelineError("account_risk_context_invalid") from exc
    trade_request = account_risk_context.trade_request
    if (trade_request is None
            or trade_request.proposal.order_id != opportunity.opportunity_id
            or trade_request.proposal.instrument_id != opportunity.instrument_id
            or trade_request.proposal.side != opportunity.direction):
        raise TechnicalResearchPipelineError("account_trade_request_not_pinned_to_technical_opportunity")
    try:
        now = datetime.fromisoformat(now_utc.replace("Z", "+00:00"))
        session_time = datetime.fromisoformat(
            result.assembly.session_snapshot.as_of_utc.replace("Z", "+00:00")
        )
    except (AttributeError, TypeError, ValueError) as exc:
        raise TechnicalResearchPipelineError("technical_session_timestamp_invalid") from exc
    if (now.tzinfo is None or session_time.tzinfo is None
            or now.utcoffset() != timezone.utc.utcoffset(now)
            or session_time.utcoffset() != timezone.utc.utcoffset(session_time)
            or now.astimezone(timezone.utc) != session_time.astimezone(timezone.utc)):
        raise TechnicalResearchPipelineError("account_gate_time_must_match_technical_session_snapshot")
    if not result.assembly.session_snapshot.open_session_ids:
        raise TechnicalResearchPipelineError("technical_session_not_open")
    if not hasattr(store, "evaluate_account_research_pipeline") or not hasattr(store, "persist_research_pipeline_report"):
        raise TechnicalResearchPipelineError("integrated_account_research_store_required")

    # Persist the technical evidence first. Any later failure leaves a truthful,
    # idempotent research record but never creates an approval or order.
    technical_event = persist_technical_research_assembly(store, result)
    opportunity_id = opportunity.opportunity_id
    report = store.evaluate_account_research_pipeline(
        (opportunity,),
        now_utc=now_utc,
        trigger_confirmations={opportunity_id: True},
        fusion_by_opportunity_id={opportunity_id: snapshot.fusion},
        research_packets_by_opportunity_id={opportunity_id: research_packet},
        account_risk_contexts={opportunity_id: account_risk_context},
        strategy_validation_reports={opportunity_id: strategy_validation_report},
        pre_trade_council_envelopes={opportunity_id: pre_trade_council_envelope},
        session_open_by_opportunity={opportunity_id: True},
    )
    if (not isinstance(getattr(report, "evaluations", None), tuple)
            or report.execution_allowed is not False
            or report.human_approval_required is not True):
        raise TechnicalResearchPipelineError("technical_account_gate_did_not_return_one_safe_evaluation")
    if len(report.evaluations) == 0:
        # MIEDS hard vetoes, pre-account WAIT states and expired setups are
        # deliberately absent from the Account Survival candidate set. Preserve
        # their actual scanner disposition as an auditable final decision.
        scan = getattr(report, "scan_report", None)
        if scan is None:
            raise TechnicalResearchPipelineError("technical_account_gate_scan_report_missing")
        rejected = [row for row in scan.rejected_opportunities
                    if row.opportunity_id == opportunity_id]
        waiting = [row for row in scan.waiting_for_confirmation
                   if row.opportunity_id == opportunity_id]
        no_trade = [row for row in scan.no_trade_candidates
                    if row.opportunity_id == opportunity_id]
        if rejected:
            scanner_row = rejected[0]
            disposition = (
                ResearchDisposition.BLOCKED_BY_RISK
                if scanner_row.reason == "risk_or_prop_veto"
                else ResearchDisposition.REJECT
            )
        elif no_trade:
            scanner_row = no_trade[0]
            disposition = ResearchDisposition.REJECT
        elif waiting:
            scanner_row = waiting[0]
            disposition = ResearchDisposition.WAIT
        else:
            raise TechnicalResearchPipelineError("technical_account_gate_opportunity_not_evaluated")
        report = ResearchPipelineReport(
            scan_report=scan,
            evaluations=(ResearchPipelineItem(
                opportunity_id, scanner_row.disposition,
                ResearchGateResult(disposition, (scanner_row.reason,)),
            ),),
        )
    if (len(report.evaluations) != 1
            or report.evaluations[0].opportunity_id != opportunity_id):
        raise TechnicalResearchPipelineError("technical_account_gate_opportunity_mismatch")

    account_guard_event = None
    account_item = report.evaluations[0]
    if account_item.account_risk is not None:
        if not hasattr(store, "persist_account_research_report"):
            raise TechnicalResearchPipelineError("persisted_account_guard_store_required")
        account_guard_event = store.persist_account_research_report(
            report,
            actor_ref=result.reviewer_ref,
            recorded_at_utc=now_utc,
            event_id=account_guard_event_id,
            idempotency_key=account_guard_idempotency_key,
        )

    # Account Survival is deliberately evaluated before ranking. Only a
    # verified account permission may be reflected into the MIEDS risk fields
    # consumed by the ranking scanner; caller-provided opportunity flags are
    # never promoted.
    ranking_event = None
    account_item = report.evaluations[0]
    if account_item.gate_result.disposition is ResearchDisposition.READY_FOR_HUMAN_REVIEW:
        account = account_item.account_risk
        permission = getattr(account, "permission_decision", None)
        if (account is None or account.guard is None
                or account.guard.compliance_status not in {"PASS", "PASS_VERIFIED_RULESET"}
                or permission is None
                or permission.status not in {
                    PermissionStatus.APPROVED, PermissionStatus.APPROVED_WITH_LIMITS,
                }):
            raise TechnicalResearchPipelineError("account_survival_ready_without_verified_permission")
        if account_guard_event is None:
            raise TechnicalResearchPipelineError("account_guard_event_missing_before_ranking")
        account_status = permission.status.value
        prop_status = (
            account_status
            if account_risk_context.profile.account_type is AccountType.PROP
            else "NOT_APPLICABLE"
        )
        account_gated_opportunity = replace(
            opportunity, risk_gate=account_status, prop_gate=prop_status,
        )
        if not hasattr(store, "rank_and_persist_research_opportunities"):
            raise TechnicalResearchPipelineError("persisted_research_ranker_store_required")
        ranking = store.rank_and_persist_research_opportunities(
            (account_gated_opportunity,),
            contexts_by_opportunity={opportunity_id: ranking_context},
            dq_evidence_by_opportunity=dq_evidence_by_opportunity,
            now_utc=now_utc,
            trigger_confirmations={opportunity_id: True},
            session_open_by_opportunity={opportunity_id: True},
            actor_ref=result.reviewer_ref,
            event_id=ranking_event_id,
            idempotency_key=ranking_idempotency_key,
            account_guard_event_id=account_guard_event.event_id,
            max_age_seconds=ranking_max_age_seconds,
        )
        ranking_event = ranking.event
        ranked_ids = {
            row.opportunity_id for row in ranking.report.scan.best_opportunities
            if row.disposition == "CANDIDATE_FOR_HUMAN_REVIEW"
        }
        if opportunity_id not in ranked_ids:
            wait_rows = [
                row for row in ranking.report.scan.waiting_for_confirmation
                if row.opportunity_id == opportunity_id
            ]
            rejected_rows = [
                row for row in ranking.report.scan.rejected_opportunities
                if row.opportunity_id == opportunity_id
            ]
            no_trade_rows = [
                row for row in ranking.report.scan.no_trade_candidates
                if row.opportunity_id == opportunity_id
            ]
            if wait_rows:
                disposition = ResearchDisposition.WAIT
                reason = "research_ranking_wait:" + wait_rows[0].reason
            elif rejected_rows:
                disposition = ResearchDisposition.REJECT
                reason = "research_ranking_rejected:" + rejected_rows[0].reason
            elif no_trade_rows:
                disposition = ResearchDisposition.REJECT
                reason = "research_ranking_no_trade:" + no_trade_rows[0].reason
            else:
                disposition = ResearchDisposition.INSUFFICIENT_DATA
                reason = "research_ranking_result_missing_opportunity"
            report = replace(
                report,
                evaluations=(replace(
                    account_item,
                    gate_result=ResearchGateResult(disposition, (reason,)),
                ),),
            )

    gate_event = store.persist_research_pipeline_report(
        report,
        actor_ref=result.reviewer_ref,
        recorded_at_utc=now_utc,
        event_id=research_gate_event_id,
        idempotency_key=idempotency_key,
        ranking_event_id=ranking_event.event_id if ranking_event is not None else None,
        technical_research_event_id=technical_event.event_id,
    )
    return TechnicalAccountResearchResult(
        technical_event=technical_event,
        research_report=report,
        research_gate_event=gate_event,
        account_guard_event=account_guard_event,
        ranking_event=ranking_event,
    )
