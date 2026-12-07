"""Persistent, offline source registry and caller-reported data-health observations.

This module stores source metadata and health observations in a local SQLite
append-only hash chain. It does not fetch providers, test connectivity, store
credentials, schedule polling, or establish that a source is live.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
import hashlib
import json
import math
import os
import re
from pathlib import Path
import sqlite3
from contextlib import closing
from typing import Any

from mgx.gfimac import (
    CostClass, SourceContract, SourceRegistry, SourceStatus, _canonical, _utc,
)


GENESIS_HASH = "0" * 64


class SourceHealthError(ValueError):
    """Invalid source revision, observation, or persistent store state."""


class ObservationOutcome(str, Enum):
    SUCCESS = "SUCCESS"
    FAILURE = "FAILURE"


@dataclass(frozen=True)
class SourceHealth:
    source_id: str
    source_revision: int
    state: str
    latest_outcome: str | None
    observed_at_utc: str | None
    age_seconds: float | None
    latency_ms: int | None
    observation_count: int
    failure_count: int


@dataclass(frozen=True)
class SourceObservation:
    event_id: str
    source_revision: int | None
    actor_ref: str
    recorded_at_utc: str
    outcome: str
    observed_at_utc: str
    latency_ms: int | None
    error_code: str | None


def _hash(value: dict[str, Any]) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _source_payload(source: SourceContract) -> dict[str, Any]:
    source.validate()
    if source.auth_method.strip().lower() not in {
        "none", "api_key", "oauth2", "mtls", "signed_request", "other", "unknown",
    }:
        raise SourceHealthError("auth_method_must_be_a_nonsecret_method_label")
    if source.status is SourceStatus.CONNECTED:
        raise SourceHealthError("connected_status_cannot_be_asserted_without_provider_adapter")
    return {
        "source_id": source.source_id,
        "provider_name": source.provider_name,
        "source_type": source.source_type,
        "official_url": source.official_url,
        "data_categories": list(source.data_categories),
        "terms_reference": source.terms_reference,
        "cost_class": source.cost_class.value,
        "rate_limit_reference": source.rate_limit_reference,
        "coverage": list(source.coverage),
        "auth_method": source.auth_method,
        "update_cadence_seconds": source.update_cadence_seconds,
        "status": source.status.value,
        "reviewed_at_utc": source.reviewed_at_utc,
        "connected_at_utc": None,
    }


def _source_from_payload(payload: dict[str, Any]) -> SourceContract:
    source = SourceContract(
        source_id=payload["source_id"],
        provider_name=payload["provider_name"],
        source_type=payload["source_type"],
        official_url=payload["official_url"],
        data_categories=tuple(payload["data_categories"]),
        terms_reference=payload["terms_reference"],
        cost_class=CostClass(payload["cost_class"]),
        rate_limit_reference=payload["rate_limit_reference"],
        coverage=tuple(payload["coverage"]),
        auth_method=payload["auth_method"],
        update_cadence_seconds=payload["update_cadence_seconds"],
        status=SourceStatus(payload["status"]),
        reviewed_at_utc=payload["reviewed_at_utc"],
        connected_at_utc=None,
    )
    _source_payload(source)
    return source


def _health_from_snapshot(
    source: SourceContract, source_revision: int,
    payloads: list[dict[str, Any]], *,
    as_of: datetime, stale_after_seconds: int,
) -> SourceHealth:
    latest = payloads[-1] if payloads else None
    observed = _utc(latest["observed_at_utc"], "observed_at_utc") if latest else None
    age = (as_of - observed).total_seconds() if observed else None
    if age is not None and age < 0:
        state = "INVALID_FUTURE_OBSERVATION"
    elif source.status is SourceStatus.DISABLED:
        state = "DISABLED"
    elif source.status is SourceStatus.REGISTERED_UNVERIFIED:
        state = "SOURCE_UNREVIEWED"
    elif latest is None:
        state = "NO_OBSERVATION"
    elif age is not None and age > stale_after_seconds:
        state = "OBSERVATION_STALE"
    elif latest["outcome"] == ObservationOutcome.FAILURE.value:
        state = "FAILURE_REPORTED"
    else:
        state = "RECENT_SUCCESS_REPORTED"
    return SourceHealth(
        source.source_id, source_revision, state, latest["outcome"] if latest else None,
        latest["observed_at_utc"] if latest else None, age,
        latest["latency_ms"] if latest else None, len(payloads),
        sum(1 for payload in payloads if payload["outcome"] == ObservationOutcome.FAILURE.value),
    )


class PersistentSourceRegistry:
    """Atomic SQLite source revisions and caller-reported health observations.

    Revision compare-and-swap is performed under BEGIN IMMEDIATE. Each mutation
    is one append-only, globally hash-chained event. The local file remains
    replaceable by a privileged filesystem owner; external checkpoints/backups
    are still required for production-grade tamper resistance.
    """

    def __init__(self, path: str | Path, *, timeout_seconds: float = 10.0):
        self.path = str(path)
        if self.path == ":memory:":
            raise SourceHealthError("file_backed_database_required")
        self.timeout_seconds = self._validated_timeout(timeout_seconds)
        self._assert_schema()

    @staticmethod
    def _validated_timeout(timeout_seconds: float) -> float:
        if isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, (int, float)):
            raise SourceHealthError("timeout_seconds_must_be_positive_finite_number")
        try:
            timeout = float(timeout_seconds)
        except (OverflowError, TypeError, ValueError) as exc:
            raise SourceHealthError("timeout_seconds_must_be_positive_finite_number") from exc
        if not math.isfinite(timeout) or timeout <= 0:
            raise SourceHealthError("timeout_seconds_must_be_positive_finite_number")
        return timeout

    @classmethod
    def _bootstrap_on_existing_file(cls, path: str | Path, *, timeout_seconds: float = 10.0) -> "PersistentSourceRegistry":
        """Internal schema bootstrap used only after an exclusive new-file create."""
        obj = cls.__new__(cls)
        obj.path = str(Path(path).expanduser().resolve())
        obj.timeout_seconds = cls._validated_timeout(timeout_seconds)
        obj._initialize()
        obj._assert_schema()
        return obj

    @classmethod
    def create_new(cls, path: str | Path, *, timeout_seconds: float = 10.0) -> "PersistentSourceRegistry":
        """Exclusively create a new registry; existing files are never bootstrapped."""
        target = Path(path).expanduser().resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            fd = os.open(str(target), os.O_CREAT | os.O_EXCL | os.O_RDWR, 0o600)
        except FileExistsError as exc:
            raise SourceHealthError("source_registry_already_exists_refusing_reinitialize") from exc
        os.close(fd)
        return cls._bootstrap_on_existing_file(target, timeout_seconds=timeout_seconds)

    def _connect(self) -> sqlite3.Connection:
        database_uri = f"{Path(self.path).expanduser().resolve().as_uri()}?mode=rw"
        conn = sqlite3.connect(database_uri, uri=True, timeout=self.timeout_seconds,
                               isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute(f"PRAGMA busy_timeout={int(self.timeout_seconds * 1000)}")
        conn.execute("PRAGMA synchronous=FULL")
        return conn

    def _assert_schema(self) -> None:
        try:
            with closing(self._connect()) as conn:
                conn.execute("SELECT sequence,event_hash FROM source_events LIMIT 0")
                triggers = {row[0] for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='trigger'"
                ).fetchall()}
                if not {"source_events_no_update", "source_events_no_delete"}.issubset(triggers):
                    raise SourceHealthError("source_registry_schema_or_append_only_triggers_missing")
        except sqlite3.Error as exc:
            raise SourceHealthError("source_registry_missing_or_invalid_schema") from exc

    def _assert_integrity(self) -> None:
        if not self.verify():
            raise SourceHealthError("journal_integrity_failed")

    def _initialize(self) -> None:
        with closing(self._connect()) as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS source_events (
                    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_id TEXT NOT NULL UNIQUE,
                    event_type TEXT NOT NULL CHECK(event_type IN ('SOURCE_REVISION','HEALTH_OBSERVATION')),
                    subject_id TEXT NOT NULL,
                    actor_ref TEXT NOT NULL,
                    recorded_at_utc TEXT NOT NULL,
                    idempotency_key TEXT NOT NULL UNIQUE,
                    request_hash TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    previous_hash TEXT NOT NULL,
                    event_hash TEXT NOT NULL UNIQUE
                );
                CREATE TRIGGER IF NOT EXISTS source_events_no_update
                BEFORE UPDATE ON source_events
                BEGIN SELECT RAISE(ABORT, 'source event log is append-only'); END;
                CREATE TRIGGER IF NOT EXISTS source_events_no_delete
                BEFORE DELETE ON source_events
                BEGIN SELECT RAISE(ABORT, 'source event log is append-only'); END;
            """)

    @staticmethod
    def _validate_source_id(source_id: str) -> None:
        if not isinstance(source_id, str) or not source_id.strip() or len(source_id) > 200:
            raise SourceHealthError("source_id_must_be_nonempty_up_to_200_chars")

    @staticmethod
    def _validate_meta(event_id: str, actor_ref: str, idempotency_key: str) -> None:
        for name, value in (("event_id", event_id), ("actor_ref", actor_ref),
                            ("idempotency_key", idempotency_key)):
            if not isinstance(value, str) or not value.strip() or len(value) > 200:
                raise SourceHealthError(f"{name}_must_be_nonempty_up_to_200_chars")

    def _append_locked(self, conn: sqlite3.Connection, *, event_id: str,
                       event_type: str, subject_id: str, actor_ref: str,
                       recorded_at_utc: str, idempotency_key: str,
                       payload: dict[str, Any]) -> dict[str, Any]:
        timestamp = _utc(recorded_at_utc, "recorded_at_utc").isoformat().replace("+00:00", "Z")
        payload_json = _canonical(payload)
        request_hash = _hash({
            "event_id": event_id, "event_type": event_type,
            "subject_id": subject_id, "actor_ref": actor_ref,
            "recorded_at_utc": timestamp, "payload": payload,
        })
        existing = conn.execute(
            "SELECT * FROM source_events WHERE idempotency_key=?", (idempotency_key,)
        ).fetchone()
        if existing:
            if existing["request_hash"] != request_hash:
                raise SourceHealthError("idempotency_key_reused_with_different_request")
            return dict(existing)
        previous_row = conn.execute(
            "SELECT event_hash FROM source_events ORDER BY sequence DESC LIMIT 1"
        ).fetchone()
        previous_hash = previous_row["event_hash"] if previous_row else GENESIS_HASH
        sequence = int(conn.execute(
            "SELECT COALESCE(MAX(sequence),0)+1 FROM source_events"
        ).fetchone()[0])
        unsigned = {
            "sequence": sequence, "event_id": event_id, "event_type": event_type,
            "subject_id": subject_id, "actor_ref": actor_ref,
            "recorded_at_utc": timestamp, "idempotency_key": idempotency_key,
            "request_hash": request_hash, "payload": payload,
            "previous_hash": previous_hash,
        }
        event_hash = _hash(unsigned)
        conn.execute(
            """INSERT INTO source_events
            (sequence,event_id,event_type,subject_id,actor_ref,recorded_at_utc,
             idempotency_key,request_hash,payload_json,previous_hash,event_hash)
            VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (sequence,event_id,event_type,subject_id,actor_ref,timestamp,
             idempotency_key,request_hash,payload_json,previous_hash,event_hash),
        )
        return dict(conn.execute(
            "SELECT * FROM source_events WHERE sequence=?", (sequence,)
        ).fetchone())

    def register(self, source: SourceContract, *, expected_revision: int = 0,
                 event_id: str, actor_ref: str, recorded_at_utc: str,
                 idempotency_key: str) -> int:
        return self.revise(source, expected_revision=expected_revision,
                           event_id=event_id, actor_ref=actor_ref,
                           recorded_at_utc=recorded_at_utc,
                           idempotency_key=idempotency_key)

    def revise(self, source: SourceContract, *, expected_revision: int,
               event_id: str, actor_ref: str, recorded_at_utc: str,
               idempotency_key: str) -> int:
        self._validate_meta(event_id, actor_ref, idempotency_key)
        if isinstance(expected_revision, bool) or not isinstance(expected_revision, int) or expected_revision < 0:
            raise SourceHealthError("expected_revision_must_be_nonnegative_integer")
        payload_source = _source_payload(source)
        self._assert_integrity()
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            timestamp = _utc(recorded_at_utc, "recorded_at_utc").isoformat().replace("+00:00", "Z")
            requested_payload = {"revision": expected_revision + 1, "source": payload_source}
            requested_hash = _hash({
                "event_id": event_id, "event_type": "SOURCE_REVISION",
                "subject_id": source.source_id, "actor_ref": actor_ref,
                "recorded_at_utc": timestamp, "payload": requested_payload,
            })
            prior_request = conn.execute(
                "SELECT request_hash, payload_json FROM source_events WHERE idempotency_key=?",
                (idempotency_key,),
            ).fetchone()
            if prior_request:
                if prior_request["request_hash"] != requested_hash:
                    raise SourceHealthError("idempotency_key_reused_with_different_request")
                conn.commit()
                return int(json.loads(prior_request["payload_json"])["revision"])
            rows = conn.execute(
                "SELECT payload_json FROM source_events WHERE event_type='SOURCE_REVISION' AND subject_id=? ORDER BY sequence",
                (source.source_id,),
            ).fetchall()
            current = json.loads(rows[-1]["payload_json"])["revision"] if rows else 0
            if current != expected_revision:
                raise SourceHealthError("source_revision_conflict")
            revision = current + 1
            payload = {"revision": revision, "source": payload_source}
            self._append_locked(
                conn, event_id=event_id, event_type="SOURCE_REVISION",
                subject_id=source.source_id, actor_ref=actor_ref,
                recorded_at_utc=recorded_at_utc, idempotency_key=idempotency_key,
                payload=payload,
            )
            conn.commit()
            return revision
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def get(self, source_id: str) -> tuple[int, SourceContract]:
        self._validate_source_id(source_id)
        self._assert_integrity()
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT payload_json FROM source_events WHERE event_type='SOURCE_REVISION' AND subject_id=? ORDER BY sequence DESC LIMIT 1",
                (source_id,),
            ).fetchone()
        if row is None:
            raise SourceHealthError("source_not_registered")
        payload = json.loads(row["payload_json"])
        return payload["revision"], _source_from_payload(payload["source"])

    def history(self, source_id: str) -> tuple[tuple[int, SourceContract], ...]:
        self._validate_source_id(source_id)
        self._assert_integrity()
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT payload_json FROM source_events WHERE event_type='SOURCE_REVISION' AND subject_id=? ORDER BY sequence",
                (source_id,),
            ).fetchall()
        return tuple(
            (payload["revision"], _source_from_payload(payload["source"]))
            for payload in (json.loads(row["payload_json"]) for row in rows)
        )

    def snapshot(self) -> tuple[tuple[int, SourceContract], ...]:
        self._assert_integrity()
        with closing(self._connect()) as conn:
            rows = conn.execute(
                """SELECT e.payload_json FROM source_events e
                JOIN (SELECT subject_id, MAX(sequence) AS seq FROM source_events
                      WHERE event_type='SOURCE_REVISION' GROUP BY subject_id) latest
                ON e.subject_id=latest.subject_id AND e.sequence=latest.seq
                ORDER BY e.subject_id"""
            ).fetchall()
        result = []
        for row in rows:
            payload = json.loads(row["payload_json"])
            result.append((payload["revision"], _source_from_payload(payload["source"])))
        return tuple(result)

    def observe(self, *, source_id: str, outcome: ObservationOutcome,
                observed_at_utc: str, latency_ms: int | None,
                error_code: str | None = None, event_id: str,
                actor_ref: str, recorded_at_utc: str,
                idempotency_key: str) -> None:
        self._validate_source_id(source_id)
        self._validate_meta(event_id, actor_ref, idempotency_key)
        self._assert_integrity()
        if not isinstance(outcome, ObservationOutcome):
            raise SourceHealthError("outcome_must_use_supported_enum")
        observed = _utc(observed_at_utc, "observed_at_utc")
        recorded = _utc(recorded_at_utc, "recorded_at_utc")
        if observed > recorded:
            raise SourceHealthError("observation_cannot_be_after_record_time")
        if latency_ms is not None and (isinstance(latency_ms, bool) or not isinstance(latency_ms, int) or latency_ms < 0):
            raise SourceHealthError("latency_ms_must_be_nonnegative_integer")
        if outcome is ObservationOutcome.SUCCESS and latency_ms is None:
            raise SourceHealthError("successful_observation_requires_latency")
        if error_code is not None and (
            not isinstance(error_code, str)
            or re.fullmatch(r"[A-Za-z0-9_.:-]{1,80}", error_code) is None
        ):
            raise SourceHealthError("error_code_must_be_short_machine_readable_code")
        if outcome is ObservationOutcome.SUCCESS and error_code is not None:
            raise SourceHealthError("successful_observation_cannot_have_error_code")
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            latest_revision = conn.execute(
                "SELECT payload_json FROM source_events WHERE event_type='SOURCE_REVISION' AND subject_id=? ORDER BY sequence DESC LIMIT 1",
                (source_id,),
            ).fetchone()
            if latest_revision is None:
                raise SourceHealthError("source_not_registered")
            source_revision = int(json.loads(latest_revision["payload_json"])["revision"])
            payload = {
                "source_revision": source_revision,
                "outcome": outcome.value, "observed_at_utc": observed.isoformat().replace("+00:00", "Z"),
                "latency_ms": latency_ms, "error_code": error_code,
            }
            self._append_locked(
                conn, event_id=event_id, event_type="HEALTH_OBSERVATION",
                subject_id=source_id, actor_ref=actor_ref,
                recorded_at_utc=recorded.isoformat().replace("+00:00", "Z"),
                idempotency_key=idempotency_key, payload=payload,
            )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def observation_history(self, source_id: str) -> tuple[SourceObservation, ...]:
        self._validate_source_id(source_id)
        self._assert_integrity()
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT event_id, actor_ref, recorded_at_utc, payload_json FROM source_events WHERE event_type='HEALTH_OBSERVATION' AND subject_id=? ORDER BY sequence",
                (source_id,),
            ).fetchall()
        return tuple(
            SourceObservation(
                event_id=row["event_id"], actor_ref=row["actor_ref"],
                recorded_at_utc=row["recorded_at_utc"],
                outcome=payload["outcome"], observed_at_utc=payload["observed_at_utc"],
                source_revision=payload.get("source_revision"),
                latency_ms=payload["latency_ms"], error_code=payload["error_code"],
            )
            for row in rows for payload in (json.loads(row["payload_json"]),)
        )

    def health(self, source_id: str, *, as_of_utc: str,
               stale_after_seconds: int | None = None) -> SourceHealth:
        self._validate_source_id(source_id)
        now = _utc(as_of_utc, "as_of_utc")
        rows = self._read_verified_rows()
        source_payload = None
        source_revision = 0
        observations: list[dict[str, Any]] = []
        for row in rows:
            # Historical health is bounded by when the system recorded evidence,
            # not merely by the provider's claimed observation timestamp.
            if _utc(row["recorded_at_utc"], "recorded_at_utc") > now:
                continue
            payload = json.loads(row["payload_json"])
            if row["subject_id"] != source_id:
                continue
            if row["event_type"] == "SOURCE_REVISION":
                source_payload = payload["source"]
                source_revision = int(payload["revision"])
            elif row["event_type"] == "HEALTH_OBSERVATION":
                observations.append(payload)
        if source_payload is None:
            raise SourceHealthError("source_not_registered")
        source = _source_from_payload(source_payload)
        if stale_after_seconds is None:
            stale_after_seconds = source.update_cadence_seconds * 3
        if isinstance(stale_after_seconds, bool) or not isinstance(stale_after_seconds, int) or stale_after_seconds < 0:
            raise SourceHealthError("stale_after_seconds_must_be_nonnegative_integer")
        observations = [
            payload for payload in observations
            if payload.get("source_revision") == source_revision
        ]
        return _health_from_snapshot(
            source, source_revision, observations, as_of=now,
            stale_after_seconds=stale_after_seconds,
        )

    def to_gfimac_registry(self) -> SourceRegistry:
        """Build the existing in-memory GFIMAC registry from verified latest revisions."""
        return SourceRegistry(source for _, source in self.snapshot())

    def gfimac_snapshot_details(
        self, *, as_of_utc: str,
    ) -> tuple[SourceRegistry, dict[str, str], dict[str, int]]:
        """Return contracts, health and exact revisions from one verified point-in-time snapshot."""
        now = _utc(as_of_utc, "as_of_utc")
        rows = self._read_verified_rows()
        sources: dict[str, tuple[int, SourceContract]] = {}
        observations: dict[str, list[dict[str, Any]]] = {}
        for row in rows:
            # Exclude revisions and observations not yet recorded at the
            # requested replay instant; this prevents historical look-ahead.
            if _utc(row["recorded_at_utc"], "recorded_at_utc") > now:
                continue
            payload = json.loads(row["payload_json"])
            if row["event_type"] == "SOURCE_REVISION":
                sources[row["subject_id"]] = (
                    int(payload["revision"]), _source_from_payload(payload["source"])
                )
            elif row["event_type"] == "HEALTH_OBSERVATION":
                observations.setdefault(row["subject_id"], []).append(payload)
        revisions = {
            source_id: revision
            for source_id, (revision, _) in sorted(sources.items())
        }
        health = {
            source_id: _health_from_snapshot(
                source, revision,
                [item for item in observations.get(source_id, [])
                 if item.get("source_revision") == revision],
                as_of=now,
                stale_after_seconds=source.update_cadence_seconds * 3,
            ).state
            for source_id, (revision, source) in sorted(sources.items())
        }
        registry = SourceRegistry(source for _, source in sources.values())
        return registry, health, revisions

    def gfimac_snapshot(self, *, as_of_utc: str) -> tuple[SourceRegistry, dict[str, str]]:
        """Compatibility API backed by the same point-in-time snapshot implementation."""
        registry, health, _ = self.gfimac_snapshot_details(as_of_utc=as_of_utc)
        return registry, health

    def health_status_map(self, *, as_of_utc: str) -> dict[str, str]:
        """Return one consistent, verified point-in-time health snapshot for GFIMAC and MIEDS."""
        return self.gfimac_snapshot(as_of_utc=as_of_utc)[1]

    @property
    def event_count(self) -> int:
        with closing(self._connect()) as conn:
            return int(conn.execute("SELECT COUNT(*) FROM source_events").fetchone()[0])

    @property
    def head_hash(self) -> str:
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT event_hash FROM source_events ORDER BY sequence DESC LIMIT 1"
            ).fetchone()
        return row["event_hash"] if row else GENESIS_HASH

    @staticmethod
    def _verify_rows(rows: list[sqlite3.Row]) -> bool:
        previous = GENESIS_HASH
        expected = 1
        for row in rows:
            try:
                payload = json.loads(row["payload_json"])
                if row["sequence"] != expected or row["previous_hash"] != previous:
                    return False
                unsigned = {
                    "sequence": row["sequence"], "event_id": row["event_id"],
                    "event_type": row["event_type"], "subject_id": row["subject_id"],
                    "actor_ref": row["actor_ref"], "recorded_at_utc": row["recorded_at_utc"],
                    "idempotency_key": row["idempotency_key"], "request_hash": row["request_hash"],
                    "payload": payload, "previous_hash": previous,
                }
                if _hash(unsigned) != row["event_hash"]:
                    return False
                expected_request = _hash({
                    "event_id": row["event_id"], "event_type": row["event_type"],
                    "subject_id": row["subject_id"], "actor_ref": row["actor_ref"],
                    "recorded_at_utc": row["recorded_at_utc"], "payload": payload,
                })
                if expected_request != row["request_hash"]:
                    return False
                previous = row["event_hash"]
                expected += 1
            except (ValueError, TypeError, KeyError, json.JSONDecodeError):
                return False
        return True

    def _read_verified_rows(self) -> list[sqlite3.Row]:
        with closing(self._connect()) as conn:
            conn.execute("BEGIN")
            rows = conn.execute("SELECT * FROM source_events ORDER BY sequence").fetchall()
            if not self._verify_rows(rows):
                raise SourceHealthError("journal_integrity_failed")
            return rows

    def verify(self) -> bool:
        try:
            self._read_verified_rows()
            return True
        except (sqlite3.Error, SourceHealthError, OSError):
            return False
