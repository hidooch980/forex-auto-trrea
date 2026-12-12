"""Read-only MGX packet adapter. No network, broker, filesystem, or execution access."""
from dataclasses import dataclass
from datetime import datetime, timezone
from threading import Lock
import hashlib
import json
import re

from .evidence import EvidenceRecord, EvidenceLabel
from .ed25519_auth import Ed25519ProposalAuthenticator, Ed25519ProposalEnvelope
from .orchestrator import SpecialistProposal
from .specialist_boundary import (
    SpecialistAccessBoundary, SpecialistOperation, SpecialistRequest,
)


_SYMBOL = re.compile(r"^[A-Z0-9._-]{3,24}$")
_ASSET_CLASSES = frozenset({"FOREX", "CRYPTO"})


@dataclass(frozen=True)
class MGXEvidence:
    evidence_id: str
    source: str
    label: EvidenceLabel
    observed_at: str
    content: str

    def to_record(self) -> EvidenceRecord:
        return EvidenceRecord(
            self.evidence_id, self.source, self.label, self.observed_at, self.content,
        )


@dataclass(frozen=True)
class MGXAnalysisPacket:
    packet_id: str
    asset_class: str
    symbol: str
    observed_at: str
    source: str
    summary: str
    uncertainty: str
    disposition: str
    evidence: tuple[MGXEvidence, ...]


@dataclass(frozen=True)
class MGXAdapterResult:
    accepted: bool
    reason: str
    specialist: str
    scope: str
    proposal: SpecialistProposal | None = None
    evidence: tuple[EvidenceRecord, ...] = ()
    execution_authorized: bool = False
    packet_id: str = ""


class MGXReadOnlyAdapter:
    """Validates a caller-supplied MGX packet; it does not fetch or execute MGX."""

    SPECIALIST = "MGX"

    def __init__(
        self,
        boundary: SpecialistAccessBoundary,
        *,
        max_summary_chars: int = 2000,
        max_evidence_count: int = 32,
        max_evidence_chars: int = 4000,
        max_age_seconds: int = 900,
        max_future_skew_seconds: int = 30,
        clock=None,
        nonce_store=None,
    ) -> None:
        if not isinstance(boundary, SpecialistAccessBoundary):
            raise TypeError("boundary must be a SpecialistAccessBoundary")
        for name, value in (
            ("max_summary_chars", max_summary_chars),
            ("max_evidence_count", max_evidence_count),
            ("max_evidence_chars", max_evidence_chars),
        ):
            if not isinstance(value, int) or isinstance(value, bool) or value < 1:
                raise ValueError(f"{name} must be a positive integer")
        if not isinstance(max_age_seconds, int) or isinstance(max_age_seconds, bool) or max_age_seconds < 1:
            raise ValueError("max_age_seconds must be a positive integer")
        if not isinstance(max_future_skew_seconds, int) or isinstance(max_future_skew_seconds, bool) or max_future_skew_seconds < 0:
            raise ValueError("max_future_skew_seconds must be a non-negative integer")
        if clock is not None and not callable(clock):
            raise TypeError("clock must be callable")
        if nonce_store is not None and not callable(getattr(nonce_store, "reserve", None)):
            raise TypeError("nonce_store must provide reserve(specialist_id, key_id, nonce)")
        self._boundary = boundary
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._max_age_seconds = max_age_seconds
        self._max_future_skew_seconds = max_future_skew_seconds
        self._nonce_store = nonce_store
        self._seen_packet_ids: set[str] = set()
        self._seen_lock = Lock()
        self._max_summary_chars = max_summary_chars
        self._max_evidence_count = max_evidence_count
        self._max_evidence_chars = max_evidence_chars

    @staticmethod
    def signing_manifest(packet: MGXAnalysisPacket) -> str:
        """Canonical signed summary; binds packet metadata and every evidence body hash."""
        if not isinstance(packet, MGXAnalysisPacket):
            raise TypeError("packet must be an MGXAnalysisPacket")
        body = {
            "asset_class": packet.asset_class,
            "evidence": [
                {
                    "content_sha256": hashlib.sha256(item.content.encode("utf-8")).hexdigest(),
                    "evidence_id": item.evidence_id,
                    "label": item.label.value if isinstance(item.label, EvidenceLabel) else str(item.label),
                    "observed_at": item.observed_at,
                    "source": item.source,
                }
                for item in packet.evidence
            ],
            "observed_at": packet.observed_at,
            "packet_id": packet.packet_id,
            "source": packet.source,
            "summary": packet.summary,
            "symbol": packet.symbol,
            "uncertainty": packet.uncertainty,
            "disposition": packet.disposition,
            "version": 1,
        }
        return json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":"))

    def ingest_signed(
        self,
        packet: MGXAnalysisPacket,
        envelope: Ed25519ProposalEnvelope,
        *,
        authenticator: Ed25519ProposalAuthenticator,
    ) -> MGXAdapterResult:
        """Accept only a packet whose complete canonical manifest is signed by MGX."""
        denied = lambda reason: MGXAdapterResult(
            False, reason, self.SPECIALIST, "", execution_authorized=False,
        )
        if not isinstance(packet, MGXAnalysisPacket):
            return denied("INVALID_PACKET_TYPE")
        if not isinstance(envelope, Ed25519ProposalEnvelope):
            return denied("INVALID_SIGNATURE_ENVELOPE")
        try:
            manifest = self.signing_manifest(packet)
        except (AttributeError, TypeError, ValueError):
            return denied("INVALID_PACKET_MANIFEST")
        evidence_ids = tuple(item.evidence_id for item in packet.evidence
                             if isinstance(item, MGXEvidence))
        if (envelope.specialist_id != self.SPECIALIST
                or envelope.proposal_id != packet.packet_id
                or envelope.summary != manifest
                or envelope.evidence_ids != evidence_ids
                or envelope.issued_at != packet.observed_at):
            return denied("SIGNED_PACKET_BINDING_MISMATCH")
        if not isinstance(authenticator, Ed25519ProposalAuthenticator):
            return denied("TRUSTED_MGX_AUTHENTICATOR_REQUIRED")
        verified = authenticator.verify(envelope)
        if not verified.accepted:
            return denied("SIGNATURE_" + verified.reason)
        return self.ingest(packet)

    def ingest(self, packet: MGXAnalysisPacket) -> MGXAdapterResult:
        denied = lambda reason, scope="": MGXAdapterResult(
            False, reason, self.SPECIALIST, scope, execution_authorized=False,
        )
        if not isinstance(packet, MGXAnalysisPacket):
            return denied("INVALID_PACKET_TYPE")
        if (not isinstance(packet.packet_id, str) or not packet.packet_id.strip()
                or len(packet.packet_id) > 128):
            return denied("INVALID_PACKET_ID")
        with self._seen_lock:
            if packet.packet_id in self._seen_packet_ids:
                return denied("DUPLICATE_PACKET_ID")
        if not isinstance(packet.asset_class, str) or packet.asset_class not in _ASSET_CLASSES:
            return denied("UNSUPPORTED_ASSET_CLASS")
        if not isinstance(packet.symbol, str) or not _SYMBOL.fullmatch(packet.symbol):
            return denied("INVALID_SYMBOL")
        scope = f"market:{packet.asset_class.lower()}:{packet.symbol}"
        if not isinstance(packet.source, str) or not packet.source.strip() or len(packet.source) > 256:
            return denied("MISSING_OR_INVALID_PACKET_SOURCE", scope)
        if not isinstance(packet.summary, str) or not packet.summary.strip():
            return denied("EMPTY_SUMMARY", scope)
        if len(packet.summary) > self._max_summary_chars:
            return denied("SUMMARY_TOO_LARGE", scope)
        if not isinstance(packet.uncertainty, str) or len(packet.uncertainty) > 128:
            return denied("INVALID_UNCERTAINTY", scope)
        if not isinstance(packet.disposition, str) or not packet.disposition.strip() or len(packet.disposition) > 128:
            return denied("INVALID_DISPOSITION", scope)
        if not isinstance(packet.evidence, tuple):
            return denied("EVIDENCE_MUST_BE_IMMUTABLE", scope)
        if not packet.evidence or len(packet.evidence) > self._max_evidence_count:
            return denied("INVALID_EVIDENCE_COUNT", scope)
        try:
            parsed = datetime.fromisoformat(packet.observed_at.replace("Z", "+00:00"))
            now = self._clock()
            if parsed.tzinfo is None or parsed.utcoffset() is None:
                return denied("PACKET_TIMESTAMP_REQUIRES_TIMEZONE", scope)
            if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
                return denied("TRUSTED_CLOCK_INVALID", scope)
            age = (now.astimezone(timezone.utc) - parsed.astimezone(timezone.utc)).total_seconds()
            if age > self._max_age_seconds:
                return denied("STALE_PACKET", scope)
            if age < -self._max_future_skew_seconds:
                return denied("FUTURE_DATED_PACKET", scope)
        except (AttributeError, TypeError, ValueError, OverflowError):
            return denied("INVALID_PACKET_TIMESTAMP", scope)

        records = []
        for item in packet.evidence:
            if not isinstance(item, MGXEvidence):
                return denied("INVALID_EVIDENCE_TYPE", scope)
            if not isinstance(item.content, str) or not item.content.strip():
                return denied("EMPTY_EVIDENCE_CONTENT", scope)
            if len(item.content) > self._max_evidence_chars:
                return denied("EVIDENCE_CONTENT_TOO_LARGE", scope)
            try:
                record = item.to_record()
                observed = datetime.fromisoformat(record.observed_at.replace("Z", "+00:00"))
                if observed.tzinfo is None or observed.utcoffset() is None:
                    return denied("EVIDENCE_TIMESTAMP_REQUIRES_TIMEZONE", scope)
                evidence_age = (now.astimezone(timezone.utc) - observed.astimezone(timezone.utc)).total_seconds()
                if evidence_age > self._max_age_seconds:
                    return denied("STALE_EVIDENCE", scope)
                if evidence_age < -self._max_future_skew_seconds:
                    return denied("FUTURE_DATED_EVIDENCE", scope)
                records.append(record)
            except (TypeError, ValueError, AttributeError, OverflowError):
                return denied("INVALID_EVIDENCE_RECORD", scope)
        evidence_ids = tuple(record.evidence_id for record in records)
        if len(set(evidence_ids)) != len(evidence_ids):
            return denied("DUPLICATE_EVIDENCE_ID", scope)

        proposal = SpecialistProposal(
            self.SPECIALIST, packet.summary, evidence_ids,
            packet.uncertainty, packet.disposition,
        )
        access = self._boundary.authorize(SpecialistRequest(
            self.SPECIALIST, SpecialistOperation.SUBMIT_PROPOSAL, scope, evidence_ids,
        ))
        if not access.allowed:
            return denied(access.reason, scope)
        validation = self._boundary.validate_proposal(self.SPECIALIST, proposal)
        if not validation.allowed:
            return denied(validation.reason, scope)
        if self._nonce_store is not None:
            try:
                reserved = self._nonce_store.reserve(
                    self.SPECIALIST, "mgx-packet-v1", packet.packet_id,
                )
            except Exception:
                return denied("DURABLE_REPLAY_STORE_UNAVAILABLE", scope)
            if reserved is not True:
                if reserved is False:
                    return denied("DUPLICATE_PACKET_ID", scope)
                return denied("DURABLE_REPLAY_STORE_UNAVAILABLE", scope)
        with self._seen_lock:
            if packet.packet_id in self._seen_packet_ids:
                return denied("DUPLICATE_PACKET_ID", scope)
            self._seen_packet_ids.add(packet.packet_id)
        return MGXAdapterResult(
            True, "READ_ONLY_PACKET_ACCEPTED", self.SPECIALIST, scope,
            proposal, tuple(records), False, packet.packet_id,
        )
