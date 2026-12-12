"""Provenance-bearing evidence records with explicit freshness assessment."""
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum


class EvidenceLabel(str, Enum):
    OBSERVED = "OBSERVED"
    DERIVED = "DERIVED"
    ASSUMPTION = "ASSUMPTION"
    UNKNOWN = "UNKNOWN"
    CONFLICTED = "CONFLICTED"


@dataclass(frozen=True)
class EvidenceRecord:
    evidence_id: str
    source: str
    label: EvidenceLabel
    observed_at: str
    content: str

    def __post_init__(self) -> None:
        if not self.evidence_id.strip() or not self.source.strip():
            raise ValueError("evidence_id and source are required")
        if not isinstance(self.label, EvidenceLabel):
            raise ValueError("label must be an EvidenceLabel")
        if not isinstance(self.content, str):
            raise TypeError("content must be text")
        parsed = datetime.fromisoformat(self.observed_at.replace("Z", "+00:00"))
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError("observed_at must include a timezone")

    def freshness(self, *, as_of: datetime, max_age_seconds: int) -> str:
        if as_of.tzinfo is None or as_of.utcoffset() is None:
            raise ValueError("as_of must include a timezone")
        if max_age_seconds < 0:
            raise ValueError("max_age_seconds cannot be negative")
        observed = datetime.fromisoformat(self.observed_at.replace("Z", "+00:00"))
        age = (as_of.astimezone(timezone.utc) - observed.astimezone(timezone.utc)).total_seconds()
        if age < 0:
            return "UNKNOWN"
        return "STALE" if age > max_age_seconds else "FRESH"
