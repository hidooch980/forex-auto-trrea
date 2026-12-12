"""SQLite-backed append-only lifecycle registry for Ed25519 public keys.

Only public keys are stored. Administrative authorization is injected by the
caller; this module does not authenticate administrators or store private keys.
"""
from datetime import datetime, timezone
import hashlib
import json
import sqlite3
from threading import RLock
from typing import Callable, Mapping

from .ed25519_auth import Ed25519TrustedKey
from .proposal_auth import _validate_token


def _aware_timestamp(value: str) -> datetime:
    if not isinstance(value, str) or not value.strip() or len(value) > 64:
        raise ValueError("timestamp must be a bounded ISO-8601 string")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("timestamp must be a valid ISO-8601 string") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("timestamp must include a timezone")
    return parsed


class SQLiteEd25519KeyRegistry:
    """Persistent public-key registry with hash-linked, append-only audit events."""

    def __init__(
        self,
        database_path: str,
        *,
        authorize: Callable[[str, str, str, str], bool],
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        if not isinstance(database_path, str) or not database_path.strip():
            raise ValueError("database_path must be non-empty")
        if not callable(authorize):
            raise TypeError("authorize callback is required")
        if clock is not None and not callable(clock):
            raise TypeError("clock must be callable")
        self._authorize = authorize
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._lock = RLock()
        self._connection = sqlite3.connect(
            database_path, timeout=5.0, isolation_level=None,
            check_same_thread=False,
        )
        self._connection.execute("PRAGMA busy_timeout = 5000")
        self._connection.execute(
            """CREATE TABLE IF NOT EXISTS asi_ed25519_keys (
                specialist_id TEXT NOT NULL,
                key_id TEXT NOT NULL,
                public_key BLOB NOT NULL,
                not_before TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                revoked INTEGER NOT NULL DEFAULT 0 CHECK (revoked IN (0, 1)),
                created_at TEXT NOT NULL,
                revoked_at TEXT,
                PRIMARY KEY (specialist_id, key_id)
            )"""
        )
        self._connection.execute(
            """CREATE TABLE IF NOT EXISTS asi_ed25519_key_events (
                sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                action TEXT NOT NULL,
                specialist_id TEXT NOT NULL,
                key_id TEXT NOT NULL,
                actor_id TEXT NOT NULL,
                occurred_at TEXT NOT NULL,
                public_key_sha256 TEXT NOT NULL,
                not_before TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                previous_hash TEXT NOT NULL,
                event_hash TEXT NOT NULL UNIQUE
            )"""
        )
        self._connection.execute(
            """CREATE TRIGGER IF NOT EXISTS asi_ed25519_events_no_update
               BEFORE UPDATE ON asi_ed25519_key_events
               BEGIN SELECT RAISE(ABORT, 'key audit events are append-only'); END"""
        )
        self._connection.execute(
            """CREATE TRIGGER IF NOT EXISTS asi_ed25519_events_no_delete
               BEFORE DELETE ON asi_ed25519_key_events
               BEGIN SELECT RAISE(ABORT, 'key audit events are append-only'); END"""
        )

    def _now(self) -> str:
        value = self._clock()
        if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("registry clock must return a timezone-aware datetime")
        return value.isoformat()

    def _authorized(self, action: str, specialist_id: str, key_id: str, actor_id: str) -> bool:
        try:
            return self._authorize(action, specialist_id, key_id, actor_id) is True
        except Exception:
            return False

    def _chain_head(self) -> str:
        row = self._connection.execute(
            "SELECT event_hash FROM asi_ed25519_key_events ORDER BY sequence DESC LIMIT 1"
        ).fetchone()
        return row[0] if row else "GENESIS"

    @staticmethod
    def _event_hash(event: Mapping[str, str]) -> str:
        canonical = json.dumps(dict(event), sort_keys=True, separators=(",", ":")).encode("utf-8")
        return hashlib.sha256(b"ASI-ED25519-KEY-EVENT-V1\x00" + canonical).hexdigest()

    def _append_event(
        self, action: str, specialist_id: str, key_id: str, actor_id: str,
        occurred_at: str, public_key: bytes, not_before: str, expires_at: str,
    ) -> None:
        previous = self._chain_head()
        event = {
            "action": action, "specialist_id": specialist_id, "key_id": key_id,
            "actor_id": actor_id, "occurred_at": occurred_at,
            "public_key_sha256": hashlib.sha256(public_key).hexdigest(),
            "not_before": not_before, "expires_at": expires_at,
            "previous_hash": previous,
        }
        digest = self._event_hash(event)
        self._connection.execute(
            """INSERT INTO asi_ed25519_key_events
               (action, specialist_id, key_id, actor_id, occurred_at,
                public_key_sha256, not_before, expires_at, previous_hash, event_hash)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (action, specialist_id, key_id, actor_id, occurred_at,
             event["public_key_sha256"], not_before, expires_at, previous, digest),
        )

    def verify_audit_chain(self) -> bool:
        with self._lock:
            try:
                previous = "GENESIS"
                projection = {}
                rows = self._connection.execute(
                    """SELECT sequence, action, specialist_id, key_id, actor_id, occurred_at,
                              public_key_sha256, not_before, expires_at, previous_hash, event_hash
                       FROM asi_ed25519_key_events ORDER BY sequence"""
                ).fetchall()
                for expected_sequence, row in enumerate(rows, start=1):
                    (sequence, action, specialist_id, key_id, actor_id, occurred_at,
                     public_key_sha256, not_before, expires_at, previous_hash, event_hash) = row
                    if sequence != expected_sequence:
                        return False
                    event = {
                        "action": action, "specialist_id": specialist_id, "key_id": key_id,
                        "actor_id": actor_id, "occurred_at": occurred_at,
                        "public_key_sha256": public_key_sha256,
                        "not_before": not_before, "expires_at": expires_at,
                        "previous_hash": previous_hash,
                    }
                    if any(not isinstance(value, str) or not value.strip()
                           for value in (action, specialist_id, key_id, actor_id,
                                         occurred_at, public_key_sha256, not_before,
                                         expires_at, previous_hash, event_hash)):
                        return False
                    _aware_timestamp(occurred_at)
                    _aware_timestamp(not_before)
                    _aware_timestamp(expires_at)
                    if _aware_timestamp(expires_at) <= _aware_timestamp(not_before):
                        return False
                    if previous_hash != previous or self._event_hash(event) != event_hash:
                        return False
                    identity = (specialist_id, key_id)
                    if action == "PROVISION":
                        if identity in projection:
                            return False
                        projection[identity] = {
                            "public_key_sha256": public_key_sha256,
                            "not_before": not_before,
                            "expires_at": expires_at,
                            "created_at": occurred_at,
                            "revoked_at": None,
                            "revoked": False,
                        }
                    elif action == "REVOKE":
                        current = projection.get(identity)
                        if (current is None or current["revoked"]
                                or current["public_key_sha256"] != public_key_sha256
                                or current["not_before"] != not_before
                                or current["expires_at"] != expires_at):
                            return False
                        current["revoked"] = True
                        current["revoked_at"] = occurred_at
                    else:
                        return False
                    previous = event_hash

                stored_rows = self._connection.execute(
                    """SELECT specialist_id, key_id, public_key, not_before, expires_at,
                              revoked, created_at, revoked_at
                       FROM asi_ed25519_keys"""
                ).fetchall()
                stored = {}
                for (specialist_id, key_id, public_key, not_before, expires_at,
                     revoked, created_at, revoked_at) in stored_rows:
                    if (not isinstance(specialist_id, str) or not specialist_id.strip()
                            or not isinstance(key_id, str) or not key_id.strip()
                            or not isinstance(public_key, (bytes, bytearray)) or len(public_key) != 32
                            or revoked not in (0, 1)
                            or not isinstance(created_at, str) or not created_at.strip()
                            or (revoked_at is not None and
                                (not isinstance(revoked_at, str) or not revoked_at.strip()))):
                        return False
                    stored[(specialist_id, key_id)] = {
                        "public_key_sha256": hashlib.sha256(bytes(public_key)).hexdigest(),
                        "not_before": not_before,
                        "expires_at": expires_at,
                        "created_at": created_at,
                        "revoked_at": revoked_at,
                        "revoked": bool(revoked),
                    }
                return stored == projection
            except (sqlite3.Error, TypeError, ValueError, KeyError,
                    AttributeError, OverflowError, json.JSONDecodeError):
                return False

    def provision(
        self, specialist_id: str, key_id: str, public_key: bytes,
        not_before: str, expires_at: str, *, actor_id: str,
    ) -> bool:
        _validate_token("specialist_id", specialist_id)
        _validate_token("key_id", key_id)
        if not isinstance(actor_id, str) or not actor_id.strip() or len(actor_id) > 128:
            raise ValueError("actor_id must be non-empty text of at most 128 characters")
        if not isinstance(public_key, bytes) or len(public_key) != 32:
            raise ValueError("Ed25519 public key must be 32 raw bytes")
        start, end = _aware_timestamp(not_before), _aware_timestamp(expires_at)
        if end <= start:
            raise ValueError("key validity window must be ordered")
        if not self._authorized("PROVISION", specialist_id, key_id, actor_id):
            return False
        with self._lock:
            self._connection.execute("BEGIN IMMEDIATE")
            try:
                if not self.verify_audit_chain():
                    raise RuntimeError("key audit chain integrity failure")
                now = self._now()
                self._connection.execute(
                    """INSERT INTO asi_ed25519_keys
                       (specialist_id, key_id, public_key, not_before, expires_at, created_at)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (specialist_id, key_id, public_key, not_before, expires_at, now),
                )
                self._append_event("PROVISION", specialist_id, key_id, actor_id,
                                   now, public_key, not_before, expires_at)
                self._connection.execute("COMMIT")
                return True
            except Exception:
                if self._connection.in_transaction:
                    self._connection.execute("ROLLBACK")
                raise

    def revoke(self, specialist_id: str, key_id: str, *, actor_id: str) -> bool:
        _validate_token("specialist_id", specialist_id)
        _validate_token("key_id", key_id)
        if not isinstance(actor_id, str) or not actor_id.strip() or len(actor_id) > 128:
            raise ValueError("actor_id must be non-empty text of at most 128 characters")
        if not self._authorized("REVOKE", specialist_id, key_id, actor_id):
            return False
        with self._lock:
            self._connection.execute("BEGIN IMMEDIATE")
            try:
                if not self.verify_audit_chain():
                    raise RuntimeError("key audit chain integrity failure")
                row = self._connection.execute(
                    """SELECT public_key, not_before, expires_at, revoked
                       FROM asi_ed25519_keys WHERE specialist_id = ? AND key_id = ?""",
                    (specialist_id, key_id),
                ).fetchone()
                if row is None or row[3]:
                    self._connection.execute("ROLLBACK")
                    return False
                now = self._now()
                self._connection.execute(
                    """UPDATE asi_ed25519_keys SET revoked = 1, revoked_at = ?
                       WHERE specialist_id = ? AND key_id = ?""",
                    (now, specialist_id, key_id),
                )
                self._append_event("REVOKE", specialist_id, key_id, actor_id,
                                   now, bytes(row[0]), row[1], row[2])
                self._connection.execute("COMMIT")
                return True
            except Exception:
                if self._connection.in_transaction:
                    self._connection.execute("ROLLBACK")
                raise

    def load_trusted_keys(self) -> dict[tuple[str, str], Ed25519TrustedKey]:
        with self._lock:
            self._connection.execute("BEGIN")
            try:
                if not self.verify_audit_chain():
                    raise RuntimeError("key audit chain integrity failure")
                rows = self._connection.execute(
                    """SELECT specialist_id, key_id, public_key, not_before, expires_at, revoked
                       FROM asi_ed25519_keys"""
                ).fetchall()
                result = {
                    (specialist_id, key_id): Ed25519TrustedKey(
                        bytes(public_key), not_before, expires_at, bool(revoked),
                    )
                    for specialist_id, key_id, public_key, not_before, expires_at, revoked in rows
                }
                self._connection.execute("COMMIT")
                return result
            except Exception:
                if self._connection.in_transaction:
                    self._connection.execute("ROLLBACK")
                raise

    def close(self) -> None:
        with self._lock:
            self._connection.close()
