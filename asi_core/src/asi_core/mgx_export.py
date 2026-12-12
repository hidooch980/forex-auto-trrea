"""Producer-side, offline export of an MGX central dossier as a signed ASI packet.

The caller must supply the actual evidence bodies. This module never fetches,
invents, or reconstructs market data and never grants execution authority.
"""
from dataclasses import dataclass
from datetime import datetime, timezone
import json

from .ed25519_auth import Ed25519ProposalEnvelope, Ed25519ProposalSigner
from .evidence import EvidenceLabel
from .mgx_adapter import MGXAnalysisPacket, MGXEvidence, MGXReadOnlyAdapter


@dataclass(frozen=True)
class MGXEvidenceMaterial:
    evidence_id: str
    source: str
    label: EvidenceLabel
    observed_at: str
    content: str


def _aware(value: str, field: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} is required")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field} must include a timezone")
    return parsed.astimezone(timezone.utc)


def sign_central_dossier(
    dossier,
    evidence_material: tuple[MGXEvidenceMaterial, ...],
    *,
    signer: Ed25519ProposalSigner,
    asset_class: str,
    nonce: str,
) -> tuple[MGXAnalysisPacket, Ed25519ProposalEnvelope]:
    """Convert a CentralDossier-like MGX record plus supplied source bodies to a signed packet.

    No market data is inferred. Evidence IDs must match the dossier exactly,
    every source must be declared by the dossier, and evidence cannot postdate
    the dossier's as-of timestamp.
    """
    if not isinstance(signer, Ed25519ProposalSigner):
        raise TypeError("signer must be an Ed25519ProposalSigner")
    if asset_class not in {"FOREX", "CRYPTO"}:
        raise ValueError("asset_class must be FOREX or CRYPTO")
    required = (
        "dossier_id", "instrument_id", "as_of_utc", "disposition",
        "evidence_ids", "source_ids", "unresolved_limitations", "governance_flags",
        "status",
    )
    if any(not hasattr(dossier, field) for field in required):
        raise TypeError("dossier is missing required MGX CentralDossier fields")
    if not isinstance(evidence_material, tuple) or not evidence_material:
        raise ValueError("evidence_material must be a non-empty immutable tuple")
    if len(evidence_material) > 32:
        raise ValueError("evidence material exceeds the packet evidence limit")
    as_of = _aware(dossier.as_of_utc, "dossier.as_of_utc")
    expected_ids = tuple(dossier.evidence_ids)
    supplied_ids = tuple(item.evidence_id for item in evidence_material
                         if isinstance(item, MGXEvidenceMaterial))
    if len(supplied_ids) != len(evidence_material) or len(set(supplied_ids)) != len(supplied_ids):
        raise ValueError("evidence material contains invalid or duplicate records")
    if set(supplied_ids) != set(expected_ids) or len(supplied_ids) != len(expected_ids):
        raise ValueError("evidence IDs must exactly match the dossier")
    source_ids = set(dossier.source_ids)
    converted = []
    total_chars = 0
    for item in evidence_material:
        if not isinstance(item.label, EvidenceLabel):
            raise ValueError("evidence labels must use the EvidenceLabel enum")
        if not isinstance(item.source, str) or item.source not in source_ids:
            raise ValueError("evidence source is not declared by the dossier")
        if not isinstance(item.content, str) or not item.content.strip():
            raise ValueError("actual evidence content is required")
        observed = _aware(item.observed_at, "evidence.observed_at")
        if observed > as_of:
            raise ValueError("evidence cannot postdate the dossier as-of time")
        total_chars += len(item.content)
        if len(item.content) > 4000 or total_chars > 4000:
            raise ValueError("evidence content exceeds adapter size limits")
        converted.append(MGXEvidence(
            item.evidence_id, item.source, item.label, item.observed_at, item.content,
        ))
    limitations = tuple(dossier.unresolved_limitations)
    flags = tuple(dossier.governance_flags)
    uncertainty = ";".join((*limitations, *flags)) or "NOT_QUANTIFIED"
    if len(uncertainty) > 128:
        raise ValueError("dossier uncertainty metadata exceeds packet bounds")
    status = getattr(dossier.status, "value", dossier.status)
    summary = json.dumps({
        "dossier_id": dossier.dossier_id,
        "instrument_id": dossier.instrument_id,
        "status": status,
        "evidence_ids": list(expected_ids),
        "source_ids": sorted(source_ids),
        "limitations": list(limitations),
        "governance_flags": list(flags),
    }, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    packet = MGXAnalysisPacket(
        packet_id=dossier.dossier_id,
        asset_class=asset_class,
        symbol=dossier.instrument_id,
        observed_at=dossier.as_of_utc,
        source="MGX_CENTRAL_DOSSIER",
        summary=summary,
        uncertainty=uncertainty,
        disposition=dossier.disposition,
        evidence=tuple(converted),
    )
    manifest = MGXReadOnlyAdapter.signing_manifest(packet)
    envelope = signer.sign(
        packet.packet_id, nonce, packet.observed_at, manifest,
        tuple(item.evidence_id for item in packet.evidence),
    )
    return packet, envelope
