"""Durable append-only journal for authenticated advisory council outcomes.

Stores decision metadata and evidence references, never private keys or evidence bodies.
The caller supplies a local SQLite path and is responsible for filesystem protection,
backup, retention, and recovery. A local hash chain detects accidental/tamper edits but
is not an external trust anchor against full database replacement.
"""
from dataclasses import dataclass
from datetime import datetime
import hashlib
import json
import sqlite3
from threading import Lock

from .council import CouncilResult

_DOMAIN = b"ASI-COUNCIL-JOURNAL-V1\x00"
_ZERO_HASH = "0" * 64


@dataclass(frozen=True)
class CouncilJournalRecord:
    sequence: int
    packet_id: str
    claim_id: str
    status: str
    reviewers: tuple[str, ...]
    accepted_evidence_ids: tuple[str, ...]
    excluded_evidence_ids: tuple[str, ...]
    limitations: tuple[str, ...]
    recorded_at: str
    previous_hash: str
    event_hash: str


class SQLiteCouncilJournal:
    """Persist one immutable council outcome per packet/claim in local SQLite."""

    def __init__(self, database_path: str) -> None:
        if not isinstance(database_path, str) or not database_path.strip():
            raise ValueError("database_path must be a non-empty path")
        self._lock = Lock()
        self._connection = sqlite3.connect(
            database_path, timeout=10.0, isolation_level=None,
            check_same_thread=False,
        )
        self._connection.execute("PRAGMA busy_timeout = 10000")
        self._connection.execute("PRAGMA foreign_keys = ON")
        self._connection.execute("""
            CREATE TABLE IF NOT EXISTS asi_council_events (
                sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                packet_id TEXT NOT NULL,
                claim_id TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                recorded_at TEXT NOT NULL,
                previous_hash TEXT NOT NULL,
                event_hash TEXT NOT NULL UNIQUE,
                UNIQUE(packet_id, claim_id)
            )
        """)
        for operation in ("UPDATE", "DELETE"):
            self._connection.execute(f"""
                CREATE TRIGGER IF NOT EXISTS asi_council_events_no_{operation.lower()}
                BEFORE {operation} ON asi_council_events
                BEGIN SELECT RAISE(ABORT, 'ASI council journal is append-only'); END
            """)

    @staticmethod
    def _canonical(payload: dict) -> str:
        return json.dumps(payload, ensure_ascii=False, sort_keys=True,
                          separators=(",", ":"), allow_nan=False)

    @classmethod
    def _hash(cls, sequence: int, packet_id: str, claim_id: str,
              payload_json: str, recorded_at: str, previous_hash: str) -> str:
        body = cls._canonical({
            "sequence": sequence, "packet_id": packet_id, "claim_id": claim_id,
            "payload_json": payload_json, "recorded_at": recorded_at,
            "previous_hash": previous_hash,
        }).encode("utf-8")
        return hashlib.sha256(_DOMAIN + body).hexdigest()

    @staticmethod
    def _payload(result: CouncilResult) -> dict:
        if not isinstance(result, CouncilResult):
            raise TypeError("result must be a CouncilResult")
        if not isinstance(result.claim_id, str) or not result.claim_id.strip() or len(result.claim_id) > 128:
            raise ValueError("result claim_id must be non-empty and at most 128 characters")
        if not isinstance(result.status, str) or result.status not in {
            "INSUFFICIENT_REVIEW", "INSUFFICIENT_EVIDENCE", "CONFLICTED",
            "CHALLENGED", "UNANIMOUS_SUPPORT_REQUIRES_EXTERNAL_REVIEW",
        }:
            raise ValueError("unsupported council result status")
        if result.execution_authorized is not False:
            raise ValueError("council journal refuses any execution-authorized result")
        fields = (
            ("reviewers", result.reviewers),
            ("accepted_evidence_ids", result.accepted_evidence_ids),
            ("excluded_evidence_ids", result.excluded_evidence_ids),
            ("limitations", result.limitations),
        )
        for name, values in fields:
            if not isinstance(values, tuple):
                raise TypeError(f"{name} must be an immutable tuple")
            if any(not isinstance(value, str) or not value.strip() for value in values):
                raise ValueError(f"{name} must contain non-empty strings")
            limit = 512 if name == "limitations" else 256
            if len(values) > 128 or any(len(value) > limit for value in values):
                raise ValueError(f"{name} exceeds journal bounds")
            if len(set(values)) != len(values):
                raise ValueError(f"{name} must not contain duplicates")
        if not result.reviewers or len(result.reviewers) > 32:
            raise ValueError("a persisted council result requires 1 to 32 reviewer identities")
        if not result.limitations:
            raise ValueError("a persisted council result requires limitations")
        if any(len(value) > 128 for value in result.reviewers):
            raise ValueError("reviewer identities exceed journal bounds")
        if set(result.accepted_evidence_ids) & set(result.excluded_evidence_ids):
            raise ValueError("accepted and excluded evidence references must be disjoint")
        return {
            "status": result.status,
            "reviewers": list(result.reviewers),
            "accepted_evidence_ids": list(result.accepted_evidence_ids),
            "excluded_evidence_ids": list(result.excluded_evidence_ids),
            "limitations": list(result.limitations),
            "execution_authorized": False,
        }

    @classmethod
    def _verify_rows(cls, rows) -> bool:
        previous_hash = _ZERO_HASH
        seen = set()
        valid_statuses = {
            "INSUFFICIENT_REVIEW", "INSUFFICIENT_EVIDENCE", "CONFLICTED",
            "CHALLENGED", "UNANIMOUS_SUPPORT_REQUIRES_EXTERNAL_REVIEW",
        }
        try:
            for expected_sequence, row in enumerate(rows, start=1):
                sequence, packet_id, claim_id, payload_json, recorded_at, prev, digest = row
                if (
                    sequence != expected_sequence
                    or not isinstance(packet_id, str) or not packet_id.strip() or len(packet_id) > 128
                    or not isinstance(claim_id, str) or not claim_id.strip() or len(claim_id) > 128
                    or not isinstance(payload_json, str) or len(payload_json) > 65536
                    or not isinstance(recorded_at, str) or not recorded_at.strip() or len(recorded_at) > 64
                    or not isinstance(prev, str) or not isinstance(digest, str)
                    or prev != previous_hash
                ):
                    return False
                if (packet_id, claim_id) in seen:
                    return False
                seen.add((packet_id, claim_id))
                payload = json.loads(payload_json)
                if not isinstance(payload, dict) or set(payload) != {
                    "status", "reviewers", "accepted_evidence_ids",
                    "excluded_evidence_ids", "limitations", "execution_authorized",
                }:
                    return False
                if payload["status"] not in valid_statuses or payload["execution_authorized"] is not False:
                    return False
                for field in ("reviewers", "accepted_evidence_ids",
                              "excluded_evidence_ids", "limitations"):
                    values = payload[field]
                    if (not isinstance(values, list)
                            or any(not isinstance(value, str) or not value.strip() for value in values)
                            or len(set(values)) != len(values) or len(values) > 128):
                        return False
                    limit = 512 if field == "limitations" else 256
                    if any(len(value) > limit for value in values):
                        return False
                if (not payload["reviewers"] or len(payload["reviewers"]) > 32
                        or any(len(value) > 128 for value in payload["reviewers"])
                        or not payload["limitations"]):
                    return False
                if set(payload["accepted_evidence_ids"]) & set(payload["excluded_evidence_ids"]):
                    return False
                if cls._canonical(payload) != payload_json:
                    return False
                if cls._hash(sequence, packet_id, claim_id, payload_json, recorded_at, prev) != digest:
                    return False
                parsed = datetime.fromisoformat(recorded_at.replace("Z", "+00:00"))
                if parsed.tzinfo is None or parsed.utcoffset() is None:
                    return False
                previous_hash = digest
            return True
        except (sqlite3.Error, ValueError, TypeError, KeyError,
                json.JSONDecodeError, AttributeError, OverflowError):
            return False

    def append(self, packet_id: str, result: CouncilResult, *, recorded_at: str) -> CouncilJournalRecord:
        if not isinstance(packet_id, str) or not packet_id.strip() or len(packet_id) > 128:
            raise ValueError("packet_id must be non-empty and at most 128 characters")
        if not isinstance(recorded_at, str) or not recorded_at.strip() or len(recorded_at) > 64:
            raise ValueError("recorded_at must be a bounded ISO-8601 timestamp")
        parsed = datetime.fromisoformat(recorded_at.replace("Z", "+00:00"))
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError("recorded_at must include a timezone")
        payload_json = self._canonical(self._payload(result))
        with self._lock:
            cursor = self._connection.cursor()
            try:
                cursor.execute("BEGIN IMMEDIATE")
                existing_rows = cursor.execute("""
                    SELECT sequence, packet_id, claim_id, payload_json, recorded_at,
                           previous_hash, event_hash
                    FROM asi_council_events ORDER BY sequence
                """).fetchall()
                if not self._verify_rows(existing_rows):
                    raise sqlite3.DatabaseError("existing council journal integrity check failed")
                previous = cursor.execute(
                    "SELECT sequence, event_hash FROM asi_council_events ORDER BY sequence DESC LIMIT 1"
                ).fetchone()
                sequence = (previous[0] + 1) if previous else 1
                previous_hash = previous[1] if previous else _ZERO_HASH
                event_hash = self._hash(sequence, packet_id, result.claim_id,
                                        payload_json, recorded_at, previous_hash)
                cursor.execute("""
                    INSERT INTO asi_council_events
                    (sequence, packet_id, claim_id, payload_json, recorded_at, previous_hash, event_hash)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (sequence, packet_id, result.claim_id, payload_json,
                      recorded_at, previous_hash, event_hash))
                cursor.execute("COMMIT")
            except Exception:
                if self._connection.in_transaction:
                    cursor.execute("ROLLBACK")
                raise
        return CouncilJournalRecord(
            sequence, packet_id, result.claim_id, result.status, result.reviewers,
            result.accepted_evidence_ids, result.excluded_evidence_ids,
            result.limitations, recorded_at, previous_hash, event_hash,
        )

    def _verified_rows(self):
        rows = self._connection.execute("""
            SELECT sequence, packet_id, claim_id, payload_json, recorded_at,
                   previous_hash, event_hash
            FROM asi_council_events ORDER BY sequence
        """).fetchall()
        if not self._verify_rows(rows):
            raise sqlite3.DatabaseError("council journal integrity check failed")
        return rows

    def get(self, packet_id: str, claim_id: str) -> CouncilJournalRecord | None:
        with self._lock:
            rows = self._verified_rows()
        for row in rows:
            if row[1] == packet_id and row[2] == claim_id:
                return self._record(row)
        return None

    @staticmethod
    def _record(row) -> CouncilJournalRecord:
        sequence, packet_id, claim_id, payload_json, recorded_at, previous_hash, event_hash = row
        payload = json.loads(payload_json)
        return CouncilJournalRecord(
            sequence, packet_id, claim_id, payload["status"],
            tuple(payload["reviewers"]), tuple(payload["accepted_evidence_ids"]),
            tuple(payload["excluded_evidence_ids"]), tuple(payload["limitations"]),
            recorded_at, previous_hash, event_hash,
        )

    def records(self) -> tuple[CouncilJournalRecord, ...]:
        with self._lock:
            rows = self._verified_rows()
        return tuple(self._record(row) for row in rows)

    def verify(self) -> bool:
        try:
            with self._lock:
                rows = self._connection.execute("""
                    SELECT sequence, packet_id, claim_id, payload_json, recorded_at,
                           previous_hash, event_hash
                    FROM asi_council_events ORDER BY sequence
                """).fetchall()
            return self._verify_rows(rows)
        except (sqlite3.Error, ValueError, TypeError, KeyError, json.JSONDecodeError):
            return False

    def close(self) -> None:
        with self._lock:
            self._connection.close()
