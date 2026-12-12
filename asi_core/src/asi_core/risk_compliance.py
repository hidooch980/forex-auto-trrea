"""Fail-closed integration gate for independent risk and compliance opinions.

This is an advisory control primitive, not an authenticated identity system and
not an execution gateway. A passing result only permits human review.
"""
from dataclasses import dataclass
from typing import Iterable


@dataclass(frozen=True)
class ControlOpinion:
    domain: str
    reviewer_id: str
    independence_group: str
    disposition: str
    evidence_ids: tuple[str, ...]


@dataclass(frozen=True)
class RiskComplianceDecision:
    proposal_id: str
    status: str
    risk_reviewer: str
    compliance_reviewer: str
    accepted_evidence_ids: tuple[str, ...]
    excluded_evidence_ids: tuple[str, ...]
    blockers: tuple[str, ...]
    human_review_required: bool = True
    execution_authorized: bool = False


_REQUIRED_DOMAINS = frozenset({"RISK", "COMPLIANCE"})
_DISPOSITIONS = frozenset({"APPROVE_FOR_REVIEW", "VETO", "ABSTAIN"})


def evaluate_risk_compliance(
    proposal_id: str,
    opinions: Iterable[ControlOpinion],
    *,
    available_evidence_ids: set[str],
) -> RiskComplianceDecision:
    """Require one distinct risk and compliance opinion; any veto blocks.

    Reviewer/group strings are assertions supplied by the caller. This function
    does not authenticate people, verify signatures, or authorize execution.
    """
    if not isinstance(proposal_id, str) or not proposal_id.strip():
        raise ValueError("proposal_id is required")
    items = tuple(opinions)
    if any(not isinstance(item, ControlOpinion) for item in items):
        raise TypeError("all opinions must be ControlOpinion instances")
    if len(items) != 2 or {item.domain for item in items} != _REQUIRED_DOMAINS:
        return RiskComplianceDecision(
            proposal_id, "BLOCKED_MISSING_OR_DUPLICATE_DOMAIN", "", "",
            (), (), ("Exactly one RISK and one COMPLIANCE opinion are required.",),
        )
    for item in items:
        if (not isinstance(item.reviewer_id, str) or not item.reviewer_id.strip()
                or not isinstance(item.independence_group, str)
                or not item.independence_group.strip()):
            raise ValueError("reviewer identity and independence group are required")
        if item.disposition not in _DISPOSITIONS:
            raise ValueError("unsupported control disposition")
        if not isinstance(item.evidence_ids, tuple):
            raise TypeError("evidence_ids must be an immutable tuple")
    if len({item.reviewer_id for item in items}) != 2:
        return RiskComplianceDecision(
            proposal_id, "BLOCKED_NON_INDEPENDENT_REVIEW",
            next((x.reviewer_id for x in items if x.domain == "RISK"), ""),
            next((x.reviewer_id for x in items if x.domain == "COMPLIANCE"), ""),
            (), (), ("Risk and compliance reviewers must be distinct.",),
        )
    if len({item.independence_group for item in items}) != 2:
        return RiskComplianceDecision(
            proposal_id, "BLOCKED_NON_INDEPENDENT_REVIEW",
            next(x.reviewer_id for x in items if x.domain == "RISK"),
            next(x.reviewer_id for x in items if x.domain == "COMPLIANCE"),
            (), (), ("Risk and compliance independence groups must differ.",),
        )
    risk = next(x for x in items if x.domain == "RISK")
    compliance = next(x for x in items if x.domain == "COMPLIANCE")
    cited = {e for item in items for e in item.evidence_ids}
    accepted = tuple(sorted(cited & available_evidence_ids))
    excluded = tuple(sorted(cited - available_evidence_ids))
    blockers = []
    if excluded:
        blockers.append("UNAVAILABLE_EVIDENCE")
    if risk.disposition == "VETO":
        blockers.append("RISK_VETO")
    if compliance.disposition == "VETO":
        blockers.append("COMPLIANCE_VETO")
    if risk.disposition == "ABSTAIN" or compliance.disposition == "ABSTAIN":
        blockers.append("ABSTENTION")
    if not risk.evidence_ids or not compliance.evidence_ids:
        blockers.append("MISSING_DOMAIN_EVIDENCE")
    if blockers:
        status = "BLOCKED"
    else:
        status = "HUMAN_REVIEW_REQUIRED"
    return RiskComplianceDecision(
        proposal_id, status, risk.reviewer_id, compliance.reviewer_id,
        accepted, excluded, tuple(blockers), True, False,
    )
