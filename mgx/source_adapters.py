"""Typed, fail-closed contract for externally sourced MGX observations.

No network clients live here. Provider-specific adapters must normalize a
payload into ProviderRecord and pass it through validate_provider_record
before it can be handed to the existing research/provenance pipeline.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import json
from typing import Any, Mapping

from mgx.source_registry import SourceDefinition


class ProviderRecordError(ValueError):
    """External provider record failed provenance or integrity validation."""


@dataclass(frozen=True)
class ProviderRecord:
    source_id: str
    record_id: str
    category: str
    instrument_id: str | None
    observed_at_utc: str
    received_at_utc: str
    payload: Mapping[str, Any]
    payload_sha256: str
    evidence_ref: str
    published_at_utc: str | None = None


def _parse_utc(value: str, field: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ProviderRecordError(f"{field} is required")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ProviderRecordError(f"{field} is not valid ISO-8601") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise ProviderRecordError(f"{field} must be UTC")
    return parsed.astimezone(timezone.utc)


def canonical_payload_sha256(payload: Mapping[str, Any]) -> str:
    if not isinstance(payload, Mapping) or not payload:
        raise ProviderRecordError("payload must be a non-empty mapping")
    try:
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"),
                             ensure_ascii=True, allow_nan=False).encode("ascii")
    except (TypeError, ValueError) as exc:
        raise ProviderRecordError("payload must be finite JSON-compatible data") from exc
    return hashlib.sha256(encoded).hexdigest()


def validate_provider_record(
    record: ProviderRecord,
    source: SourceDefinition,
    *,
    now_utc: str,
    max_age_seconds: int,
    future_tolerance_seconds: int = 30,
) -> ProviderRecord:
    """Validate a normalized observation against a reviewed source and time window."""
    if not isinstance(record, ProviderRecord) or not isinstance(source, SourceDefinition):
        raise ProviderRecordError("record and source types are invalid")
    if record.source_id != source.source_id:
        raise ProviderRecordError("record source_id does not match registered source")
    if record.category not in source.categories:
        raise ProviderRecordError("record category is not allowed for this source")
    if source.status not in {"CONNECTED", "TESTED"}:
        raise ProviderRecordError("source is not verified for ingestion")
    if (not source.terms_reviewed or not source.connectivity_verified
            or not source.verification_evidence_id or not source.last_verified_at_utc):
        raise ProviderRecordError("source review and verification evidence are required")
    if (not isinstance(record.record_id, str) or not record.record_id.strip()\n            or not isinstance(record.evidence_ref, str) or not record.evidence_ref.strip()):
        raise ProviderRecordError("record_id and evidence_ref are required")
    if max_age_seconds <= 0 or future_tolerance_seconds < 0:
        raise ProviderRecordError("time-window configuration is invalid")

    now = _parse_utc(now_utc, "now_utc")
    observed = _parse_utc(record.observed_at_utc, "observed_at_utc")
    received = _parse_utc(record.received_at_utc, "received_at_utc")
    if record.published_at_utc is not None:
        _parse_utc(record.published_at_utc, "published_at_utc")
    if received > now + timedelta(seconds=future_tolerance_seconds):
        raise ProviderRecordError("received_at_utc is in the future")
    if observed > received + __import__("datetime").timedelta(seconds=future_tolerance_seconds):
        raise ProviderRecordError("observed_at_utc is after receipt time")
    age = (now - observed).total_seconds()
    if age < -future_tolerance_seconds:
        raise ProviderRecordError("observed_at_utc is in the future")
    if age > max_age_seconds:
        raise ProviderRecordError("provider record is stale")
    actual_digest = canonical_payload_sha256(record.payload)
    if record.payload_sha256 != actual_digest:
        raise ProviderRecordError("payload SHA-256 does not match canonical payload")
    return record
