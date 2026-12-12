"""Advisory council intake for Ed25519-authenticated reviewer proposals."""
from dataclasses import dataclass
from typing import Mapping, Sequence

from .council import CouncilResult, ReviewOpinion, review_claim
from .ed25519_auth import Ed25519ProposalAuthenticator, Ed25519ProposalEnvelope
from .ed25519_intake import authenticate_ed25519_intake


@dataclass(frozen=True)
class Ed25519TrustedReviewer:
    independence_group: str
    position: str


@dataclass(frozen=True)
class Ed25519CouncilIntake:
    accepted: bool
    reason: str
    result: CouncilResult | None = None
    rejected_specialists: tuple[str, ...] = ()
    execution_authorized: bool = False


def review_ed25519_claim(
    envelopes: Sequence[Ed25519ProposalEnvelope],
    *,
    authenticator: Ed25519ProposalAuthenticator,
    trusted_reviewers: Mapping[str, Ed25519TrustedReviewer],
    available_evidence_ids: set[str],
    min_independent_reviewers: int = 2,
) -> Ed25519CouncilIntake:
    if not isinstance(authenticator, Ed25519ProposalAuthenticator):
        raise TypeError("authenticator must be an Ed25519ProposalAuthenticator")
    if not isinstance(trusted_reviewers, Mapping):
        raise TypeError("trusted_reviewers must be a mapping")
    if not isinstance(available_evidence_ids, (set, frozenset)):
        raise TypeError("available_evidence_ids must be a set or frozenset")
    if any(not isinstance(value, str) or not value.strip() for value in available_evidence_ids):
        raise ValueError("available evidence IDs must be non-empty strings")
    if (not isinstance(min_independent_reviewers, int)
            or isinstance(min_independent_reviewers, bool)
            or min_independent_reviewers < 2):
        raise ValueError("min_independent_reviewers must be an integer of at least two")
    if not isinstance(envelopes, Sequence) or isinstance(envelopes, (str, bytes)):
        raise TypeError("envelopes must be a sequence")
    if not envelopes:
        return Ed25519CouncilIntake(False, "INSUFFICIENT_REVIEW")
    if len(envelopes) > 32:
        return Ed25519CouncilIntake(False, "REVIEWER_LIMIT_EXCEEDED")
    opinions: list[ReviewOpinion] = []
    rejected: list[str] = []
    claim_ids: set[str] = set()
    for envelope in envelopes:
        if not isinstance(envelope, Ed25519ProposalEnvelope):
            return Ed25519CouncilIntake(False, "INVALID_ENVELOPE_TYPE")
        reviewer = trusted_reviewers.get(envelope.specialist_id)
        if not isinstance(reviewer, Ed25519TrustedReviewer):
            rejected.append(envelope.specialist_id)
            continue
        intake = authenticate_ed25519_intake(
            envelope, authenticator=authenticator,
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
            return Ed25519CouncilIntake(False, "INVALID_TRUSTED_REVIEW_POSITION")
        claim_ids.add(intake.proposal.proposal_id)
        opinions.append(ReviewOpinion(
            reviewer_id=intake.proposal.specialist_id,
            independence_group=intake.proposal.independence_group,
            claim_id=intake.proposal.proposal_id,
            position=reviewer.position,
            evidence_ids=intake.proposal.evidence_ids,
        ))
    if rejected:
        return Ed25519CouncilIntake(
            False, "AUTHENTICATION_OR_TRUST_CONFIGURATION_FAILED",
            rejected_specialists=tuple(sorted(rejected)),
        )
    if len(claim_ids) != 1:
        return Ed25519CouncilIntake(False, "CLAIM_ID_MISMATCH")
    try:
        result = review_claim(
            opinions, available_evidence_ids=available_evidence_ids,
            min_independent_reviewers=min_independent_reviewers,
        )
    except ValueError as exc:
        return Ed25519CouncilIntake(False, f"COUNCIL_INPUT_REJECTED:{exc}")
    return Ed25519CouncilIntake(True, "ED25519_AUTHENTICATED_ADVISORY_REVIEW",
                                result, execution_authorized=False)
