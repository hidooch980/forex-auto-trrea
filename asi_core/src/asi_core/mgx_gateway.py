"""Authenticated, in-process ASI↔MGX protocol boundary (v1).

Validates signed MGX packets, hands accepted proposals/evidence to the caller,
and returns a signed ASI receipt. No network, semantic decision, or execution.
"""
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json

from .ed25519_auth import (
    Ed25519ProposalAuthenticator,
    Ed25519ProposalEnvelope,
    Ed25519ProposalSigner,
)
from .evidence import EvidenceRecord
from .mgx_adapter import MGXAnalysisPacket, MGXReadOnlyAdapter
from .orchestrator import SpecialistProposal


@dataclass(frozen=True)
class ASIGatewayResponse:
    request_id: str
    status: str
    reason: str
    decision_state: str
    execution_authorized: bool
    issued_at: str
    evidence_ids: tuple[str, ...]
    proposal_digest: str
    proposal: SpecialistProposal | None
    evidence: tuple[EvidenceRecord, ...]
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
        if clock is not None and not callable(clock):
            raise TypeError("clock must be callable")
        self._adapter = adapter
        self._mgx_authenticator = mgx_authenticator
        self._asi_signer = asi_signer
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    @property
    def has_durable_mgx_replay_store(self) -> bool:
        """Whether MGX envelope replay protection survives process restarts."""
        return self._mgx_authenticator.has_durable_replay_store

    @staticmethod
    def _accepted_payload_digest(
        proposal: SpecialistProposal, evidence: tuple[EvidenceRecord, ...],
    ) -> str:
        body = {
            "proposal": {
                "specialist": proposal.specialist,
                "summary": proposal.summary,
                "evidence_ids": list(proposal.evidence_ids),
                "uncertainty": proposal.uncertainty,
                "disposition": proposal.disposition,
            },
            "evidence": [
                {
                    "evidence_id": item.evidence_id,
                    "source": item.source,
                    "label": item.label.value,
                    "observed_at": item.observed_at,
                    "content_sha256": hashlib.sha256(item.content.encode("utf-8")).hexdigest(),
                }
                for item in evidence
            ],
        }
        canonical = json.dumps(
            body, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
        ).encode("utf-8")
        return hashlib.sha256(canonical).hexdigest()

    @staticmethod
    def response_manifest(
        request_id: str, status: str, reason: str, decision_state: str,
        execution_authorized: bool, issued_at: str, proposal_digest: str,
    ) -> str:
        return json.dumps({
            "decision_state": decision_state,
            "execution_authorized": execution_authorized,
            "issued_at": issued_at,
            "proposal_digest": proposal_digest,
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
        # A receipt is not a semantic ASI verdict and never grants execution.
        decision_state = "NOT_EVALUATED"
        proposal = result.proposal if result.accepted else None
        evidence = result.evidence if result.accepted else ()
        proposal_digest = (
            self._accepted_payload_digest(proposal, evidence)
            if proposal is not None else ""
        )
        response_evidence_ids = (
            tuple(item.evidence_id for item in evidence)
            if evidence else (self.RESPONSE_EVIDENCE_REF,)
        )
        manifest = self.response_manifest(
            envelope.proposal_id, status, reason, decision_state, False,
            issued_at, proposal_digest,
        )
        signed = self._asi_signer.sign(
            envelope.proposal_id,
            hashlib.sha256(
                f"{envelope.proposal_id}:{envelope.nonce}".encode("utf-8")
            ).hexdigest(),
            issued_at,
            manifest,
            response_evidence_ids,
        )
        return ASIGatewayResponse(
            envelope.proposal_id, status, reason, decision_state, False,
            issued_at, response_evidence_ids, proposal_digest,
            proposal, evidence, signed,
        )
