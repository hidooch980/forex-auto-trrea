"""Offline reference model for MGX's MT5 order-lifecycle contract.

This module is a local, append-only evidence journal. It does not connect to MT5,
submit broker requests, or authorize execution. The MQL5 EA must independently
implement and pass the same contract before this model can be treated as integrated.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import hashlib
import json
import math
import os
from pathlib import Path
import threading
import uuid
from typing import Any


SCHEMA_VERSION = 1


class LifecycleError(RuntimeError):
    """Raised when an intent or journal operation is unsafe."""


class State(str, Enum):
    INTENT_RECORDED = "INTENT_RECORDED"
    SUBMISSION_UNKNOWN = "SUBMISSION_UNKNOWN"
    ACCEPTED_WORKING = "ACCEPTED_WORKING"
    PARTIALLY_FILLED = "PARTIALLY_FILLED"
    FILLED = "FILLED"
    REJECTED_FINAL = "REJECTED_FINAL"
    CANCEL_PENDING = "CANCEL_PENDING"
    CANCELLED_PARTIAL = "CANCELLED_PARTIAL"
    CANCELLED_ZERO = "CANCELLED_ZERO"
    RECONCILIATION_MATCHED = "RECONCILIATION_MATCHED"
    CLOSED = "CLOSED"
    CONFLICT = "CONFLICT"
    LOCKED_CORRUPT = "LOCKED_CORRUPT"


TERMINAL = {State.REJECTED_FINAL, State.CANCELLED_ZERO, State.CLOSED}
TRANSITIONS: dict[State, set[State]] = {
    State.INTENT_RECORDED: {State.ACCEPTED_WORKING, State.PARTIALLY_FILLED,
        State.FILLED, State.REJECTED_FINAL, State.SUBMISSION_UNKNOWN,
        State.RECONCILIATION_MATCHED, State.CONFLICT, State.LOCKED_CORRUPT},
    State.ACCEPTED_WORKING: {State.PARTIALLY_FILLED, State.FILLED,
        State.CANCEL_PENDING, State.SUBMISSION_UNKNOWN, State.CONFLICT,
        State.RECONCILIATION_MATCHED, State.LOCKED_CORRUPT},
    State.PARTIALLY_FILLED: {State.PARTIALLY_FILLED, State.FILLED, State.CANCEL_PENDING,
        State.CANCELLED_PARTIAL, State.SUBMISSION_UNKNOWN, State.CONFLICT,
        State.RECONCILIATION_MATCHED, State.LOCKED_CORRUPT},
    State.CANCEL_PENDING: {State.CANCELLED_ZERO, State.CANCELLED_PARTIAL,
        State.PARTIALLY_FILLED, State.FILLED, State.SUBMISSION_UNKNOWN,
        State.CONFLICT, State.RECONCILIATION_MATCHED, State.LOCKED_CORRUPT},
    State.SUBMISSION_UNKNOWN: {State.RECONCILIATION_MATCHED,
        State.REJECTED_FINAL, State.CONFLICT, State.LOCKED_CORRUPT},
    State.RECONCILIATION_MATCHED: {State.CLOSED, State.CONFLICT,
        State.LOCKED_CORRUPT},
    State.FILLED: {State.CLOSED, State.CONFLICT, State.LOCKED_CORRUPT},
    State.CANCELLED_PARTIAL: {State.CANCELLED_PARTIAL, State.FILLED,
        State.CLOSED, State.CONFLICT, State.LOCKED_CORRUPT},
    State.CONFLICT: {State.LOCKED_CORRUPT},
    State.LOCKED_CORRUPT: set(),
    State.REJECTED_FINAL: set(),
    State.CANCELLED_ZERO: set(),
    State.CLOSED: set(),
}


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


@dataclass(frozen=True)
class Intent:
    intent_id: str
    account: str
    server: str
    symbol: str
    timeframe: str
    signal_bar: int
    direction: str
    magic: int
    requested_volume: float
    stop_loss: float
    take_profit: float

    @classmethod
    def create(cls, *, account: str, server: str, symbol: str,
               timeframe: str, signal_bar: int, direction: str, magic: int,
               requested_volume: float, stop_loss: float,
               take_profit: float) -> "Intent":
        if not all((account, server, symbol, timeframe)):
            raise ValueError("account, server, symbol and timeframe are required")
        if direction not in {"BUY", "SELL"}:
            raise ValueError("direction must be BUY or SELL")
        numbers = (requested_volume, stop_loss, take_profit)
        if any(not isinstance(x, (int, float)) or not 0 < float(x) < float("inf")
               for x in numbers):
            raise ValueError("volume and prices must be finite and positive")
        if magic <= 0 or signal_bar <= 0:
            raise ValueError("magic and signal_bar must be positive")
        return cls(uuid.uuid4().hex, account, server, symbol, timeframe,
                   signal_bar, direction, magic, float(requested_volume),
                   float(stop_loss), float(take_profit))


class OrderJournal:
    """Hash-chained JSONL journal; corruption or identity mismatch fails closed."""

    def __init__(self, path: str | Path, *, account: str, server: str):
        if not account or not server:
            raise ValueError("account and server identity are mandatory")
        self.path = Path(path)
        self.account = account
        self.server = server
        self._lock = threading.RLock()
        self._events: list[dict[str, Any]] = []
        self._states: dict[str, State] = {}
        self._intents: dict[str, dict[str, Any]] = {}
        self._head = "0" * 64
        self._sequence = 0
        self._healthy = True
        self._load()

    @property
    def healthy(self) -> bool:
        return self._healthy

    @property
    def head_hash(self) -> str:
        return self._head

    def _fail(self, message: str) -> None:
        self._healthy = False
        raise LifecycleError(message)

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            raw_lines = self.path.read_text(encoding="utf-8").splitlines()
            if not raw_lines:
                self._fail("empty journal is ambiguous")
            previous = "0" * 64
            for line_number, line in enumerate(raw_lines, 1):
                record = json.loads(line)
                digest = record.pop("hash")
                if record.get("schema") != SCHEMA_VERSION:
                    self._fail(f"unsupported schema at line {line_number}")
                if record.get("account") != self.account or record.get("server") != self.server:
                    self._fail(f"account/server mismatch at line {line_number}")
                if record.get("seq") != line_number or record.get("previous_hash") != previous:
                    self._fail(f"sequence or hash-chain gap at line {line_number}")
                expected = hashlib.sha256(_canonical(record).encode("utf-8")).hexdigest()
                if not isinstance(digest, str) or digest != expected:
                    self._fail(f"record checksum mismatch at line {line_number}")
                self._apply_loaded(record)
                previous = digest
                self._sequence = line_number
                self._head = digest
                self._events.append({**record, "hash": digest})
        except LifecycleError:
            raise
        except Exception as exc:
            self._healthy = False
            raise LifecycleError("journal cannot be read; execution must remain locked") from exc

    def _apply_loaded(self, record: dict[str, Any]) -> None:
        intent_id = record.get("intent_id")
        if not isinstance(intent_id, str) or not intent_id:
            self._fail("missing intent identity")
        event = record.get("event")
        if event in {"RECONCILIATION_NO_MATCH", "RECONCILIATION_HISTORY_UNAVAILABLE"}:
            if intent_id not in self._states:
                self._fail("evidence references unknown intent")
            return  # Read-only evidence never changes state or unlocks an intent.
        if event == "INTENT_RECORDED":
            if intent_id in self._states:
                self._fail("duplicate intent ID")
            intent = record.get("intent")
            if not isinstance(intent, dict):
                self._fail("missing immutable intent payload")
            self._intents[intent_id] = intent
            self._states[intent_id] = State.INTENT_RECORDED
            return
        if intent_id not in self._states:
            self._fail("event references unknown intent")
        try:
            target = State(event)
        except ValueError:
            self._fail("unknown lifecycle event")
        current = self._states[intent_id]
        if target not in TRANSITIONS[current]:
            self._fail(f"illegal transition {current.value} -> {target.value}")
        self._states[intent_id] = target

    def _append(self, intent_id: str, event: str,
                details: dict[str, Any] | None = None,
                intent: dict[str, Any] | None = None) -> None:
        if not self._healthy:
            raise LifecycleError("journal unhealthy; operation refused")
        record = {
            "schema": SCHEMA_VERSION,
            "seq": self._sequence + 1,
            "account": self.account,
            "server": self.server,
            "intent_id": intent_id,
            "event": event,
            "details": details or {},
            "previous_hash": self._head,
        }
        if intent is not None:
            record["intent"] = intent
        digest = hashlib.sha256(_canonical(record).encode("utf-8")).hexdigest()
        encoded = _canonical({**record, "hash": digest}) + "\n"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with self.path.open("a", encoding="utf-8", newline="") as stream:
                stream.write(encoded)
                stream.flush()
                os.fsync(stream.fileno())
        except OSError as exc:
            self._healthy = False
            raise LifecycleError("journal append/flush failed; fail closed") from exc
        self._apply_loaded(record)
        self._sequence += 1
        self._head = digest
        self._events.append({**record, "hash": digest})

    def record_intent(self, intent: Intent) -> str:
        with self._lock:
            if intent.account != self.account or intent.server != self.server:
                self._fail("intent account/server does not match journal identity")
            if intent.intent_id in self._states:
                self._fail("duplicate intent ID")
            self._append(intent.intent_id, State.INTENT_RECORDED.value,
                         intent={k: getattr(intent, k) for k in intent.__dataclass_fields__})
            return intent.intent_id

    def transition(self, intent_id: str, target: State,
                   *, details: dict[str, Any] | None = None) -> None:
        with self._lock:
            if intent_id not in self._states:
                self._fail("unknown intent")
            current = self._states[intent_id]
            if target not in TRANSITIONS[current]:
                self._fail(f"illegal transition {current.value} -> {target.value}")
            self._append(intent_id, target.value, details)

    def record_evidence(self, intent_id: str, event: str,
                        *, details: dict[str, Any] | None = None) -> None:
        """Append read-only reconciliation evidence without changing lifecycle state."""
        if event not in {"RECONCILIATION_NO_MATCH", "RECONCILIATION_HISTORY_UNAVAILABLE"}:
            raise ValueError("unsupported read-only evidence event")
        with self._lock:
            if intent_id not in self._states:
                self._fail("unknown intent")
            self._append(intent_id, event, details)

    def state(self, intent_id: str) -> State:
        if not self._healthy:
            raise LifecycleError("journal unhealthy")
        return self._states[intent_id]

    def unresolved_intents(self) -> tuple[str, ...]:
        if not self._healthy:
            raise LifecycleError("journal unhealthy")
        return tuple(sorted(k for k, v in self._states.items() if v not in TERMINAL))

    def may_submit_new_intent(self) -> bool:
        """Conservative account-scope gate; any nonterminal intent blocks."""
        return self._healthy and not self.unresolved_intents()

    def events(self) -> tuple[dict[str, Any], ...]:
        return tuple(dict(item) for item in self._events)


@dataclass(frozen=True)
class PositionDealEvidence:
    """Broker-history deal row used by the Hedging close-proof reference model."""
    position_identifier: int
    symbol: str
    magic: int
    entry: str
    volume: float
    intent_id: str = ""


def prove_hedging_intent_closed(
    intent_id: str,
    deal_ledger: list[PositionDealEvidence],
    broker_history: list[PositionDealEvidence],
    *,
    live_position_ids: set[int],
    active_orders: list[tuple[str, int]],
    history_available: bool,
    ledger_valid: bool,
    tolerance: float = 1e-8,
) -> bool:
    """Mirror the EA's conservative Hedging-only close proof.

    OUT_BY contributes to closed volume (close-by). INOUT is rejected.
    Every position identifier linked to the intent must reconcile completely,
    have no live exposure, and have no active order for the same symbol/Magic.
    """
    if not intent_id or not history_available or not ledger_valid:
        return False
    linked = [row for row in deal_ledger if row.intent_id == intent_id]
    position_ids = {row.position_identifier for row in linked}
    if not position_ids or any(value <= 0 for value in position_ids):
        return False
    scopes = {(row.symbol, row.magic) for row in linked}
    if len(scopes) != 1:
        return False
    symbol, magic = next(iter(scopes))
    if (symbol, magic) in active_orders:
        return False
    for position_id in position_ids:
        if position_id in live_position_ids:
            return False
        rows = [row for row in broker_history
                if row.position_identifier == position_id]
        if not rows:
            return False
        opened = 0.0
        closed = 0.0
        for row in rows:
            # Exit Deals may be manual/external (Magic=0); position identity
            # and broker history are authoritative for this close reconciliation.
            if row.symbol != symbol:
                return False
            if (not isinstance(row.volume, (int, float)) or
                    not math.isfinite(row.volume) or row.volume <= 0):
                return False
            if row.entry == "IN":
                opened += row.volume
            elif row.entry in {"OUT", "OUT_BY"}:
                closed += row.volume
            elif row.entry == "INOUT":
                return False
        if opened <= 0 or closed <= 0 or abs(opened - closed) > tolerance:
            return False
    return True
