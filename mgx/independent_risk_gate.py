"""Independent research risk/compliance gate with injected identity verification.

All three independent reviewers must authenticate signatures over the same
canonical decision payload. This package has no identity provider, signing
keys, or production verifier. Missing verification blocks; success only
permits a separate human review and never grants execution authority.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import re
from typing import Callable


class IndependentGateError(ValueError):
    """Malformed independent review request."""


@dataclass(frozen=True)
class IndependentReviewRequest:
    decision_id: str
    proposer_identity_id: str
    reviewer_identity_id: str
    risk_officer_identity_id: str
    auditor_identity_id: str
    evidence_hash: str
    data_quality_status: str
    compliance_status: str
    critical_risk_flags: tuple[str, ...]
    unresolved_conflicts: tuple[str, ...]
    reviewer_signature: str
    risk_officer_signature: str = ""
    auditor_signature: str = ""


@dataclass(frozen=True)
class IndependentGateReport:
    status: str
    reason: str
    decision_id: str | None
    evidence_hash: str | None
    reviewer_identity_id: str | None
    risk_officer_identity_id: str | None
    auditor_identity_id: str | None
    signed_payload_hash: str | None
    human_review_required: bool = True
    execution_allowed: bool = False
    approval_granted: bool = False


SignatureVerifier = Callable[[str, str, str, str], bool]


def _identity(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 256:
        raise IndependentGateError(field + "_invalid")
    return value.strip()


def _canonical_payload(request: IndependentReviewRequest) -> str:
    payload = {
        "decision_id": request.decision_id,
        "proposer_identity_id": request.proposer_identity_id,
        "reviewer_identity_id": request.reviewer_identity_id,
        "risk_officer_identity_id": request.risk_officer_identity_id,
        "auditor_identity_id": request.auditor_identity_id,
        "evidence_hash": request.evidence_hash,
        "data_quality_status": request.data_quality_status,
        "compliance_status": request.compliance_status,
        "critical_risk_flags": list(request.critical_risk_flags),
        "unresolved_conflicts": list(request.unresolved_conflicts),
    }
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)


def assess_independent_gate(
    request: IndependentReviewRequest,
    *,
    signature_verifier: SignatureVerifier | None,
) -> IndependentGateReport:
    """Verify three distinct signers; success is review-only, never approval.

    Verifier contract: (role, identity_id, canonical_payload, signature) -> bool.
    The verifier must resolve identity-to-key binding AND role entitlement in a trusted host.
    Caller-supplied role labels or boolean verification claims are insufficient.
    """
    if not isinstance(request, IndependentReviewRequest):
        raise IndependentGateError("typed_independent_review_request_required")
    identities = {
        "proposer": _identity(request.proposer_identity_id, "proposer_identity"),
        "reviewer": _identity(request.reviewer_identity_id, "reviewer_identity"),
        "risk_officer": _identity(request.risk_officer_identity_id, "risk_officer_identity"),
        "auditor": _identity(request.auditor_identity_id, "auditor_identity"),
    }
    if len(set(identities.values())) != len(identities):
        return IndependentGateReport("BLOCKED", "separation_of_duties_violation",
            request.decision_id, request.evidence_hash, identities["reviewer"],
            identities["risk_officer"], identities["auditor"], None)
    if not isinstance(request.evidence_hash, str) or re.fullmatch(r"[0-9a-f]{64}", request.evidence_hash) is None:
        raise IndependentGateError("evidence_hash_must_be_sha256")
    if request.data_quality_status not in {"PASS", "REVIEW", "FAIL"}:
        raise IndependentGateError("data_quality_status_invalid")
    if request.compliance_status not in {"PASS", "REVIEW", "FAIL", "UNKNOWN"}:
        raise IndependentGateError("compliance_status_invalid")
    for field, values in (("critical_risk_flags", request.critical_risk_flags),
                          ("unresolved_conflicts", request.unresolved_conflicts)):
        if not isinstance(values, tuple) or any(not isinstance(v, str) or not v.strip() for v in values):
            raise IndependentGateError(field + "_must_be_nonempty_string_tuple")
        if len(values) != len(set(values)):
            raise IndependentGateError(field + "_must_be_unique")
    if request.critical_risk_flags:
        return IndependentGateReport("VETOED", "critical_risk_flag_present",
            request.decision_id, request.evidence_hash, identities["reviewer"],
            identities["risk_officer"], identities["auditor"], None)
    if request.data_quality_status != "PASS":
        return IndependentGateReport("BLOCKED", "data_quality_not_pass",
            request.decision_id, request.evidence_hash, identities["reviewer"],
            identities["risk_officer"], identities["auditor"], None)
    if request.compliance_status != "PASS":
        return IndependentGateReport("BLOCKED", "compliance_not_pass",
            request.decision_id, request.evidence_hash, identities["reviewer"],
            identities["risk_officer"], identities["auditor"], None)
    if request.unresolved_conflicts:
        return IndependentGateReport("BLOCKED", "unresolved_material_conflicts",
            request.decision_id, request.evidence_hash, identities["reviewer"],
            identities["risk_officer"], identities["auditor"], None)

    signatures = {
        "reviewer": request.reviewer_signature,
        "risk_officer": request.risk_officer_signature,
        "auditor": request.auditor_signature,
    }
    for role, signature in signatures.items():
        if not isinstance(signature, str) or not signature.strip():
            return IndependentGateReport("BLOCKED", role + "_signature_missing",
                request.decision_id, request.evidence_hash, identities["reviewer"],
                identities["risk_officer"], identities["auditor"], None)
    if signature_verifier is None or not callable(signature_verifier):
        return IndependentGateReport("BLOCKED", "trusted_signature_verifier_not_configured",
            request.decision_id, request.evidence_hash, identities["reviewer"],
            identities["risk_officer"], identities["auditor"], None)

    payload = _canonical_payload(request)
    payload_hash = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    for role, signature in signatures.items():
        try:
            verified = signature_verifier(role, identities[role], payload, signature)
        except Exception:
            verified = False
        if verified is not True:
            return IndependentGateReport("BLOCKED", role + "_signature_not_verified",
                request.decision_id, request.evidence_hash, identities["reviewer"],
                identities["risk_officer"], identities["auditor"], payload_hash)
    return IndependentGateReport("READY_FOR_HUMAN_REVIEW",
        "three_independent_signatures_verified_no_approval_or_execution",
        request.decision_id, request.evidence_hash, identities["reviewer"],
        identities["risk_officer"], identities["auditor"], payload_hash)
