"""MGX Phase 3: local durable integration boundary.

This module provides an append-only SQLite journal for offline research outputs.
It is not an authenticated identity provider, remote database, broker adapter,
or order-execution service. actor_ref is attribution supplied by the caller,
not proof of identity or approval.
"""
from __future__ import annotations

from dataclasses import dataclass
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import sqlite3
from typing import Any

GENESIS_HASH = "0" * 64
ALLOWED_EVENT_TYPES = {
    "asset_transition", "portfolio_snapshot", "stress_test",
    "execution_cost_estimate", "model_risk_transition",
    "research_artifact", "analysis_run", "decision_review", "security_event",
    "omnibrain_run", "omnibrain_desk_output",
    "omnibrain_forecast", "omnibrain_forecast_resolution",
    "omnibrain_task_status", "market_data_quote", "market_data_rejected", "market_data_batch",
    "account_twin_snapshot", "account_guard_decision", "account_ruleset_registered",
    "account_emergency_state", "research_gate_decision",
}


class Phase3StoreError(ValueError):
    """Base error for Phase 3 journal validation and persistence."""


class IdempotencyConflict(Phase3StoreError):
    """An idempotency key was reused with a different request."""


class MonotonicSequenceConflict(IdempotencyConflict):
    """A scoped append would move a durable sequence head backwards or repeat it."""


@dataclass(frozen=True)
class StoredEvent:
    sequence: int
    event_id: str
    event_type: str
    subject_id: str
    actor_ref: str
    recorded_at_utc: str
    idempotency_key: str
    request_hash: str
    payload: dict[str, Any]
    previous_hash: str
    event_hash: str


def _canonical(value: Any) -> bytes:
    try:
        return json.dumps(value, sort_keys=True, separators=(",", ":"),
                          ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise Phase3StoreError("payload must contain finite JSON-compatible data") from exc


def _utc(value: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise Phase3StoreError("recorded_at_utc is required")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise Phase3StoreError("recorded_at_utc must be ISO-8601 UTC") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise Phase3StoreError("recorded_at_utc must use UTC")
    return parsed.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _hash(value: dict[str, Any]) -> str:
    return hashlib.sha256(_canonical(value)).hexdigest()


class Phase3Journal:
    """SQLite WAL journal with atomic append, idempotency and tamper evidence.

    SQLite triggers prevent normal UPDATE/DELETE statements. A privileged
    filesystem/database owner can still replace the file; independently
    anchored checkpoints and protected backups are required for production.
    """

    def __init__(self, path: str | Path, *, timeout_seconds: float = 10.0):
        self.path = str(path)
        if self.path == ":memory:":
            raise Phase3StoreError("use a file-backed SQLite journal so connections share durable state")
        self.timeout_seconds = self._validated_timeout(timeout_seconds)
        self._assert_schema()

    @staticmethod
    def _validated_timeout(timeout_seconds: float) -> float:
        if isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, (int, float)):
            raise Phase3StoreError("timeout_seconds_must_be_positive_finite_number")
        try:
            timeout = float(timeout_seconds)
        except (OverflowError, TypeError, ValueError) as exc:
            raise Phase3StoreError("timeout_seconds_must_be_positive_finite_number") from exc
        if not math.isfinite(timeout) or timeout <= 0:
            raise Phase3StoreError("timeout_seconds_must_be_positive_finite_number")
        return timeout

    @classmethod
    def _bootstrap_on_existing_file(cls, path: str | Path, *, timeout_seconds: float = 10.0) -> "Phase3Journal":
        """Internal schema bootstrap used only after an exclusive new-file create."""
        obj = cls.__new__(cls)
        obj.path = str(Path(path).expanduser().resolve())
        obj.timeout_seconds = cls._validated_timeout(timeout_seconds)
        obj._initialize()
        obj._assert_schema()
        return obj

    @classmethod
    def create_new(cls, path: str | Path, *, timeout_seconds: float = 10.0) -> "Phase3Journal":
        """Exclusively create a new journal; existing files are never bootstrapped."""
        timeout = cls._validated_timeout(timeout_seconds)
        target = Path(path).expanduser().resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            fd = os.open(str(target), os.O_CREAT | os.O_EXCL | os.O_RDWR, 0o600)
        except FileExistsError as exc:
            raise Phase3StoreError("journal_already_exists_refusing_reinitialize") from exc
        os.close(fd)
        return cls._bootstrap_on_existing_file(target, timeout_seconds=timeout)

    def _assert_schema(self) -> None:
        try:
            with closing(self._connect()) as conn:
                conn.execute("SELECT sequence,event_hash FROM mgx_events LIMIT 0")
                triggers = {row[0] for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='trigger'"
                ).fetchall()}
                if not {"mgx_events_no_update", "mgx_events_no_delete"}.issubset(triggers):
                    raise Phase3StoreError("journal_schema_or_append_only_triggers_missing")
        except sqlite3.Error as exc:
            raise Phase3StoreError("journal_missing_or_invalid_schema") from exc

    def _connect(self) -> sqlite3.Connection:
        database_uri = f"{Path(self.path).expanduser().resolve().as_uri()}?mode=rw"
        conn = sqlite3.connect(database_uri, uri=True, timeout=self.timeout_seconds,
                               isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute(f"PRAGMA busy_timeout={int(self.timeout_seconds * 1000)}")
        # synchronous is connection-local: set FULL on every connection,
        # not only the one used to initialize the database.
        conn.execute("PRAGMA synchronous=FULL")
        return conn

    def _initialize(self) -> None:
        with closing(self._connect()) as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS mgx_events (
                    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_id TEXT NOT NULL UNIQUE,
                    event_type TEXT NOT NULL,
                    subject_id TEXT NOT NULL,
                    actor_ref TEXT NOT NULL,
                    recorded_at_utc TEXT NOT NULL,
                    idempotency_key TEXT NOT NULL UNIQUE,
                    request_hash TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    previous_hash TEXT NOT NULL,
                    event_hash TEXT NOT NULL UNIQUE
                );
                CREATE TRIGGER IF NOT EXISTS mgx_events_no_update
                BEFORE UPDATE ON mgx_events
                BEGIN SELECT RAISE(ABORT, 'MGX journal is append-only'); END;
                CREATE TRIGGER IF NOT EXISTS mgx_events_no_delete
                BEFORE DELETE ON mgx_events
                BEGIN SELECT RAISE(ABORT, 'MGX journal is append-only'); END;
            """)

    @staticmethod
    def _from_row(row: sqlite3.Row) -> StoredEvent:
        return StoredEvent(
            sequence=row["sequence"], event_id=row["event_id"],
            event_type=row["event_type"], subject_id=row["subject_id"],
            actor_ref=row["actor_ref"], recorded_at_utc=row["recorded_at_utc"],
            idempotency_key=row["idempotency_key"], request_hash=row["request_hash"],
            payload=json.loads(row["payload_json"]),
            previous_hash=row["previous_hash"], event_hash=row["event_hash"],
        )

    def get_event(self, event_id: str) -> StoredEvent | None:
        if not isinstance(event_id, str) or not event_id.strip() or len(event_id) > 200:
            raise Phase3StoreError("event_id must be a non-empty string up to 200 chars")
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT * FROM mgx_events WHERE event_id=?",
                (event_id,),
            ).fetchone()
            return self._from_row(row) if row is not None else None

    @property
    def count(self) -> int:
        with closing(self._connect()) as conn:
            return int(conn.execute("SELECT COUNT(*) FROM mgx_events").fetchone()[0])

    @property
    def head_hash(self) -> str:
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT event_hash FROM mgx_events ORDER BY sequence DESC LIMIT 1"
            ).fetchone()
            return row[0] if row else GENESIS_HASH

    def append(self, *, event_id: str, event_type: str, subject_id: str,
               actor_ref: str, recorded_at_utc: str, idempotency_key: str,
               payload: dict[str, Any], monotonic_scope: str | None = None,
               monotonic_sequence: int | None = None) -> StoredEvent:
        for name, value in (("event_id", event_id), ("subject_id", subject_id),
                            ("actor_ref", actor_ref), ("idempotency_key", idempotency_key)):
            if not isinstance(value, str) or not value.strip() or len(value) > 200:
                raise Phase3StoreError(f"{name} must be a non-empty string up to 200 chars")
        if event_type not in ALLOWED_EVENT_TYPES:
            raise Phase3StoreError("event_type is not allowed in the research journal")
        if not isinstance(payload, dict):
            raise Phase3StoreError("payload must be an object")
        if (monotonic_scope is None) != (monotonic_sequence is None):
            raise Phase3StoreError("monotonic_scope_and_sequence_must_be_provided_together")
        if monotonic_scope is not None:
            if not isinstance(monotonic_scope, str) or not monotonic_scope.strip() or len(monotonic_scope) > 200:
                raise Phase3StoreError("monotonic_scope_invalid")
            if isinstance(monotonic_sequence, bool) or not isinstance(monotonic_sequence, int) or monotonic_sequence < 1:
                raise Phase3StoreError("monotonic_sequence_must_be_positive_integer")
            if event_type != "account_twin_snapshot" or subject_id != monotonic_scope:
                raise Phase3StoreError("monotonic_guard_only_supports_account_twin_snapshot_scope")
            if payload.get("sequence") != str(monotonic_sequence):
                raise Phase3StoreError("monotonic_sequence_payload_mismatch")
            expected_scope = f'{payload.get("account_fingerprint")}:{payload.get("terminal_instance_id")}'
            if expected_scope != monotonic_scope:
                raise Phase3StoreError("monotonic_scope_payload_mismatch")
        timestamp = _utc(recorded_at_utc)
        payload_json = _canonical(payload).decode("utf-8")
        normalized_payload = json.loads(payload_json)
        request_hash = _hash({
            "event_id": event_id, "event_type": event_type, "subject_id": subject_id,
            "actor_ref": actor_ref, "recorded_at_utc": timestamp,
            "payload": normalized_payload,
        })
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            existing = conn.execute(
                "SELECT * FROM mgx_events WHERE idempotency_key=?",
                (idempotency_key,),
            ).fetchone()
            if existing:
                if existing["request_hash"] != request_hash:
                    raise IdempotencyConflict("idempotency key was already used for a different request")
                conn.commit()
                return self._from_row(existing)
            if monotonic_scope is not None:
                rows = conn.execute(
                    "SELECT payload_json FROM mgx_events WHERE event_type=? AND subject_id=?",
                    ("account_twin_snapshot", monotonic_scope),
                ).fetchall()
                durable_head = 0
                for stored in rows:
                    try:
                        stored_sequence = int(json.loads(stored["payload_json"]).get("sequence", 0))
                    except (TypeError, ValueError, json.JSONDecodeError):
                        raise Phase3StoreError("stored_account_snapshot_sequence_corrupt")
                    durable_head = max(durable_head, stored_sequence)
                if monotonic_sequence <= durable_head:
                    raise MonotonicSequenceConflict("account_snapshot_sequence_not_strictly_increasing")
            previous = conn.execute(
                "SELECT event_hash FROM mgx_events ORDER BY sequence DESC LIMIT 1"
            ).fetchone()
            previous_hash = previous[0] if previous else GENESIS_HASH
            sequence = int(conn.execute(
                "SELECT COALESCE(MAX(sequence), 0) + 1 FROM mgx_events"
            ).fetchone()[0])
            unsigned = {
                "sequence": sequence, "event_id": event_id, "event_type": event_type,
                "subject_id": subject_id, "actor_ref": actor_ref,
                "recorded_at_utc": timestamp, "idempotency_key": idempotency_key,
                "request_hash": request_hash, "payload": normalized_payload,
                "previous_hash": previous_hash,
            }
            event_hash = _hash(unsigned)
            conn.execute(
                """INSERT INTO mgx_events
                (sequence,event_id,event_type,subject_id,actor_ref,recorded_at_utc,
                 idempotency_key,request_hash,payload_json,previous_hash,event_hash)
                VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                (sequence,event_id,event_type,subject_id,actor_ref,timestamp,
                 idempotency_key,request_hash,payload_json,previous_hash,event_hash),
            )
            row = conn.execute("SELECT * FROM mgx_events WHERE sequence=?", (sequence,)).fetchone()
            conn.commit()
            return self._from_row(row)
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def list_events(self, *, after_sequence: int = 0, limit: int = 100) -> tuple[StoredEvent, ...]:
        if isinstance(after_sequence, bool) or after_sequence < 0:
            raise Phase3StoreError("after_sequence must be nonnegative")
        if isinstance(limit, bool) or not 1 <= limit <= 1000:
            raise Phase3StoreError("limit must be between 1 and 1000")
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT * FROM mgx_events WHERE sequence>? ORDER BY sequence LIMIT ?",
                (after_sequence, limit),
            ).fetchall()
            return tuple(self._from_row(row) for row in rows)

    def verify(self) -> bool:
        previous = GENESIS_HASH
        expected_sequence = 1
        try:
            with closing(self._connect()) as conn:
                rows = conn.execute("SELECT * FROM mgx_events ORDER BY sequence").fetchall()
        except sqlite3.Error:
            return False
        for row in rows:
            try:
                event = self._from_row(row)
                if event.sequence != expected_sequence or event.previous_hash != previous:
                    return False
                unsigned = {
                    "sequence": event.sequence, "event_id": event.event_id,
                    "event_type": event.event_type, "subject_id": event.subject_id,
                    "actor_ref": event.actor_ref, "recorded_at_utc": event.recorded_at_utc,
                    "idempotency_key": event.idempotency_key, "request_hash": event.request_hash,
                    "payload": event.payload, "previous_hash": event.previous_hash,
                }
                if _hash(unsigned) != event.event_hash:
                    return False
                expected_request_hash = _hash({
                    "event_id": event.event_id, "event_type": event.event_type,
                    "subject_id": event.subject_id, "actor_ref": event.actor_ref,
                    "recorded_at_utc": event.recorded_at_utc, "payload": event.payload,
                })
                if expected_request_hash != event.request_hash:
                    return False
                previous = event.event_hash
                expected_sequence += 1
            except (ValueError, TypeError, KeyError, json.JSONDecodeError):
                return False
        return True

    def record_service_output(self, *, service: str, event_id: str,
                              subject_id: str, actor_ref: str,
                              recorded_at_utc: str, idempotency_key: str,
                              result: dict[str, Any]) -> StoredEvent:
        """Persist a serialized output from one of the six Phase 2 services."""
        service_events = {
            "asset_lifecycle": "asset_transition",
            "portfolio_exposure": "portfolio_snapshot",
            "stress_testing": "stress_test",
            "execution_cost": "execution_cost_estimate",
            "model_risk": "model_risk_transition",
            "research_library": "research_artifact",
        }
        if service not in service_events:
            raise Phase3StoreError("unknown Phase 2 service")
        if not isinstance(result, dict) or not result:
            raise Phase3StoreError("service result must be a non-empty object")
        return self.append(
            event_id=event_id, event_type=service_events[service],
            subject_id=subject_id, actor_ref=actor_ref,
            recorded_at_utc=recorded_at_utc, idempotency_key=idempotency_key,
            payload={"service": service, "service_result": result},
        )

    def readiness(self) -> dict[str, Any]:
        chain_valid = self.verify()
        return {
            "local_journal": "ready" if chain_valid else "degraded",
            "journal_chain_valid": chain_valid,
            "authentication_provider": "not_integrated",
            "signed_owner_approvals": "not_integrated",
            "remote_database": "not_configured",
            "market_data": "not_connected",
            "broker_account": "not_connected",
            "order_execution": "disabled",
            "live_trading": False,
        }
