"""In-memory hash-linked evidence ledger; persistence/anchoring are not implemented."""
from dataclasses import dataclass
from hashlib import sha256
import json


@dataclass(frozen=True)
class LedgerEvent:
    sequence: int
    event_type: str
    payload: dict
    previous_hash: str
    event_hash: str


class EvidenceLedger:
    def __init__(self) -> None:
        self._events: list[LedgerEvent] = []

    @staticmethod
    def _canonical(value: dict) -> bytes:
        return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")

    def append(self, event_type: str, payload: dict) -> LedgerEvent:
        if not isinstance(event_type, str) or not event_type.strip():
            raise ValueError("event_type must be a non-empty string")
        if not isinstance(payload, dict):
            raise TypeError("payload must be a dictionary")
        previous = self._events[-1].event_hash if self._events else "0" * 64
        body = {
            "sequence": len(self._events) + 1,
            "event_type": event_type,
            "payload": payload,
            "previous_hash": previous,
        }
        digest = sha256(self._canonical(body)).hexdigest()
        event = LedgerEvent(
            sequence=body["sequence"],
            event_type=event_type,
            payload=dict(payload),
            previous_hash=previous,
            event_hash=digest,
        )
        self._events.append(event)
        return event

    def verify(self) -> bool:
        previous = "0" * 64
        for expected_sequence, event in enumerate(self._events, start=1):
            body = {
                "sequence": expected_sequence,
                "event_type": event.event_type,
                "payload": event.payload,
                "previous_hash": previous,
            }
            if event.sequence != expected_sequence or event.previous_hash != previous:
                return False
            if sha256(self._canonical(body)).hexdigest() != event.event_hash:
                return False
            previous = event.event_hash
        return True

    @property
    def events(self) -> tuple[LedgerEvent, ...]:
        return tuple(self._events)
