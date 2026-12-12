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


def _string_tuple(value, field: str, *, allow_empty: bool = False) -> tuple[str, ...]:
    if not isinstance(value, tuple):
        raise ValueError(f"{field} must be an immutable tuple")
    if not allow_empty and not value:
        raise ValueError(f"{field} must not be empty")
    if any(not isinstance(item, str) or not item.strip() for item in value):
        raise ValueError(f"{field} must contain non-empty strings")
    if len(set(value)) != len(value):
        raise ValueError(f"{field} must not contain duplicates")
    return value


def sign_central_dossier(
    dossier,
    evidence_material: tuple[MGXEvidenceMaterial, ...],
    *,
    signer: Ed25519ProposalSigner,
    asset_class: str,
    nonce: str,
) -> tuple[MGXAnalysisPacket, Ed25519ProposalEnvelope]:
    """Convert a CentralDossier-like MGX record plus supplied source bodies to a signed packet.

    Evidence order must exactly match the dossier's ordered references. Every
    source must be declared by the dossier, and evidence cannot postdate its
    as-of timestamp. This is a serialization/signing boundary, not a live feed.
    """
    if not isinstance(signer, Ed25519ProposalSigner):
        raise TypeError("signer must be an Ed25519ProposalSigner")
    if not isinstance(asset_class, str) or asset_class not in {"FOREX", "CRYPTO"}:
        raise ValueError("asset_class must be FOREX or CRYPTO")
    required = (
        "dossier_id", "instrument_id", "hall_id", "as_of_utc", "disposition",
        "packet_count", "departments_covered", "stances", "evidence_ids",
        "source_ids", "unresolved_limitations", "governance_flags", "status",
    )
    if any(not hasattr(dossier, field) for field in required):
        raise TypeError("dossier is missing required MGX CentralDossier fields")
    for field in ("dossier_id", "instrument_id", "disposition"):
        value = getattr(dossier, field)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"dossier.{field} must be a non-empty string")
    if len(dossier.dossier_id) > 128 or len(dossier.instrument_id) > 24:
        raise ValueError("dossier identity fields exceed packet bounds")
    if not isinstance(dossier.hall_id, str) or not dossier.hall_id.strip() or len(dossier.hall_id) > 64:
        raise ValueError("dossier.hall_id must be non-empty bounded text")
    if (not isinstance(dossier.packet_count, int) or isinstance(dossier.packet_count, bool)
            or dossier.packet_count < 0 or dossier.packet_count > 10000):
        raise ValueError("dossier.packet_count must be a bounded non-negative integer")
    if dossier.disposition not in {
        "STOP_AND_ESCALATE", "INSUFFICIENT_EVIDENCE",
        "NO_TRADE_PENDING_RESOLUTION", "RESEARCH_ONLY_HUMAN_REVIEW",
    }:
        raise ValueError("dossier disposition is not a recognized MGX research state")
    if not isinstance(evidence_material, tuple) or not evidence_material:
        raise ValueError("evidence_material must be a non-empty immutable tuple")
    if len(evidence_material) > 32:
        raise ValueError("evidence material exceeds the packet evidence limit")

    as_of = _aware(dossier.as_of_utc, "dossier.as_of_utc")
    expected_ids = _string_tuple(dossier.evidence_ids, "dossier.evidence_ids")
    source_ids = _string_tuple(dossier.source_ids, "dossier.source_ids")
    departments = _string_tuple(dossier.departments_covered, "dossier.departments_covered", allow_empty=True)
    stances = _string_tuple(dossier.stances, "dossier.stances", allow_empty=True)
    limitations = _string_tuple(
        dossier.unresolved_limitations, "dossier.unresolved_limitations", allow_empty=True,
    )
    flags = _string_tuple(dossier.governance_flags, "dossier.governance_flags", allow_empty=True)
    if len(source_ids) > 32 or len(departments) > 64 or len(stances) > 4:
        raise ValueError("dossier collection fields exceed packet bounds")
    if any(len(value) > 128 for value in (*source_ids, *departments, *stances)):
        raise ValueError("dossier collection item exceeds packet bounds")
    if any(value not in {"BULLISH", "BEARISH", "NEUTRAL", "NO_VIEW"} for value in stances):
        raise ValueError("dossier contains an unsupported market stance")
    if len(limitations) > 64 or len(flags) > 64:
        raise ValueError("dossier limitation or governance collections exceed packet bounds")
    if any(len(value) > 512 for value in (*limitations, *flags)):
        raise ValueError("dossier limitation or governance item exceeds packet bounds")
    if len(departments) > dossier.packet_count:
        raise ValueError("dossier department coverage exceeds its packet count")
    supplied_ids = tuple(
        item.evidence_id for item in evidence_material
        if isinstance(item, MGXEvidenceMaterial)
    )
    if len(supplied_ids) != len(evidence_material):
        raise ValueError("evidence material contains invalid records")
    if supplied_ids != expected_ids:
        raise ValueError("evidence IDs and order must exactly match the dossier")

    converted = []
    total_chars = 0
    declared_sources = set(source_ids)
    for item in evidence_material:
        if not isinstance(item.label, EvidenceLabel):
            raise ValueError("evidence labels must use the EvidenceLabel enum")
        if not isinstance(item.source, str) or item.source not in declared_sources:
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

    uncertainty = ";".join((*limitations, *flags)) or "NOT_QUANTIFIED"
    if len(uncertainty) > 128:
        raise ValueError("dossier uncertainty metadata exceeds packet bounds")
    status = getattr(dossier.status, "value", dossier.status)
    if not isinstance(status, str) or status not in {
        "READY_FOR_HUMAN_REVIEW", "INSUFFICIENT_EVIDENCE",
        "CONFLICTED_NO_TRADE", "BLOCKED_BY_RISK_OR_AUDIT",
    }:
        raise ValueError("dossier.status is not a recognized MGX CentralDossier status")
    summary = json.dumps({
        "dossier_id": dossier.dossier_id,
        "instrument_id": dossier.instrument_id,
        "hall_id": dossier.hall_id,
        "packet_count": dossier.packet_count,
        "departments_covered": list(departments),
        "stances": list(stances),
        "status": status,
        "evidence_ids": list(expected_ids),
        "source_ids": list(source_ids),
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
