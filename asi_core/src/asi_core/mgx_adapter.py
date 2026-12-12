"""Read-only MGX packet adapter. No network, broker, filesystem, or execution access."""
from dataclasses import dataclass
from datetime import datetime
from threading import Lock
import re

from .evidence import EvidenceRecord, EvidenceLabel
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
        self._boundary = boundary
        self._seen_packet_ids: set[str] = set()
        self._seen_lock = Lock()
        self._max_summary_chars = max_summary_chars
        self._max_evidence_count = max_evidence_count
        self._max_evidence_chars = max_evidence_chars

    def ingest(self, packet: MGXAnalysisPacket) -> MGXAdapterResult:
        denied = lambda reason, scope="": MGXAdapterResult(
            False, reason, self.SPECIALIST, scope, execution_authorized=False,
        )
        if not isinstance(packet, MGXAnalysisPacket):
            return denied("INVALID_PACKET_TYPE")
        if not isinstance(packet.packet_id, str) or not packet.packet_id.strip():
            return denied("INVALID_PACKET_ID")
        with self._seen_lock:
            if packet.packet_id in self._seen_packet_ids:
                return denied("DUPLICATE_PACKET_ID")
        if not isinstance(packet.asset_class, str) or packet.asset_class not in _ASSET_CLASSES:
            return denied("UNSUPPORTED_ASSET_CLASS")
        if not isinstance(packet.symbol, str) or not _SYMBOL.fullmatch(packet.symbol):
            return denied("INVALID_SYMBOL")
        scope = f"market:{packet.asset_class.lower()}:{packet.symbol}"
        if not isinstance(packet.source, str) or not packet.source.strip():
            return denied("MISSING_PACKET_SOURCE", scope)
        if not isinstance(packet.summary, str) or not packet.summary.strip():
            return denied("EMPTY_SUMMARY", scope)
        if len(packet.summary) > self._max_summary_chars:
            return denied("SUMMARY_TOO_LARGE", scope)
        if not isinstance(packet.uncertainty, str) or len(packet.uncertainty) > 128:
            return denied("INVALID_UNCERTAINTY", scope)
        if not isinstance(packet.disposition, str) or len(packet.disposition) > 128:
            return denied("INVALID_DISPOSITION", scope)
        if not isinstance(packet.evidence, tuple):
            return denied("EVIDENCE_MUST_BE_IMMUTABLE", scope)
        if not packet.evidence or len(packet.evidence) > self._max_evidence_count:
            return denied("INVALID_EVIDENCE_COUNT", scope)
        try:
            parsed = datetime.fromisoformat(packet.observed_at.replace("Z", "+00:00"))
            if parsed.tzinfo is None or parsed.utcoffset() is None:
                return denied("PACKET_TIMESTAMP_REQUIRES_TIMEZONE", scope)
        except (AttributeError, TypeError, ValueError):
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
                records.append(item.to_record())
            except (TypeError, ValueError, AttributeError):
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
        with self._seen_lock:
            if packet.packet_id in self._seen_packet_ids:
                return denied("DUPLICATE_PACKET_ID", scope)
            self._seen_packet_ids.add(packet.packet_id)
        return MGXAdapterResult(
            True, "READ_ONLY_PACKET_ACCEPTED", self.SPECIALIST, scope,
            proposal, tuple(records), False, packet.packet_id,
        )
