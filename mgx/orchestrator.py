"""Single in-process MGX orchestration boundary.

Research capabilities are invoked only by this core. They return typed evidence;
they never issue commands. This module deliberately has no EA transport,
broker adapter, execution permit, or order-submission interface.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Callable, Iterable

from mgx.governance_control_plane import WorkflowAssessment, WorkflowStatus, assess_workflow
from mgx.think_tank import (
    CentralDossier,
    EvidencePacket,
    DossierStatus,
    synthesize_dossier,
)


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
class MGXCoreResult:
    request_id: str
    dossier: CentralDossier
    workflow: WorkflowAssessment
    canonical_state: CanonicalState
    failed_capabilities: tuple[str, ...]
    execution_allowed: bool = False
    command: None = None


class MGXCoreError(ValueError):
    """Raised when the single-core capability registry is invalid."""


class MGXCore:
    """One deterministic coordinator for all registered internal capabilities."""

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

    def run_research(self, request: ResearchRequest) -> MGXCoreResult:
        if not isinstance(request, ResearchRequest):
            raise MGXCoreError("research_request_type_invalid")
        if not all((request.request_id, request.instrument_id, request.hall_id, request.as_of_utc)):
            raise MGXCoreError("research_request_identity_missing")
        if request.minimum_evidence_packets < 1:
            raise MGXCoreError("minimum_evidence_packets_must_be_positive")

        packets: list[EvidencePacket] = []
        failures: list[str] = []
        seen_packet_ids: set[str] = set()
        for capability_id in sorted(self._capabilities):
            binding = self._capabilities[capability_id]
            try:
                packet = binding.run(request)
                if not isinstance(packet, EvidencePacket):
                    raise TypeError("capability_output_type_invalid")
                if packet.department_id != binding.department_id:
                    raise ValueError("capability_department_mismatch")
                if not packet.packet_id or packet.packet_id in seen_packet_ids:
                    raise ValueError("packet_identity_missing_or_duplicate")
                if packet.as_of_utc != request.as_of_utc:
                    raise ValueError("packet_asof_mismatch")
                seen_packet_ids.add(packet.packet_id)
                packets.append(packet)
            except Exception:
                # Do not let a failed capability silently disappear from the dossier.
                failures.append(capability_id)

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

        if risk_veto or unresolved_conflict or failures or dossier.status != DossierStatus.READY_FOR_HUMAN_REVIEW:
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
            failed_capabilities=tuple(failures),
            execution_allowed=False,
            command=None,
        )
