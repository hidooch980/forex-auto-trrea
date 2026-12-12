"""In-memory hash-linked ledger with defensive copies; no durable storage."""
from copy import deepcopy
from dataclasses import dataclass
from hashlib import sha256
import json
from threading import RLock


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
        self._lock = RLock()

    @staticmethod
    def _canonical(value: dict) -> bytes:
        return json.dumps(
            value, sort_keys=True, separators=(",", ":"),
            ensure_ascii=False, allow_nan=False,
        ).encode("utf-8")

    def append(self, event_type: str, payload: dict) -> LedgerEvent:
        if not isinstance(event_type, str) or not event_type.strip():
            raise ValueError("event_type must be a non-empty string")
        if not isinstance(payload, dict):
            raise TypeError("payload must be a dictionary")
        safe_payload = deepcopy(payload)
        with self._lock:
            previous = self._events[-1].event_hash if self._events else "0" * 64
            body = {
                "sequence": len(self._events) + 1,
                "event_type": event_type,
                "payload": safe_payload,
                "previous_hash": previous,
            }
            digest = sha256(self._canonical(body)).hexdigest()
            stored = LedgerEvent(body["sequence"], event_type, safe_payload, previous, digest)
            self._events.append(stored)
            return deepcopy(stored)

    def verify(self) -> bool:
        with self._lock:
            previous = "0" * 64
            try:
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
            except (TypeError, ValueError, AttributeError):
                return False
            return True

    @property
    def events(self) -> tuple[LedgerEvent, ...]:
        with self._lock:
            return tuple(deepcopy(self._events))
