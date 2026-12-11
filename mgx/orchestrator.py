"""Single in-process MGX orchestration boundary.

Research capabilities are invoked only by this core. They return typed evidence;
they never issue commands. This module deliberately has no EA transport,
broker adapter, execution permit, or order-submission interface.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
import hashlib
import re
from typing import Callable, Iterable, Mapping

from mgx.gfimac import FusionResult
from mgx.mieds import Evidence, Opportunity, OpportunityScanReport, scan_opportunities

from mgx.governance_control_plane import WorkflowAssessment, WorkflowStatus, assess_workflow
from mgx.department_io_contracts import validate_evidence_packet_envelope
from mgx.think_tank import (
    CentralDossier,
    EvidencePacket,
    DossierStatus,
    synthesize_dossier,
)


@dataclass(frozen=True)
class MiedsResearchContext:
    """Immutable point-in-time MIEDS inputs for the central post-evidence stage."""

    context_id: str
    source_id: str
    dataset_id: str
    as_of_utc: str
    opportunities: tuple[Opportunity, ...]
    trigger_confirmations: tuple[tuple[str, bool], ...]
    source_health_states: tuple[tuple[str, str], ...]
    surveillance_states: tuple[tuple[str, str], ...]
    session_open_states: tuple[tuple[str, bool], ...]
    material_conflicts: tuple[str, ...] = ()
    max_age_seconds: int = 300
    gfimac_evidence_hash: str | None = None
    gfimac_fusion_result: FusionResult | None = None
    snapshot_record_ids: tuple[str, ...] = ()
    source_revisions: tuple[tuple[str, int], ...] = ()
    counter_evidence_reviewed: bool = False
    reviewer_ref: str = ""
    human_review_required: bool = True
    execution_allowed: bool = False


@dataclass(frozen=True)
class ResearchRequest:
    request_id: str
    instrument_id: str
    hall_id: str
    as_of_utc: str
    required_departments: tuple[str, ...] = ()
    minimum_evidence_packets: int = 3
    # Typed by mgx.capability_adapters.MarketResearchContext; kept optional so
    # empty/missing operator inputs fail closed inside registered capabilities.
    market_context: object | None = None
    # Typed by mgx.risk_capability_adapters.RiskResearchContext.
    risk_context: object | None = None
    # Typed by mgx.fundamental_capability_adapters.FundamentalResearchContext.
    fundamental_context: object | None = None
    # Typed by mgx.fundamental_capability_adapters.EconomicCalendarResearchContext.
    calendar_context: object | None = None
    # Typed by mgx.validation_capability_adapters.StrategyValidationResearchContext.
    strategy_validation_context: object | None = None
    # Typed by mgx.broker_capability_adapters.BrokerResearchContext.
    broker_context: object | None = None
    # Typed by mgx.execution_capability_adapters.ExecutionResearchContext.
    execution_context: object | None = None
    # Typed by mgx.statistical_capability_adapters.StatisticalResearchContext.
    statistical_context: object | None = None
    # Typed by mgx.crypto_asset_capability_adapters.CryptoAssetResearchContext.
    crypto_asset_context: object | None = None
    # MIEDS is an optional post-evidence stage; when required, absence fails closed.
    mieds_context: MiedsResearchContext | None = None
    require_mieds_context: bool = False


@dataclass(frozen=True)
class CapabilityBinding:
    capability_id: str
    department_id: str
    run: Callable[[ResearchRequest], EvidencePacket]


class CanonicalState(str, Enum):
    WAIT_HUMAN_REVIEW = "WAIT_HUMAN_REVIEW"
    NO_TRADE = "NO_TRADE"
    BLOCKED = "BLOCKED"


@dataclass(frozen=True)
class MiedsResearchResult:
    status: str
    reason: str
    context_digest: str | None = None
    report: OpportunityScanReport | None = None
    candidate_ids: tuple[str, ...] = ()
    execution_allowed: bool = False
    command: None = None


@dataclass(frozen=True)
class MGXCoreResult:
    request_id: str
    dossier: CentralDossier
    workflow: WorkflowAssessment
    canonical_state: CanonicalState
    failed_capabilities: tuple[str, ...]
    mieds_result: MiedsResearchResult | None = None
    capability_failure_codes: tuple[tuple[str, str], ...] = ()
    execution_allowed: bool = False
    command: None = None


class MGXCoreError(ValueError):
    """Raised when the single-core capability registry is invalid."""


class MGXCore:
    """One deterministic coordinator for all registered internal capabilities."""

    @staticmethod
    def _run_mieds_stage(request: ResearchRequest) -> MiedsResearchResult | None:
        context = request.mieds_context
        if context is None:
            if request.require_mieds_context:
                return MiedsResearchResult("NO_TRADE", "required_mieds_context_missing")
            return None
        if not isinstance(context, MiedsResearchContext):
            return MiedsResearchResult("NO_TRADE", "mieds_context_type_invalid")
        identity = (context.context_id, context.source_id, context.dataset_id, context.as_of_utc)
        if any(not isinstance(value, str) or not value.strip() for value in identity):
            return MiedsResearchResult("NO_TRADE", "mieds_context_provenance_missing")
        if context.as_of_utc != request.as_of_utc:
            return MiedsResearchResult("NO_TRADE", "mieds_context_asof_mismatch")
        if (not isinstance(context.opportunities, tuple)
                or not context.opportunities
                or any(not isinstance(item, Opportunity) for item in context.opportunities)):
            return MiedsResearchResult("NO_TRADE", "mieds_opportunity_snapshot_missing_or_invalid")
        opportunity_ids = tuple(item.opportunity_id for item in context.opportunities)
        if (any(item.instrument_id != request.instrument_id for item in context.opportunities)
                or any(not isinstance(item_id, str) or not item_id.strip() for item_id in opportunity_ids)
                or len(opportunity_ids) != len(set(opportunity_ids))):
            return MiedsResearchResult("NO_TRADE", "mieds_opportunity_identity_invalid")
        if (not isinstance(context.max_age_seconds, int)
                or isinstance(context.max_age_seconds, bool)
                or context.max_age_seconds < 0):
            return MiedsResearchResult("NO_TRADE", "mieds_max_age_invalid")
        if (not isinstance(context.gfimac_evidence_hash, str)):
            return MiedsResearchResult("NO_TRADE", "mieds_gfimac_evidence_hash_missing")
        if not re.fullmatch(r"[0-9a-f]{64}", context.gfimac_evidence_hash):
            return MiedsResearchResult("NO_TRADE", "mieds_gfimac_evidence_hash_invalid")
        fusion = context.gfimac_fusion_result
        if not isinstance(fusion, FusionResult):
            return MiedsResearchResult("NO_TRADE", "mieds_gfimac_fusion_result_missing_or_invalid")
        if fusion.evidence_hash != context.gfimac_evidence_hash:
            return MiedsResearchResult("NO_TRADE", "mieds_gfimac_fusion_hash_mismatch")
        if fusion.status not in {"VALID", "VALID_WITH_WARNINGS"}:
            return MiedsResearchResult("NO_TRADE", "mieds_gfimac_fusion_not_acceptable")
        if fusion.conflicts or fusion.rejected_record_ids:
            return MiedsResearchResult("NO_TRADE", "mieds_gfimac_fusion_contains_conflict_or_rejection")
        if (not isinstance(fusion.accepted_record_ids, tuple)
                or any(not isinstance(item, str) or not item.strip() for item in fusion.accepted_record_ids)
                or len(fusion.accepted_record_ids) != len(set(fusion.accepted_record_ids))):
            return MiedsResearchResult("NO_TRADE", "mieds_gfimac_accepted_record_manifest_invalid")
        if (not isinstance(context.snapshot_record_ids, tuple)
                or not context.snapshot_record_ids
                or any(not isinstance(item, str) or not item.strip()
                       for item in context.snapshot_record_ids)
                or len(context.snapshot_record_ids) != len(set(context.snapshot_record_ids))):
            return MiedsResearchResult("NO_TRADE", "mieds_snapshot_manifest_invalid")
        if not set(context.snapshot_record_ids).issubset(set(fusion.accepted_record_ids)):
            return MiedsResearchResult("NO_TRADE", "mieds_snapshot_not_accepted_by_gfimac")
        if (not isinstance(context.source_revisions, tuple)
                or not context.source_revisions):
            return MiedsResearchResult("NO_TRADE", "mieds_source_revision_manifest_missing")
        if context.counter_evidence_reviewed is not True:
            return MiedsResearchResult("NO_TRADE", "mieds_counter_evidence_review_missing")
        if (not isinstance(context.reviewer_ref, str) or not context.reviewer_ref.strip()
                or context.human_review_required is not True
                or context.execution_allowed is not False):
            return MiedsResearchResult("NO_TRADE", "mieds_review_authority_manifest_invalid")

        def pairs_to_mapping(rows, field, value_type):
            if not isinstance(rows, tuple):
                raise ValueError(f"{field}_must_be_immutable_tuple")
            output = {}
            for row in rows:
                if (not isinstance(row, tuple) or len(row) != 2
                        or not isinstance(row[0], str) or not row[0].strip()
                        or not isinstance(row[1], value_type)
                        or (value_type is bool and not isinstance(row[1], bool))):
                    raise ValueError(f"{field}_entry_invalid")
                if row[0] in output:
                    raise ValueError(f"{field}_duplicate_key")
                output[row[0]] = row[1]
            return output

        try:
            triggers = pairs_to_mapping(context.trigger_confirmations, "trigger_confirmations", bool)
            source_health = pairs_to_mapping(context.source_health_states, "source_health_states", str)
            surveillance = pairs_to_mapping(context.surveillance_states, "surveillance_states", str)
            sessions = pairs_to_mapping(context.session_open_states, "session_open_states", bool)
            if set(surveillance) != set(opportunity_ids) or set(sessions) != set(opportunity_ids):
                raise ValueError("mieds_surveillance_or_session_snapshot_incomplete")
            evidence_ids = set()
            evidence_source_ids = set()
            for opportunity in context.opportunities:
                for evidence in opportunity.supporting_evidence + opportunity.contradictory_evidence:
                    evidence_ids.add(evidence.evidence_id)
                    evidence_source_ids.update(evidence.source_ids)
            if not evidence_ids:
                return MiedsResearchResult("WAIT", "mieds_supporting_evidence_missing")
            if not evidence_ids.issubset(set(context.snapshot_record_ids)):
                raise ValueError("mieds_evidence_not_in_gfimac_snapshot_manifest")
            if not set(source_health).issubset(evidence_source_ids):
                raise ValueError("mieds_source_health_manifest_mismatch")
            revision_map = {}
            for row in context.source_revisions:
                if (not isinstance(row, tuple) or len(row) != 2
                        or not isinstance(row[0], str) or not row[0].strip()
                        or isinstance(row[1], bool) or not isinstance(row[1], int)
                        or row[1] < 1 or row[0] in revision_map):
                    raise ValueError("mieds_source_revision_entry_invalid")
                revision_map[row[0]] = row[1]
            if set(revision_map) != evidence_source_ids:
                raise ValueError("mieds_source_revision_manifest_mismatch")
            if (not isinstance(context.material_conflicts, tuple)
                    or any(not isinstance(item, str) or not item.strip()
                           for item in context.material_conflicts)
                    or len(context.material_conflicts) != len(set(context.material_conflicts))):
                raise ValueError("mieds_material_conflicts_invalid")
            # Validate an explicit UTC point-in-time, not local wall-clock time.
            try:
                asof = datetime.fromisoformat(context.as_of_utc.replace("Z", "+00:00"))
            except ValueError as exc:
                raise ValueError("mieds_asof_invalid") from exc
            if asof.tzinfo is None or asof.utcoffset() != timezone.utc.utcoffset(asof):
                raise ValueError("mieds_asof_must_be_utc")
            for opportunity in context.opportunities:
                evidence_rows = opportunity.supporting_evidence + opportunity.contradictory_evidence
                if not opportunity.supporting_evidence:
                    return MiedsResearchResult("WAIT", "mieds_supporting_evidence_missing")
                evidence_ids = []
                for evidence in evidence_rows:
                    if (not isinstance(evidence, Evidence)
                            or not isinstance(evidence.evidence_id, str)
                            or not evidence.evidence_id.strip()
                            or not isinstance(evidence.source_ids, tuple)
                            or not evidence.source_ids
                            or any(not isinstance(source_id, str) or not source_id.strip()
                                   for source_id in evidence.source_ids)):
                        return MiedsResearchResult("NO_TRADE", "mieds_evidence_provenance_invalid")
                    evidence_ids.append(evidence.evidence_id)
                    try:
                        observed = datetime.fromisoformat(
                            evidence.observed_at_utc.replace("Z", "+00:00")
                        )
                    except (AttributeError, TypeError, ValueError):
                        return MiedsResearchResult("NO_TRADE", "mieds_evidence_timestamp_invalid")
                    if observed.tzinfo is None or observed.utcoffset() != timezone.utc.utcoffset(observed):
                        return MiedsResearchResult("NO_TRADE", "mieds_evidence_timestamp_must_be_utc")
                    age_seconds = (asof - observed).total_seconds()
                    if age_seconds < 0:
                        return MiedsResearchResult("NO_TRADE", "mieds_evidence_timestamp_in_future")
                    # Historical structural records are expected to predate the
                    # opportunity cutoff. Their category-specific freshness was
                    # already enforced by the persisted GFIMAC snapshot policies.
                    # max_age_seconds applies to the opportunity/scanner lifecycle,
                    # not to every supporting candle in a multi-bar hypothesis.
                if len(evidence_ids) != len(set(evidence_ids)):
                    return MiedsResearchResult("NO_TRADE", "mieds_evidence_ids_duplicate")

            digest = hashlib.sha256(repr(context).encode("utf-8")).hexdigest()
            report = scan_opportunities(
                context.opportunities,
                now_utc=request.as_of_utc,
                trigger_confirmations=triggers,
                material_conflicts=context.material_conflicts,
                max_age_seconds=context.max_age_seconds,
                session_open_by_opportunity=sessions,
                source_health_state_by_id=source_health,
                require_source_health=True,
                defer_account_risk_gate=False,
                surveillance_state_by_opportunity=surveillance,
            )
        except Exception as exc:
            return MiedsResearchResult(
                "NO_TRADE", f"mieds_scan_failed_closed:{type(exc).__name__}"
            )

        candidate_ids = tuple(item.opportunity_id for item in report.best_opportunities)
        if report.rejected_opportunities or report.no_trade_candidates:
            status, reason = "NO_TRADE", "scanner_rejection_or_expiry"
        elif report.waiting_for_confirmation:
            status, reason = "WAIT", "scanner_gate_pending"
        elif candidate_ids:
            status, reason = "CANDIDATE_FOR_HUMAN_REVIEW", "all_scanner_gates_passed"
        else:
            status, reason = "WAIT", "no_eligible_candidate"
        return MiedsResearchResult(
            status=status,
            reason=reason,
            context_digest=digest,
            report=report,
            candidate_ids=candidate_ids,
            execution_allowed=False,
            command=None,
        )

    def __init__(self, capabilities: Iterable[CapabilityBinding] = ()):
        self._capabilities: dict[str, CapabilityBinding] = {}
        for capability in capabilities:
            self.register(capability)

    @property
    def capability_ids(self) -> tuple[str, ...]:
        return tuple(sorted(self._capabilities))

    def register(self, capability: CapabilityBinding) -> None:
        if not isinstance(capability, CapabilityBinding):
            raise MGXCoreError("capability_binding_type_invalid")
        if not capability.capability_id.strip() or not capability.department_id.strip():
            raise MGXCoreError("capability_identity_missing")
        if not callable(capability.run):
            raise MGXCoreError("capability_runner_not_callable")
        if capability.capability_id in self._capabilities:
            raise MGXCoreError("duplicate_capability_id")
        self._capabilities[capability.capability_id] = capability

    def assess_specialist_council(
        self,
        payloads,
        *,
        expected_scope: str,
        as_of: datetime,
        now: datetime | None = None,
        max_age_seconds: float = 900.0,
    ):
        """Assess the five specialist reports through this canonical core.

        This is a research-only gate. It has no execution or command interface.
        """
        from mgx.agent_contracts.council import assess_specialist_council

        return assess_specialist_council(
            payloads,
            expected_scope=expected_scope,
            as_of=as_of,
            now=now,
            max_age_seconds=max_age_seconds,
        )

    def run_research(self, request: ResearchRequest) -> MGXCoreResult:
        if not isinstance(request, ResearchRequest):
            raise MGXCoreError("research_request_type_invalid")
        identity = (request.request_id, request.instrument_id, request.hall_id, request.as_of_utc)
        if any(not isinstance(value, str) or not value.strip() for value in identity):
            raise MGXCoreError("research_request_identity_missing")
        try:
            request_asof = datetime.fromisoformat(request.as_of_utc.replace("Z", "+00:00"))
        except ValueError as exc:
            raise MGXCoreError("research_asof_must_be_iso8601_utc") from exc
        if (request_asof.tzinfo is None or request_asof.utcoffset() is None
                or request_asof.utcoffset().total_seconds() != 0):
            raise MGXCoreError("research_asof_must_be_utc")
        if (not isinstance(request.minimum_evidence_packets, int)
                or isinstance(request.minimum_evidence_packets, bool)
                or request.minimum_evidence_packets < 1):
            raise MGXCoreError("minimum_evidence_packets_must_be_positive_integer")
        if (not isinstance(request.required_departments, tuple)
                or any(not isinstance(value, str) or not value.strip()
                       for value in request.required_departments)
                or len(set(request.required_departments)) != len(request.required_departments)):
            raise MGXCoreError("required_departments_must_be_unique_text_tuple")

        packets: list[EvidencePacket] = []
        failures: list[str] = []
        failure_codes: list[tuple[str, str]] = []
        seen_packet_ids: set[str] = set()
        for capability_id in sorted(self._capabilities):
            binding = self._capabilities[capability_id]
            try:
                packet = binding.run(request)
                if not isinstance(packet, EvidencePacket):
                    raise TypeError("capability_output_type_invalid")
                envelope_errors = validate_evidence_packet_envelope(
                    packet, expected_department_id=binding.department_id,
                )
                if envelope_errors:
                    raise ValueError("evidence_packet_contract:" + ",".join(envelope_errors))
                if not packet.packet_id or packet.packet_id in seen_packet_ids:
                    raise ValueError("packet_identity_missing_or_duplicate")
                if packet.as_of_utc != request.as_of_utc:
                    raise ValueError("packet_asof_mismatch")
                seen_packet_ids.add(packet.packet_id)
                packets.append(packet)
            except Exception as exc:
                # Preserve a safe diagnostic class without exposing exception text or input data.
                failures.append(capability_id)
                failure_codes.append((capability_id, type(exc).__name__))

        dossier = synthesize_dossier(
            dossier_id=request.request_id,
            instrument_id=request.instrument_id,
            hall_id=request.hall_id,
            as_of_utc=request.as_of_utc,
            packets=packets,
            required_departments=request.required_departments,
            minimum_evidence_packets=request.minimum_evidence_packets,
        )

        risk_veto = (
            dossier.status == DossierStatus.BLOCKED_BY_RISK_OR_AUDIT
            or "independent_veto" in dossier.governance_flags
            or "hard_risk_flag" in dossier.governance_flags
        )
        unresolved_conflict = dossier.status == DossierStatus.CONFLICTED_NO_TRADE
        evidence_complete = (
            not failures
            and dossier.status == DossierStatus.READY_FOR_HUMAN_REVIEW
        )
        data_quality_pass = (
            not failures
            and not any(flag.startswith("data_quality_not_pass:") for flag in dossier.governance_flags)
            and not any(flag.startswith("missing_source_or_evidence:") for flag in dossier.governance_flags)
        )
        # Independent review is never asserted by an AI/capability output.
        workflow = assess_workflow(
            evidence_complete=evidence_complete,
            data_quality_pass=data_quality_pass,
            independent_review_complete=False,
            risk_veto=risk_veto,
            unresolved_conflict=unresolved_conflict,
        )

        mieds_result = self._run_mieds_stage(request)
        # Keep the workflow assessment aligned with a post-evidence scanner
        # rejection. Preserve the higher-priority independent risk veto and
        # existing evidence/data-quality failures.
        if (mieds_result is not None
                and mieds_result.status == "NO_TRADE"
                and not risk_veto
                and not failures
                and dossier.status == DossierStatus.READY_FOR_HUMAN_REVIEW):
            workflow = WorkflowAssessment(
                WorkflowStatus.BLOCKED,
                "mieds_post_evidence_gate_no_trade",
            )
        if request.require_mieds_context and mieds_result is None:
            failures.append("mieds_post_evidence")
            failure_codes.append(("mieds_post_evidence", "RequiredContextMissing"))
        if mieds_result is not None and mieds_result.status == "NO_TRADE":
            failures.append("mieds_post_evidence")
            failure_codes.append(("mieds_post_evidence", mieds_result.reason))

        if (risk_veto or unresolved_conflict or failures
                or dossier.status != DossierStatus.READY_FOR_HUMAN_REVIEW
                or (mieds_result is not None and mieds_result.status == "NO_TRADE")):
            state = CanonicalState.NO_TRADE
        elif workflow.status == WorkflowStatus.READY_FOR_HUMAN_REVIEW:
            # Defensive only: current policy never reaches this branch because
            # independent_review_complete is hard-coded false.
            state = CanonicalState.WAIT_HUMAN_REVIEW
        else:
            state = CanonicalState.WAIT_HUMAN_REVIEW

        return MGXCoreResult(
            request_id=request.request_id,
            dossier=dossier,
            workflow=workflow,
            canonical_state=state,
            failed_capabilities=tuple(sorted(set(failures))),
            mieds_result=mieds_result,
            capability_failure_codes=tuple(sorted(set(failure_codes))),
            execution_allowed=False,
            command=None,
        )
