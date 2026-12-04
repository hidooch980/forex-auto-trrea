"""Tamper-evident, append-by-API research event ledger for MGX.

The hash chain detects accidental or malicious edits when its trusted head is
anchored independently. A local JSONL file is NOT immutable storage.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from typing import Any


GENESIS_HASH = "0" * 64
ALLOWED_EVENT_TYPES = {"forecast", "forecast_correction", "outcome", "review", "decision"}


def _utc(value: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("timestamp must be a non-empty UTC string")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("timestamp must be ISO-8601 UTC") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise ValueError("timestamp must include UTC timezone")
    return parsed.astimezone(timezone.utc)


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode("utf-8")


def _digest(payload: dict[str, Any]) -> str:
    return hashlib.sha256(_canonical(payload)).hexdigest()


@dataclass(frozen=True)
class LedgerEvent:
    sequence: int
    event_id: str
    event_type: str
    subject_id: str
    recorded_at_utc: str
    payload: dict[str, Any]
    previous_hash: str
    event_hash: str

    def unsigned_dict(self) -> dict[str, Any]:
        return {
            "sequence": self.sequence,
            "event_id": self.event_id,
            "event_type": self.event_type,
            "subject_id": self.subject_id,
            "recorded_at_utc": self.recorded_at_utc,
            "payload": self.payload,
            "previous_hash": self.previous_hash,
        }

    def to_dict(self) -> dict[str, Any]:
        result = self.unsigned_dict()
        result["event_hash"] = self.event_hash
        return result


class LedgerValidationError(ValueError):
    """Raised when an event violates the ledger contract."""


class IntelligenceLedger:
    """Append-only-by-interface ledger. Corrections are new linked events."""

    def __init__(self, events: list[LedgerEvent] | None = None):
        self._events: list[LedgerEvent] = []
        self._ids: set[str] = set()
        for event in events or []:
            self._accept_loaded(event)

    @property
    def events(self) -> tuple[LedgerEvent, ...]:
        return tuple(self._events)

    @property
    def head_hash(self) -> str:
        return self._events[-1].event_hash if self._events else GENESIS_HASH

    def append(self, *, event_id: str, event_type: str, subject_id: str,
               recorded_at_utc: str, payload: dict[str, Any]) -> LedgerEvent:
        if not isinstance(event_id, str) or not event_id.strip():
            raise LedgerValidationError("event_id is required")
        if event_id in self._ids:
            raise LedgerValidationError("event_id already exists; events cannot be overwritten")
        if event_type not in ALLOWED_EVENT_TYPES:
            raise LedgerValidationError("unsupported event_type")
        if not isinstance(subject_id, str) or not subject_id.strip():
            raise LedgerValidationError("subject_id is required")
        try:
            _utc(recorded_at_utc)
        except ValueError as exc:
            raise LedgerValidationError(str(exc)) from exc
        if not isinstance(payload, dict):
            raise LedgerValidationError("payload must be an object")
        try:
            # Ensure payload is JSON-safe and finite before it enters the chain.
            normalized_payload = json.loads(_canonical(payload).decode("utf-8"))
        except (TypeError, ValueError) as exc:
            raise LedgerValidationError("payload must be finite JSON data") from exc
        if event_type == "forecast_correction":
            target = normalized_payload.get("supersedes_event_id")
            if not isinstance(target, str) or target not in self._ids:
                raise LedgerValidationError("correction must reference an existing event")
            prior = next(e for e in self._events if e.event_id == target)
            if prior.event_type not in {"forecast", "forecast_correction"}:
                raise LedgerValidationError("correction target must be a forecast event")
            if prior.subject_id != subject_id:
                raise LedgerValidationError("correction subject must match original forecast")
        unsigned = {
            "sequence": len(self._events) + 1,
            "event_id": event_id,
            "event_type": event_type,
            "subject_id": subject_id,
            "recorded_at_utc": recorded_at_utc,
            "payload": normalized_payload,
            "previous_hash": self.head_hash,
        }
        event = LedgerEvent(**unsigned, event_hash=_digest(unsigned))
        self._events.append(event)
        self._ids.add(event_id)
        return event

    def verify(self) -> bool:
        previous = GENESIS_HASH
        seen: set[str] = set()
        for index, event in enumerate(self._events, start=1):
            if event.sequence != index or event.event_id in seen:
                return False
            if event.previous_hash != previous:
                return False
            unsigned = event.unsigned_dict()
            if event.event_hash != _digest(unsigned):
                return False
            try:
                _utc(event.recorded_at_utc)
                _canonical(event.payload)
            except (ValueError, TypeError):
                return False
            previous = event.event_hash
            seen.add(event.event_id)
        return True

    def save_jsonl(self, path: str | Path) -> None:
        """Write a snapshot. Use a protected, versioned store for production."""
        if not self.verify():
            raise LedgerValidationError("refusing to export an invalid ledger")
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        data = "".join(json.dumps(e.to_dict(), sort_keys=True, ensure_ascii=False) + "\n"
                       for e in self._events)
        target.write_text(data, encoding="utf-8")

    @classmethod
    def load_jsonl(cls, path: str | Path) -> "IntelligenceLedger":
        events: list[LedgerEvent] = []
        for line_number, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
            try:
                raw = json.loads(line)
                event = LedgerEvent(**raw)
            except (json.JSONDecodeError, TypeError) as exc:
                raise LedgerValidationError(f"invalid ledger row {line_number}") from exc
            events.append(event)
        ledger = cls(events)
        if not ledger.verify():
            raise LedgerValidationError("ledger hash-chain verification failed")
        return ledger

    def _accept_loaded(self, event: LedgerEvent) -> None:
        if not isinstance(event, LedgerEvent):
            raise LedgerValidationError("loaded item is not a LedgerEvent")
        if event.event_id in self._ids:
            raise LedgerValidationError("duplicate event_id in imported ledger")
        self._events.append(event)
        self._ids.add(event.event_id)
