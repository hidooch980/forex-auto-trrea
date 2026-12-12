"""Authenticated proposal intake; authentication is not truth or execution authority."""
from dataclasses import dataclass
from typing import Mapping

from .proposal_auth import HMACProposalAuthenticator, SignedProposalEnvelope


@dataclass(frozen=True)
class AuthenticatedProposal:
    specialist_id: str
    independence_group: str
    proposal_id: str
    summary: str
    evidence_ids: tuple[str, ...]
    authentication_method: str = "HMAC_SHARED_SECRET"
    execution_authorized: bool = False


@dataclass(frozen=True)
class ProposalIntakeResult:
    accepted: bool
    reason: str
    proposal: AuthenticatedProposal | None = None
    execution_authorized: bool = False


def authenticate_proposal_intake(
    envelope: SignedProposalEnvelope,
    *,
    authenticator: HMACProposalAuthenticator,
    trusted_independence_groups: Mapping[str, str],
    available_evidence_ids: set[str],
) -> ProposalIntakeResult:
    """Verify a proposal and bind its identity to configured metadata.

    The group mapping is trusted configuration, not proof of real-world
    reviewer independence. The caller must not treat acceptance as validation
    of the proposal's claims, nor as permission to execute an action.
    """
    if not isinstance(authenticator, HMACProposalAuthenticator):
        raise TypeError("authenticator must be an HMACProposalAuthenticator")
    if not isinstance(trusted_independence_groups, Mapping):
        raise TypeError("trusted_independence_groups must be a mapping")
    if not isinstance(available_evidence_ids, (set, frozenset)):
        raise TypeError("available_evidence_ids must be a set or frozenset")
    if any(not isinstance(value, str) or not value.strip() for value in available_evidence_ids):
        raise ValueError("available evidence IDs must be non-empty strings")
    verification = authenticator.verify(envelope)
    if not verification.accepted:
        return ProposalIntakeResult(False, verification.reason)
    group = trusted_independence_groups.get(verification.specialist_id)
    if not isinstance(group, str) or not group.strip():
        return ProposalIntakeResult(False, "UNTRUSTED_OR_UNMAPPED_SPECIALIST")
    missing = sorted(set(verification.evidence_ids) - available_evidence_ids)
    if missing:
        return ProposalIntakeResult(False, "UNAVAILABLE_EVIDENCE")
    proposal = AuthenticatedProposal(
        specialist_id=verification.specialist_id,
        independence_group=group,
        proposal_id=verification.proposal_id,
        summary=envelope.summary,
        evidence_ids=verification.evidence_ids,
    )
    return ProposalIntakeResult(True, "AUTHENTICATED_PROPOSAL_ACCEPTED", proposal, False)
