"""Authenticated multi-specialist council intake.

Only verified envelopes contribute reviewer identity, group, position and evidence.
This remains advisory: it never authorizes execution or proves real-world independence.
"""
from dataclasses import dataclass
from typing import Mapping, Sequence

from .authenticated_intake import authenticate_proposal_intake
from .council import CouncilResult, ReviewOpinion, review_claim
from .proposal_auth import HMACProposalAuthenticator, SignedProposalEnvelope


@dataclass(frozen=True)
class TrustedReviewer:
    independence_group: str
    position: str


@dataclass(frozen=True)
class AuthenticatedCouncilIntake:
    accepted: bool
    reason: str
    result: CouncilResult | None = None
    rejected_specialists: tuple[str, ...] = ()
    execution_authorized: bool = False


def review_authenticated_claim(
    envelopes: Sequence[SignedProposalEnvelope],
    *,
    authenticator: HMACProposalAuthenticator,
    trusted_reviewers: Mapping[str, TrustedReviewer],
    available_evidence_ids: set[str],
    min_independent_reviewers: int = 2,
) -> AuthenticatedCouncilIntake:
    """Verify every reviewer envelope before constructing the advisory council.

    The trusted reviewer mapping is administrator-supplied configuration.
    HMAC authenticates possession of a shared secret, not a human or independent
    organization. Any invalid/unmapped envelope rejects the whole council input.
    """
    if not isinstance(authenticator, HMACProposalAuthenticator):
        raise TypeError("authenticator must be an HMACProposalAuthenticator")
    if not isinstance(trusted_reviewers, Mapping):
        raise TypeError("trusted_reviewers must be a mapping")
    if not isinstance(available_evidence_ids, (set, frozenset)):
        raise TypeError("available_evidence_ids must be a set or frozenset")
    if any(not isinstance(value, str) or not value.strip() for value in available_evidence_ids):
        raise ValueError("available evidence IDs must be non-empty strings")
    if not isinstance(envelopes, Sequence) or isinstance(envelopes, (str, bytes)):
        raise TypeError("envelopes must be a sequence")
    if not envelopes:
        return AuthenticatedCouncilIntake(False, "INSUFFICIENT_REVIEW")
    if len(envelopes) > 32:
        return AuthenticatedCouncilIntake(False, "REVIEWER_LIMIT_EXCEEDED")
    opinions: list[ReviewOpinion] = []
    rejected: list[str] = []
    claim_ids: set[str] = set()
    for envelope in envelopes:
        if not isinstance(envelope, SignedProposalEnvelope):
            return AuthenticatedCouncilIntake(False, "INVALID_ENVELOPE_TYPE")
        reviewer = trusted_reviewers.get(envelope.specialist_id)
        if not isinstance(reviewer, TrustedReviewer):
            rejected.append(envelope.specialist_id)
            continue
        intake = authenticate_proposal_intake(
            envelope,
            authenticator=authenticator,
            trusted_independence_groups={
                envelope.specialist_id: reviewer.independence_group,
            },
            available_evidence_ids=available_evidence_ids,
        )
        if not intake.accepted or intake.proposal is None:
            rejected.append(envelope.specialist_id)
            continue
        if (not isinstance(reviewer.position, str)
                or reviewer.position not in {"SUPPORT", "CHALLENGE", "ABSTAIN"}):
            return AuthenticatedCouncilIntake(False, "INVALID_TRUSTED_REVIEW_POSITION")
        claim_ids.add(intake.proposal.proposal_id)
        opinions.append(ReviewOpinion(
            reviewer_id=intake.proposal.specialist_id,
            independence_group=intake.proposal.independence_group,
            claim_id=intake.proposal.proposal_id,
            position=reviewer.position,
            evidence_ids=intake.proposal.evidence_ids,
        ))
    if rejected:
        return AuthenticatedCouncilIntake(
            False, "AUTHENTICATION_OR_TRUST_CONFIGURATION_FAILED",
            rejected_specialists=tuple(sorted(rejected)),
        )
    if len(claim_ids) != 1:
        return AuthenticatedCouncilIntake(False, "CLAIM_ID_MISMATCH")
    try:
        result = review_claim(
            opinions,
            available_evidence_ids=available_evidence_ids,
            min_independent_reviewers=min_independent_reviewers,
        )
    except ValueError as exc:
        return AuthenticatedCouncilIntake(False, f"COUNCIL_INPUT_REJECTED:{exc}")
    return AuthenticatedCouncilIntake(True, "AUTHENTICATED_ADVISORY_REVIEW", result,
                                      execution_authorized=False)
