"""Explicit read-only pipeline from signed MGX packets into the ASI advisory council.

A successful pipeline means authenticated council processing completed. When a
journal is supplied, the exact advisory outcome is durably appended before success
is returned. It never means the claim is true or any action/trade is authorized.
"""
from dataclasses import dataclass
from typing import Mapping, Sequence

from .ed25519_auth import Ed25519ProposalAuthenticator, Ed25519ProposalEnvelope
from .ed25519_council import (
    Ed25519CouncilIntake, Ed25519TrustedReviewer, review_ed25519_claim,
)
from .mgx_adapter import MGXAnalysisPacket
from .mgx_gateway import ASIGatewayResponse, ASIMGXGateway
from .council_journal import CouncilJournalRecord, SQLiteCouncilJournal


@dataclass(frozen=True)
class MGXReviewPipelineResult:
    accepted: bool
    reason: str
    gateway_response: ASIGatewayResponse | None = None
    council_intake: Ed25519CouncilIntake | None = None
    journal_record: CouncilJournalRecord | None = None
    durable: bool = False
    execution_authorized: bool = False


def review_mgx_packet(
    packet: MGXAnalysisPacket,
    mgx_envelope: Ed25519ProposalEnvelope,
    reviewer_envelopes: Sequence[Ed25519ProposalEnvelope],
    *,
    gateway: ASIMGXGateway,
    reviewer_authenticator: Ed25519ProposalAuthenticator,
    trusted_reviewers: Mapping[str, Ed25519TrustedReviewer],
    min_independent_reviewers: int = 2,
    journal: SQLiteCouncilJournal | None = None,
) -> MGXReviewPipelineResult:
    """Authenticate MGX and ASI reviewers, preserving disagreement.

    Reviewers sign the exact MGX packet_id and cite only evidence in the
    authenticated packet. MGX cannot count as an ASI reviewer. If a journal is
    supplied, failure to persist the outcome fails the pipeline closed.
    """
    if not isinstance(gateway, ASIMGXGateway):
        raise TypeError("gateway must be an ASIMGXGateway")
    if not isinstance(reviewer_authenticator, Ed25519ProposalAuthenticator):
        raise TypeError("reviewer_authenticator must be an Ed25519ProposalAuthenticator")
    if not isinstance(trusted_reviewers, Mapping):
        raise TypeError("trusted_reviewers must be a mapping")
    if not isinstance(reviewer_envelopes, Sequence) or isinstance(reviewer_envelopes, (str, bytes)):
        raise TypeError("reviewer_envelopes must be a sequence")
    if journal is not None and not isinstance(journal, SQLiteCouncilJournal):
        raise TypeError("journal must be a SQLiteCouncilJournal or None")
    if not isinstance(packet, MGXAnalysisPacket):
        return MGXReviewPipelineResult(False, "INVALID_PACKET_TYPE")
    if not isinstance(mgx_envelope, Ed25519ProposalEnvelope):
        return MGXReviewPipelineResult(False, "INVALID_MGX_ENVELOPE")
    if not reviewer_envelopes:
        return MGXReviewPipelineResult(False, "INSUFFICIENT_ASI_REVIEWERS")

    try:
        receipt = gateway.handle(packet, mgx_envelope)
    except Exception:
        return MGXReviewPipelineResult(False, "GATEWAY_REQUEST_REJECTED")
    if receipt.status != "RECEIVED_FOR_REVIEW" or receipt.proposal is None:
        return MGXReviewPipelineResult(False, "MGX_PACKET_NOT_ACCEPTED",
                                       gateway_response=receipt)
    if receipt.decision_state != "NOT_EVALUATED" or receipt.execution_authorized:
        return MGXReviewPipelineResult(False, "INVALID_GATEWAY_AUTHORITY_STATE",
                                       gateway_response=receipt)
    if any(
        not isinstance(envelope, Ed25519ProposalEnvelope)
        or envelope.specialist_id == "MGX"
        or envelope.proposal_id != packet.packet_id
        for envelope in reviewer_envelopes
    ):
        return MGXReviewPipelineResult(
            False, "INVALID_OR_NON_INDEPENDENT_REVIEWER_ENVELOPE",
            gateway_response=receipt,
        )

    evidence_ids = {item.evidence_id for item in receipt.evidence}
    council = review_ed25519_claim(
        reviewer_envelopes, authenticator=reviewer_authenticator,
        trusted_reviewers=trusted_reviewers,
        available_evidence_ids=evidence_ids,
        min_independent_reviewers=min_independent_reviewers,
    )
    if not council.accepted or council.result is None:
        return MGXReviewPipelineResult(
            False, "ASI_COUNCIL_INTAKE_REJECTED:" + council.reason,
            gateway_response=receipt, council_intake=council,
        )

    journal_record = None
    if journal is not None:
        try:
            journal_record = journal.append(
                packet.packet_id, council.result, recorded_at=receipt.issued_at,
            )
        except Exception:
            return MGXReviewPipelineResult(
                False, "COUNCIL_JOURNAL_WRITE_FAILED",
                gateway_response=receipt, council_intake=council,
            )
    return MGXReviewPipelineResult(
        True,
        ("ASI_COUNCIL_REVIEW_DURABLY_RECORDED:" if journal_record is not None
         else "ASI_COUNCIL_REVIEW_COMPLETED_NOT_PERSISTED:") + council.result.status,
        gateway_response=receipt, council_intake=council,
        journal_record=journal_record, durable=journal_record is not None,
        execution_authorized=False,
    )
