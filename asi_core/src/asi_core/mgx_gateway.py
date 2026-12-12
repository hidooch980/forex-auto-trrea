"""Authenticated, in-process ASI↔MGX protocol boundary (v1).

This module validates signed MGX packets and returns a signed ASI receipt.
It is deliberately not a network server, semantic decision engine, or
trading authorization service.
"""
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import hashlib

from .ed25519_auth import (
    Ed25519ProposalAuthenticator,
    Ed25519ProposalEnvelope,
    Ed25519ProposalSigner,
)
from .mgx_adapter import MGXAnalysisPacket, MGXReadOnlyAdapter


@dataclass(frozen=True)
class ASIGatewayResponse:
    request_id: str
    status: str
    reason: str
    decision_state: str
    execution_authorized: bool
    issued_at: str
    evidence_ids: tuple[str, ...]
    signature: Ed25519ProposalEnvelope


class ASIMGXGateway:
    """In-process authenticated request/receipt protocol; no transport or execution."""

    RESPONSE_SPECIALIST = "ASI_CORE"
    RESPONSE_EVIDENCE_REF = "gateway-receipt-v1"

    def __init__(
        self,
        adapter: MGXReadOnlyAdapter,
        *,
        mgx_authenticator: Ed25519ProposalAuthenticator,
        asi_signer: Ed25519ProposalSigner,
        clock=None,
    ) -> None:
        if not isinstance(adapter, MGXReadOnlyAdapter):
            raise TypeError("adapter must be an MGXReadOnlyAdapter")
        if not isinstance(mgx_authenticator, Ed25519ProposalAuthenticator):
            raise TypeError("mgx_authenticator must be an Ed25519ProposalAuthenticator")
        if not isinstance(asi_signer, Ed25519ProposalSigner):
            raise TypeError("asi_signer must be an Ed25519ProposalSigner")
        if asi_signer.specialist_id != self.RESPONSE_SPECIALIST:
            raise ValueError("ASI response signer must use specialist_id ASI_CORE")
        self._adapter = adapter
        self._mgx_authenticator = mgx_authenticator
        self._asi_signer = asi_signer
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    @staticmethod
    def response_manifest(
        request_id: str, status: str, reason: str, decision_state: str,
        execution_authorized: bool, issued_at: str,
    ) -> str:
        return json.dumps({
            "decision_state": decision_state,
            "execution_authorized": execution_authorized,
            "issued_at": issued_at,
            "reason": reason,
            "request_id": request_id,
            "status": status,
            "version": 1,
        }, ensure_ascii=False, sort_keys=True, separators=(",", ":"))

    def handle(
        self,
        packet: MGXAnalysisPacket,
        envelope: Ed25519ProposalEnvelope,
    ) -> ASIGatewayResponse:
        if not isinstance(envelope, Ed25519ProposalEnvelope):
            raise TypeError("envelope must be an Ed25519ProposalEnvelope")
        now = self._clock()
        if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("gateway clock must return a timezone-aware datetime")
        issued_at = now.astimezone(timezone.utc).isoformat()
        result = self._adapter.ingest_signed(
            packet, envelope, authenticator=self._mgx_authenticator,
        )
        status = "RECEIVED_FOR_REVIEW" if result.accepted else "REJECTED"
        reason = result.reason
        # Receipt is not an ASI semantic verdict and never grants execution.
        decision_state = "NOT_EVALUATED"
        manifest = self.response_manifest(
            envelope.proposal_id, status, reason, decision_state, False, issued_at,
        )
        signed = self._asi_signer.sign(
            envelope.proposal_id,
            hashlib.sha256(f"{envelope.proposal_id}:{envelope.nonce}".encode("utf-8")).hexdigest(),
            issued_at,
            manifest,
            (self.RESPONSE_EVIDENCE_REF,),
        )
        return ASIGatewayResponse(
            envelope.proposal_id, status, reason, decision_state, False,
            issued_at, (self.RESPONSE_EVIDENCE_REF,), signed,
        )
