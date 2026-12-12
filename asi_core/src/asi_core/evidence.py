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
        for name in ("evidence_id", "source", "observed_at", "content"):
            value = getattr(self, name)
            if not isinstance(value, str):
                raise TypeError(f"{name} must be text")
        if not self.evidence_id.strip() or not self.source.strip():
            raise ValueError("evidence_id and source are required")
        if (len(self.evidence_id) > 256 or len(self.source) > 256
                or len(self.observed_at) > 64 or len(self.content) > 100000):
            raise ValueError("evidence record exceeds configured field bounds")
        if not isinstance(self.label, EvidenceLabel):
            raise ValueError("label must be an EvidenceLabel")
        try:
            parsed = datetime.fromisoformat(self.observed_at.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError("observed_at must be a valid ISO-8601 timestamp") from exc
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError("observed_at must include a timezone")

    def freshness(self, *, as_of: datetime, max_age_seconds: int) -> str:
        if not isinstance(as_of, datetime) or as_of.tzinfo is None or as_of.utcoffset() is None:
            raise ValueError("as_of must be a timezone-aware datetime")
        if (not isinstance(max_age_seconds, int) or isinstance(max_age_seconds, bool)
                or max_age_seconds < 0):
            raise ValueError("max_age_seconds must be a non-negative integer")
        observed = datetime.fromisoformat(self.observed_at.replace("Z", "+00:00"))
        age = (as_of.astimezone(timezone.utc) - observed.astimezone(timezone.utc)).total_seconds()
        if age < 0:
            return "UNKNOWN"
        return "STALE" if age > max_age_seconds else "FRESH"
