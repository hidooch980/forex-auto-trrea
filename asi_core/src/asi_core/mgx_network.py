"""Wire codec and authenticated MGX→ASI council handler for mTLS transport.

The handler accepts caller-supplied signed MGX packets and signed reviewer
opinions. It does not retrieve market data or grant execution authority.
"""
from collections.abc import Mapping
from typing import Callable

from .council_journal import SQLiteCouncilJournal
from .ed25519_auth import Ed25519ProposalAuthenticator, Ed25519ProposalEnvelope
from .ed25519_council import Ed25519TrustedReviewer
from .evidence import EvidenceLabel
from .mgx_adapter import MGXAnalysisPacket, MGXEvidence
from .mgx_gateway import ASIMGXGateway
from .mgx_review_pipeline import review_mgx_packet


_ENVELOPE_FIELDS = frozenset({
    "specialist_id", "key_id", "proposal_id", "nonce", "issued_at",
    "summary", "evidence_ids", "signature_hex",
})
_PACKET_FIELDS = frozenset({
    "packet_id", "asset_class", "symbol", "observed_at", "source",
    "summary", "uncertainty", "disposition", "evidence",
})
_EVIDENCE_FIELDS = frozenset({"evidence_id", "source", "label", "observed_at", "content"})


def _bounded_text(value, field: str, limit: int) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f"{field} must be non-empty bounded text")
    return value


def envelope_from_wire(value: dict) -> Ed25519ProposalEnvelope:
    if not isinstance(value, dict) or set(value) != _ENVELOPE_FIELDS:
        raise ValueError("invalid signed envelope wire schema")
    evidence_ids = value["evidence_ids"]
    if (not isinstance(evidence_ids, list) or not evidence_ids or len(evidence_ids) > 128
            or any(not isinstance(item, str) or not item.strip() or len(item) > 256
                   for item in evidence_ids)):
        raise ValueError("invalid signed envelope evidence references")
    return Ed25519ProposalEnvelope(
        _bounded_text(value["specialist_id"], "specialist_id", 128),
        _bounded_text(value["key_id"], "key_id", 128),
        _bounded_text(value["proposal_id"], "proposal_id", 128),
        _bounded_text(value["nonce"], "nonce", 128),
        _bounded_text(value["issued_at"], "issued_at", 64),
        _bounded_text(value["summary"], "summary", 2000),
        tuple(evidence_ids),
        _bounded_text(value["signature_hex"], "signature_hex", 128),
    )


def packet_from_wire(value: dict) -> MGXAnalysisPacket:
    if not isinstance(value, dict) or set(value) != _PACKET_FIELDS:
        raise ValueError("invalid MGX packet wire schema")
    evidence = value["evidence"]
    if not isinstance(evidence, list) or not evidence or len(evidence) > 32:
        raise ValueError("MGX evidence must contain 1 to 32 records")
    records = []
    total_chars = 0
    for item in evidence:
        if not isinstance(item, dict) or set(item) != _EVIDENCE_FIELDS:
            raise ValueError("invalid MGX evidence wire schema")
        content = _bounded_text(item["content"], "evidence.content", 4000)
        total_chars += len(content)
        if total_chars > 4000:
            raise ValueError("MGX evidence exceeds aggregate content limit")
        try:
            label = EvidenceLabel(item["label"])
        except (TypeError, ValueError) as exc:
            raise ValueError("unsupported evidence label") from exc
        records.append(MGXEvidence(
            _bounded_text(item["evidence_id"], "evidence_id", 256),
            _bounded_text(item["source"], "evidence.source", 256),
            label,
            _bounded_text(item["observed_at"], "evidence.observed_at", 64),
            content,
        ))
    return MGXAnalysisPacket(
        _bounded_text(value["packet_id"], "packet_id", 128),
        _bounded_text(value["asset_class"], "asset_class", 16),
        _bounded_text(value["symbol"], "symbol", 24),
        _bounded_text(value["observed_at"], "observed_at", 64),
        _bounded_text(value["source"], "source", 256),
        _bounded_text(value["summary"], "summary", 2000),
        _bounded_text(value["uncertainty"], "uncertainty", 128),
        _bounded_text(value["disposition"], "disposition", 128),
        tuple(records),
    )


def packet_to_wire(packet: MGXAnalysisPacket) -> dict:
    if not isinstance(packet, MGXAnalysisPacket):
        raise TypeError("packet must be an MGXAnalysisPacket")
    if (not isinstance(packet.evidence, tuple) or not 1 <= len(packet.evidence) <= 32
            or any(not isinstance(item, MGXEvidence) for item in packet.evidence)):
        raise ValueError("packet evidence must contain 1 to 32 valid immutable records")
    return {
        "packet_id": packet.packet_id,
        "asset_class": packet.asset_class,
        "symbol": packet.symbol,
        "observed_at": packet.observed_at,
        "source": packet.source,
        "summary": packet.summary,
        "uncertainty": packet.uncertainty,
        "disposition": packet.disposition,
        "evidence": [{
            "evidence_id": item.evidence_id,
            "source": item.source,
            "label": item.label.value,
            "observed_at": item.observed_at,
            "content": item.content,
        } for item in packet.evidence],
    }


def envelope_to_wire(envelope: Ed25519ProposalEnvelope) -> dict:
    if not isinstance(envelope, Ed25519ProposalEnvelope):
        raise TypeError("envelope must be an Ed25519ProposalEnvelope")
    return {
        "specialist_id": envelope.specialist_id,
        "key_id": envelope.key_id,
        "proposal_id": envelope.proposal_id,
        "nonce": envelope.nonce,
        "issued_at": envelope.issued_at,
        "summary": envelope.summary,
        "evidence_ids": list(envelope.evidence_ids),
        "signature_hex": envelope.signature_hex,
    }


def send_signed_mgx_packet(
    client,
    url: str,
    packet: MGXAnalysisPacket,
    mgx_envelope: Ed25519ProposalEnvelope,
    reviewer_envelopes: tuple[Ed25519ProposalEnvelope, ...],
) -> dict:
    """Send one signed MGX packet and its independent signed reviews over mTLS."""
    from .mtls_transport import MutualTLSJSONClient

    if not isinstance(client, MutualTLSJSONClient):
        raise TypeError("client must be a MutualTLSJSONClient")
    if not isinstance(reviewer_envelopes, tuple) or not 2 <= len(reviewer_envelopes) <= 32:
        raise ValueError("reviewer_envelopes must contain 2 to 32 immutable signatures")
    payload = {
        "packet": packet_to_wire(packet),
        "mgx_envelope": envelope_to_wire(mgx_envelope),
        "reviewer_envelopes": [envelope_to_wire(item) for item in reviewer_envelopes],
    }
    return client.post_json(url, payload)


def build_mgx_review_handler(
    *,
    gateway: ASIMGXGateway,
    reviewer_authenticator: Ed25519ProposalAuthenticator,
    trusted_reviewers: Mapping[str, Ed25519TrustedReviewer],
    peer_specialists: Mapping[str, str],
    journal: SQLiteCouncilJournal,
    min_independent_reviewers: int = 2,
) -> Callable[[dict, str], dict]:
    """Build the callback consumed by MutualTLSJSONServer.

    Each TLS client-certificate SHA-256 fingerprint is explicitly mapped to MGX.
    Application-level Ed25519 signatures are still required and independently
    checked. Reviewer envelopes must be signed by configured trusted reviewers.
    """
    if not isinstance(gateway, ASIMGXGateway):
        raise TypeError("gateway must be an ASIMGXGateway")
    if not isinstance(reviewer_authenticator, Ed25519ProposalAuthenticator):
        raise TypeError("reviewer_authenticator must be an Ed25519ProposalAuthenticator")
    if (not gateway.has_durable_mgx_replay_store
            or not reviewer_authenticator.has_durable_replay_store):
        raise ValueError("network MGX review requires durable replay stores for MGX and ASI reviewers")
    if not isinstance(trusted_reviewers, Mapping) or not trusted_reviewers:
        raise ValueError("trusted_reviewers must be a non-empty mapping")
    if not isinstance(peer_specialists, Mapping) or not peer_specialists:
        raise ValueError("peer_specialists must be a non-empty mapping")
    if any(not isinstance(fp, str) or len(fp) != 64
           or any(char not in "0123456789abcdef" for char in fp)
           or specialist != "MGX" for fp, specialist in peer_specialists.items()):
        raise ValueError("peer fingerprint map may authorize only MGX identities")
    if not isinstance(journal, SQLiteCouncilJournal):
        raise TypeError("journal must be a SQLiteCouncilJournal")

    def handle(payload: dict, peer_fingerprint: str) -> dict:
        if peer_specialists.get(peer_fingerprint) != "MGX":
            raise PermissionError("TLS peer is not mapped to MGX")
        if not isinstance(payload, dict) or set(payload) != {
            "packet", "mgx_envelope", "reviewer_envelopes",
        }:
            raise ValueError("invalid MGX request envelope")
        packet = packet_from_wire(payload["packet"])
        mgx_envelope = envelope_from_wire(payload["mgx_envelope"])
        raw_reviewers = payload["reviewer_envelopes"]
        if not isinstance(raw_reviewers, list) or not 2 <= len(raw_reviewers) <= 32:
            raise ValueError("reviewer_envelopes must contain 2 to 32 signatures")
        reviewers = tuple(envelope_from_wire(item) for item in raw_reviewers)
        result = review_mgx_packet(
            packet, mgx_envelope, reviewers,
            gateway=gateway,
            reviewer_authenticator=reviewer_authenticator,
            trusted_reviewers=trusted_reviewers,
            min_independent_reviewers=min_independent_reviewers,
            journal=journal,
        )
        response = {
            "accepted": result.accepted,
            "reason": result.reason,
            "durable": result.durable,
            "execution_authorized": False,
        }
        if result.gateway_response is not None:
            receipt = result.gateway_response
            response["gateway_receipt"] = {
                "request_id": receipt.request_id,
                "status": receipt.status,
                "reason": receipt.reason,
                "decision_state": receipt.decision_state,
                "execution_authorized": False,
                "issued_at": receipt.issued_at,
                "evidence_ids": list(receipt.evidence_ids),
                "proposal_digest": receipt.proposal_digest,
                "signature": envelope_to_wire(receipt.signature),
            }
        if result.council_intake is not None:
            council = result.council_intake
            response["council"] = {
                "accepted": council.accepted,
                "reason": council.reason,
                "execution_authorized": False,
            }
            if council.result is not None:
                response["council"]["result"] = {
                    "claim_id": council.result.claim_id,
                    "status": council.result.status,
                    "reviewers": list(council.result.reviewers),
                    "accepted_evidence_ids": list(council.result.accepted_evidence_ids),
                    "excluded_evidence_ids": list(council.result.excluded_evidence_ids),
                    "limitations": list(council.result.limitations),
                }
        return response

    return handle
