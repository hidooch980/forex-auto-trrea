"""Evidence-backed D09 broker due-diligence adapter for the single MGXCore.

This is an offline dossier assessor. It does not discover brokers, fetch
regulator registers, connect accounts, or authorize trading.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

from mgx.brokers import BrokerDossier, assess_broker
from mgx.orchestrator import CapabilityBinding, ResearchRequest
from mgx.think_tank import EvidencePacket, Stance


@dataclass(frozen=True)
class BrokerResearchContext:
    dossier: BrokerDossier


def _broker_due_diligence(request: ResearchRequest) -> EvidencePacket:
    context = request.broker_context
    if not isinstance(context, BrokerResearchContext):
        raise ValueError("broker_dossier_context_missing_or_invalid")
    dossier = context.dossier
    if not isinstance(dossier, BrokerDossier):
        raise ValueError("broker_dossier_type_invalid")
    if dossier.assessed_at_utc.replace("+00:00", "Z") != request.as_of_utc:
        raise ValueError("broker_dossier_asof_mismatch")
    assessment = assess_broker(dossier, now_utc=request.as_of_utc)
    if assessment.status != "RESEARCH_ONLY_CANDIDATE":
        raise ValueError("broker_due_diligence_not_candidate:" + assessment.status)
    evidence_ids = tuple(sorted(item.evidence_id for item in dossier.evidence))
    source_ids = tuple(sorted({item.url for item in dossier.evidence}))
    if not evidence_ids or not source_ids:
        raise ValueError("broker_dossier_provenance_missing")
    payload = {
        "broker_id": dossier.broker_id,
        "brand_name": dossier.brand_name,
        "legal_entity": dossier.legal_entity,
        "client_jurisdiction": dossier.client_jurisdiction,
        "regulator": dossier.regulator,
        "license_number": dossier.license_number,
        "assessment_status": assessment.status,
        "score": assessment.score,
        "coverage": assessment.evidence_coverage_percent,
        "findings": assessment.findings,
        "evidence_ids": evidence_ids,
        "source_ids": source_ids,
        "assessed_at_utc": assessment.assessed_at_utc,
    }
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()
    return EvidencePacket(
        packet_id=f"{request.request_id}:broker:{dossier.broker_id}",
        department_id="D09",
        specialist_role_id="T08",
        stance=Stance.NO_VIEW,
        evidence_ids=tuple(sorted((*evidence_ids, "broker-assessment:" + digest))),
        source_ids=source_ids,
        dataset_id=f"broker-dossier:{dossier.broker_id}:{digest}",
        as_of_utc=request.as_of_utc,
        quality_status="PASS",
        limitations=(
            "offline_operator_supplied_broker_evidence_only",
            "research_only_candidate_not_an_endorsement",
            "score_is_triage_not_safety_certification",
            "no_live_regulator_lookup_or_account_connection",
            "residency_and_contracting_entity_require_product_specific_confirmation",
            "human_review_required",
            "execution_authority_not_granted",
        ),
    )


def build_broker_capabilities() -> tuple[CapabilityBinding, ...]:
    return (
        CapabilityBinding(
            "broker_due_diligence",
            "D09",
            _broker_due_diligence,
        ),
    )
