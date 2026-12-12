"""Evidence-checked intake for Ed25519-authenticated specialist proposals."""
from dataclasses import dataclass
from typing import Mapping

from .ed25519_auth import Ed25519ProposalAuthenticator, Ed25519ProposalEnvelope


@dataclass(frozen=True)
class AuthenticatedEd25519Proposal:
    specialist_id: str
    key_id: str
    independence_group: str
    proposal_id: str
    summary: str
    evidence_ids: tuple[str, ...]
    authentication_method: str = "ED25519_PUBLIC_KEY"
    execution_authorized: bool = False


@dataclass(frozen=True)
class Ed25519IntakeResult:
    accepted: bool
    reason: str
    proposal: AuthenticatedEd25519Proposal | None = None
    execution_authorized: bool = False


def authenticate_ed25519_intake(
    envelope: Ed25519ProposalEnvelope,
    *,
    authenticator: Ed25519ProposalAuthenticator,
    trusted_independence_groups: Mapping[str, str],
    available_evidence_ids: set[str],
) -> Ed25519IntakeResult:
    if not isinstance(authenticator, Ed25519ProposalAuthenticator):
        raise TypeError("authenticator must be an Ed25519ProposalAuthenticator")
    if not isinstance(trusted_independence_groups, Mapping):
        raise TypeError("trusted_independence_groups must be a mapping")
    if not isinstance(available_evidence_ids, (set, frozenset)):
        raise TypeError("available_evidence_ids must be a set or frozenset")
    if any(not isinstance(value, str) or not value.strip() for value in available_evidence_ids):
        raise ValueError("available evidence IDs must be non-empty strings")
    verification = authenticator.verify(envelope)
    if not verification.accepted:
        return Ed25519IntakeResult(False, verification.reason)
    group = trusted_independence_groups.get(verification.specialist_id)
    if not isinstance(group, str) or not group.strip():
        return Ed25519IntakeResult(False, "UNTRUSTED_OR_UNMAPPED_SPECIALIST")
    if not set(verification.evidence_ids).issubset(available_evidence_ids):
        return Ed25519IntakeResult(False, "UNAVAILABLE_EVIDENCE")
    return Ed25519IntakeResult(
        True, "AUTHENTICATED_ED25519_PROPOSAL_ACCEPTED",
        AuthenticatedEd25519Proposal(
            verification.specialist_id, verification.key_id, group,
            verification.proposal_id, envelope.summary,
            verification.evidence_ids,
        ),
        False,
    )
