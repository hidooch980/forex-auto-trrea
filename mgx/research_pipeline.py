"""MGX MIEDS-to-financial-research gate orchestration.

This module composes already-computed, caller-supplied research evidence. It
never fetches market data, creates a trade instruction, or grants execution
authority. All candidates remain subject to the canonical human-review gate.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Mapping

from mgx.financial_intelligence_architecture import (
    ResearchDisposition,
    ResearchGateResult,
    ResearchPacket,
    assert_no_execution_authority,
    evaluate_research_gate,
)
from mgx.gfimac import FusionResult
from mgx.mieds import Opportunity, OpportunityScanReport


@dataclass(frozen=True)
class ResearchPipelineItem:
    opportunity_id: str
    scan_disposition: str
    gate_result: ResearchGateResult


@dataclass(frozen=True)
class ResearchPipelineReport:
    scan_report: OpportunityScanReport
    evaluations: tuple[ResearchPipelineItem, ...]
    human_approval_required: bool = True
    execution_allowed: bool = False


def _blocked(disposition: ResearchDisposition, reason: str) -> ResearchGateResult:
    return ResearchGateResult(disposition, (reason,))


def evaluate_research_pipeline(
    scan_report: OpportunityScanReport,
    opportunities: Iterable[Opportunity],
    *,
    fusion_by_opportunity_id: Mapping[str, FusionResult],
    research_packets_by_opportunity_id: Mapping[str, ResearchPacket],
) -> ResearchPipelineReport:
    """Apply the canonical research gate to MIEDS human-review candidates.

    The packet must be pinned to the exact opportunity instrument, entry
    timeframe, point-in-time, source/evidence identity and GFIMAC evidence hash.
    Only a clean GFIMAC result (VALID, no warnings/rejections/conflicts) can
    proceed. Missing or mismatched context fails closed.
    """
    if not isinstance(scan_report, OpportunityScanReport):
        raise ValueError("mieds_scan_report_required")
    if not isinstance(fusion_by_opportunity_id, Mapping):
        raise ValueError("fusion_results_must_be_mapping")
    if not isinstance(research_packets_by_opportunity_id, Mapping):
        raise ValueError("research_packets_must_be_mapping")

    by_id: dict[str, Opportunity] = {}
    for opportunity in opportunities:
        if not isinstance(opportunity, Opportunity):
            raise ValueError("opportunity_collection_contains_invalid_type")
        if not isinstance(opportunity.opportunity_id, str) or not opportunity.opportunity_id.strip():
            raise ValueError("opportunity_id_required")
        if opportunity.opportunity_id in by_id:
            raise ValueError("duplicate_opportunity_id")
        by_id[opportunity.opportunity_id] = opportunity

    evaluations: list[ResearchPipelineItem] = []
    for scanned in scan_report.best_opportunities:
        if scanned.disposition != "CANDIDATE_FOR_HUMAN_REVIEW":
            continue
        opportunity = by_id.get(scanned.opportunity_id)
        if opportunity is None:
            result = _blocked(ResearchDisposition.INSUFFICIENT_DATA, "scanned_opportunity_not_supplied")
            evaluations.append(ResearchPipelineItem(scanned.opportunity_id, scanned.disposition, result))
            continue

        fusion = fusion_by_opportunity_id.get(scanned.opportunity_id)
        packet = research_packets_by_opportunity_id.get(scanned.opportunity_id)
        if not isinstance(fusion, FusionResult):
            result = _blocked(ResearchDisposition.INSUFFICIENT_DATA, "gfimac_fusion_result_missing")
        elif fusion.conflicts or fusion.status == "CONFLICTED":
            result = _blocked(ResearchDisposition.CONFLICTED_NO_TRADE, "gfimac_material_conflict")
        elif (fusion.status != "VALID" or not fusion.accepted_record_ids
              or fusion.warning_record_ids or fusion.rejected_record_ids):
            result = _blocked(ResearchDisposition.INSUFFICIENT_DATA, "gfimac_evidence_not_clean_and_complete")
        elif not isinstance(packet, ResearchPacket):
            result = _blocked(ResearchDisposition.INSUFFICIENT_DATA, "research_packet_missing")
        else:
            evidence = opportunity.supporting_evidence + opportunity.contradictory_evidence
            evidence_shape_valid = all(
                isinstance(row.evidence_id, str) and row.evidence_id.strip()
                and isinstance(row.source_ids, tuple)
                and all(isinstance(source_id, str) and source_id.strip() for source_id in row.source_ids)
                for row in evidence
            )
            expected_sources = tuple(sorted({
                source_id for row in evidence for source_id in row.source_ids
            })) if evidence_shape_valid else ()
            expected_evidence = tuple(sorted({row.evidence_id for row in evidence})) if evidence_shape_valid else ()
            packet_sources_valid = (
                isinstance(packet.source_ids, tuple)
                and all(isinstance(value, str) and value.strip() for value in packet.source_ids)
            )
            packet_evidence_valid = (
                isinstance(packet.evidence_ids, tuple)
                and all(isinstance(value, str) and value.strip() for value in packet.evidence_ids)
            )
            packet_identity_matches = (
                evidence_shape_valid and packet_sources_valid and packet_evidence_valid
                and packet.instrument_id == opportunity.instrument_id
                and packet.timeframe == opportunity.entry_timeframe
                and packet.as_of_utc == opportunity.as_of_utc
                and tuple(sorted(set(packet.source_ids))) == expected_sources
                and len(packet.source_ids) == len(set(packet.source_ids))
                and tuple(sorted(set(packet.evidence_ids))) == expected_evidence
                and len(packet.evidence_ids) == len(set(packet.evidence_ids))
                and packet.dataset_hash == fusion.evidence_hash
            )
            if not packet_identity_matches:
                result = _blocked(ResearchDisposition.INSUFFICIENT_DATA, "research_packet_not_pinned_to_opportunity_evidence")
            else:
                result = evaluate_research_gate(packet)

        assert_no_execution_authority(result)
        evaluations.append(ResearchPipelineItem(
            scanned.opportunity_id, scanned.disposition, result,
        ))

    return ResearchPipelineReport(scan_report, tuple(evaluations))
