"""Durable, single-use challenge lifecycle for the read-only local Gateway handshake.

This is a Core-side persistence primitive, not a pipe server, OS peer validator,
key store, or trading authorization mechanism. The caller must supply OS-derived
peer identity only after independent Windows validation.
"""
from __future__ import annotations

from contextlib import closing
import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import stat
import time
from pathlib import Path
from typing import Callable, Mapping

DOMAIN = b"MGX:LOCAL-GATEWAY:HANDSHAKE:V1\x00"
CAPABILITY = "READ_ONLY_TELEMETRY"
PROTOCOL_VERSION = "1"
MIN_KEY_BYTES = 32
MAX_TTL_SECONDS = 60
_HEX_64 = re.compile(r"^[0-9a-f]{64}$")


class GatewayChallengeError(ValueError):
    """Challenge rejected, expired, replayed, or unavailable."""


def canonical_handshake_bytes(fields: Mapping[str, str]) -> bytes:
    """Encode the fixed V1 transcript using 4-byte big-endian UTF-8 lengths."""
    names = (
        "protocol_version", "session_id", "challenge_id", "device_id", "key_id",
        "identity_epoch", "server_nonce", "client_nonce", "owner_sid",
        "process_image_identity", "terminal_instance_id", "capability",
    )
    if not isinstance(fields, Mapping) or set(fields) != set(names):
        raise GatewayChallengeError("handshake_transcript_fields_invalid")
    output = bytearray(DOMAIN)
    for name in names:
        value = fields[name]
        if not isinstance(value, str) or not value:
            raise GatewayChallengeError("handshake_transcript_value_invalid")
        try:
            encoded = value.encode("utf-8", errors="strict")
        except UnicodeEncodeError as exc:
            raise GatewayChallengeError("handshake_transcript_value_invalid") from exc
        if len(encoded) > 4096:
            raise GatewayChallengeError("handshake_transcript_value_invalid")
        output.extend(len(encoded).to_bytes(4, "big"))
        output.extend(encoded)
    return bytes(output)


def compute_gateway_handshake_mac(key: bytes, fields: Mapping[str, str]) -> str:
    """Return lowercase HMAC-SHA-256 hex for the canonical V1 transcript."""
    if not isinstance(key, bytes) or len(key) < MIN_KEY_BYTES:
        raise GatewayChallengeError("handshake_key_invalid")
    return hmac.new(key, canonical_handshake_bytes(fields), hashlib.sha256).hexdigest()


class PersistentGatewayChallengeStore:
    """Single-host SQLite store; startup invalidation is an explicit lifecycle operation."""

    def __init__(self, db_path: str | Path):
        self.db_path = str(db_path)
        if self.db_path == ":memory:":
            raise ValueError("persistent_file_required_for_gateway_challenges")
        target = Path(self.db_path).expanduser()
        target.parent.mkdir(parents=True, exist_ok=True)
        # Refuse symlinks and non-regular database paths. On POSIX, restrict the
        # database file to its owner; Windows ACL hardening remains a separate gate.
        try:
            target.lstat()
        except FileNotFoundError:
            try:
                descriptor = os.open(
                    str(target), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600
                )
            except FileExistsError:
                # Another initializer won the create race; validate its result below.
                pass
            else:
                os.close(descriptor)
        metadata = target.lstat()
        if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISREG(metadata.st_mode):
            raise GatewayChallengeError("challenge_database_path_not_regular")
        if os.name == "posix":
            os.chmod(target, 0o600)
        with closing(self._connect()) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS mgx_gateway_challenges (
                    challenge_id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    device_id TEXT NOT NULL,
                    identity_epoch TEXT NOT NULL,
                    key_id TEXT NOT NULL,
                    terminal_instance_id TEXT NOT NULL,
                    owner_sid TEXT NOT NULL,
                    process_image_identity TEXT NOT NULL,
                    server_nonce_sha256 TEXT NOT NULL,
                    issued_wall_utc INTEGER NOT NULL,
                    expires_wall_utc INTEGER NOT NULL,
                    expires_monotonic_ns INTEGER NOT NULL,
                    status TEXT NOT NULL CHECK(status IN
                        ('ISSUED','CONSUMED','EXPIRED','REJECTED','INVALIDATED')),
                    outcome_at_utc INTEGER
                );
                CREATE INDEX IF NOT EXISTS idx_mgx_gateway_challenge_session
                    ON mgx_gateway_challenges(session_id, status);
                CREATE UNIQUE INDEX IF NOT EXISTS idx_mgx_gateway_one_issued_per_session
                    ON mgx_gateway_challenges(session_id) WHERE status='ISSUED';
            """)
    def invalidate_pending_challenges_on_startup(self, *, now_wall: int | None = None) -> int:
        """Invalidate prior-process challenges exactly once during Gateway startup.

        The application must call this once per Gateway process, before accepting
        clients. It must not be called when merely constructing another store handle.
        """
        wall = int(time.time()) if now_wall is None else now_wall
        if isinstance(wall, bool) or not isinstance(wall, int) or wall < 0:
            raise GatewayChallengeError("challenge_wall_clock_invalid")
        db = self._connect()
        try:
            db.execute("BEGIN IMMEDIATE")
            changed = db.execute("""
                UPDATE mgx_gateway_challenges
                   SET status='INVALIDATED', outcome_at_utc=?
                 WHERE status='ISSUED'
            """, (wall,))
            count = changed.rowcount
            db.commit()
            return count
        except sqlite3.Error as exc:
            if db.in_transaction:
                db.rollback()
            raise GatewayChallengeError("challenge_store_unavailable_fail_closed") from exc
        finally:
            db.close()

    def _connect(self):
        db = sqlite3.connect(self.db_path, timeout=15, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=15000")
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA synchronous=FULL")
        return db

    @staticmethod
    def _required_text(value, field):
        if not isinstance(value, str) or not value:
            raise GatewayChallengeError(f"{field}_invalid")
        try:
            encoded = value.encode("utf-8", errors="strict")
        except UnicodeEncodeError as exc:
            raise GatewayChallengeError(f"{field}_invalid") from exc
        if len(encoded) > 4096:
            raise GatewayChallengeError(f"{field}_invalid")
        return value

    def issue_challenge(
        self, *, session_id: str, device_id: str, identity_epoch: str,
        key_id: str, terminal_instance_id: str, owner_sid: str,
        process_image_identity: str, ttl_seconds: int = 30,
        now_wall: int | None = None, now_monotonic_ns: int | None = None,
    ) -> dict[str, str | int]:
        values = {
            "session_id": session_id, "device_id": device_id,
            "identity_epoch": identity_epoch, "key_id": key_id,
            "terminal_instance_id": terminal_instance_id, "owner_sid": owner_sid,
            "process_image_identity": process_image_identity,
        }
        for field, value in values.items():
            self._required_text(value, field)
        if isinstance(ttl_seconds, bool) or not isinstance(ttl_seconds, int) or not 1 <= ttl_seconds <= MAX_TTL_SECONDS:
            raise GatewayChallengeError("challenge_ttl_invalid")
        wall = int(time.time()) if now_wall is None else now_wall
        mono = time.monotonic_ns() if now_monotonic_ns is None else now_monotonic_ns
        if isinstance(wall, bool) or not isinstance(wall, int) or wall < 0:
            raise GatewayChallengeError("challenge_wall_clock_invalid")
        if isinstance(mono, bool) or not isinstance(mono, int) or mono < 0:
            raise GatewayChallengeError("challenge_monotonic_clock_invalid")

        challenge_id = secrets.token_hex(16)
        server_nonce = secrets.token_hex(32)
        db = self._connect()
        try:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""
                UPDATE mgx_gateway_challenges
                   SET status='EXPIRED', outcome_at_utc=?
                 WHERE status='ISSUED' AND expires_monotonic_ns<=?
            """, (wall, mono))
            db.execute("""
                INSERT INTO mgx_gateway_challenges(
                    challenge_id,session_id,device_id,identity_epoch,key_id,
                    terminal_instance_id,owner_sid,process_image_identity,
                    server_nonce_sha256,issued_wall_utc,expires_wall_utc,
                    expires_monotonic_ns,status
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?, 'ISSUED')
            """, (
                challenge_id, session_id, device_id, identity_epoch, key_id,
                terminal_instance_id, owner_sid, process_image_identity,
                hashlib.sha256(server_nonce.encode("ascii")).hexdigest(),
                wall, wall + ttl_seconds, mono + ttl_seconds * 1_000_000_000,
            ))
            db.commit()
        except sqlite3.IntegrityError as exc:
            db.rollback()
            if getattr(exc, "sqlite_errorname", None) == "SQLITE_CONSTRAINT_UNIQUE":
                raise GatewayChallengeError("challenge_active_for_session") from exc
            raise GatewayChallengeError("challenge_store_unavailable_fail_closed") from exc
        except sqlite3.Error as exc:
            db.rollback()
            raise GatewayChallengeError("challenge_store_unavailable_fail_closed") from exc
        finally:
            db.close()
        return {
            "challenge_id": challenge_id, "server_nonce": server_nonce,
            "session_id": session_id, "issued_at_utc": wall,
            "expires_at_utc": wall + ttl_seconds, "capability": CAPABILITY,
        }

    def consume_challenge(
        self, *, challenge_id: str, server_nonce: str, client_nonce: str,
        proof: str, session_id: str, device_id: str, key_id: str,
        identity_epoch: str, terminal_instance_id: str, owner_sid: str,
        process_image_identity: str, key_resolver: Callable[[str, str, str], bytes],
        now_wall: int | None = None, now_monotonic_ns: int | None = None,
    ) -> dict[str, object]:
        """Verify and consume exactly once. Invalid proofs consume the challenge too."""
        for field, value in (
            ("challenge_id", challenge_id), ("server_nonce", server_nonce),
            ("client_nonce", client_nonce), ("proof", proof), ("session_id", session_id),
            ("device_id", device_id), ("key_id", key_id),
            ("identity_epoch", identity_epoch), ("terminal_instance_id", terminal_instance_id), ("owner_sid", owner_sid),
            ("process_image_identity", process_image_identity),
        ):
            self._required_text(value, field)
        if not _HEX_64.fullmatch(server_nonce) or not _HEX_64.fullmatch(client_nonce):
            raise GatewayChallengeError("challenge_nonce_invalid")
        if not _HEX_64.fullmatch(proof):
            raise GatewayChallengeError("challenge_proof_invalid")
        wall = int(time.time()) if now_wall is None else now_wall
        mono = time.monotonic_ns() if now_monotonic_ns is None else now_monotonic_ns
        if isinstance(wall, bool) or not isinstance(wall, int) or wall < 0:
            raise GatewayChallengeError("challenge_wall_clock_invalid")
        if isinstance(mono, bool) or not isinstance(mono, int) or mono < 0:
            raise GatewayChallengeError("challenge_monotonic_clock_invalid")

        db = self._connect()
        failure = None
        result = None
        try:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM mgx_gateway_challenges WHERE challenge_id=?",
                (challenge_id,),
            ).fetchone()
            if row is None:
                raise GatewayChallengeError("challenge_unknown_or_replayed")
            if row["status"] != "ISSUED":
                raise GatewayChallengeError("challenge_not_issuable")
            if mono >= int(row["expires_monotonic_ns"]):
                db.execute(
                    "UPDATE mgx_gateway_challenges SET status='EXPIRED', outcome_at_utc=? WHERE challenge_id=?",
                    (wall, challenge_id),
                )
                db.commit()
                raise GatewayChallengeError("challenge_expired")

            binding = (
                ("session_id", session_id), ("device_id", device_id),
                ("key_id", key_id), ("identity_epoch", identity_epoch),
                ("terminal_instance_id", terminal_instance_id),
                ("owner_sid", owner_sid), ("process_image_identity", process_image_identity),
            )
            if any(row[field] != value for field, value in binding):
                failure = "challenge_peer_binding_mismatch"
            elif not hmac.compare_digest(
                row["server_nonce_sha256"],
                hashlib.sha256(server_nonce.encode("ascii")).hexdigest(),
            ):
                failure = "challenge_nonce_mismatch"
            else:
                fields = {
                    "protocol_version": PROTOCOL_VERSION,
                    "session_id": row["session_id"],
                    "challenge_id": row["challenge_id"],
                    "device_id": row["device_id"],
                    "key_id": row["key_id"],
                    "identity_epoch": row["identity_epoch"],
                    "server_nonce": server_nonce,
                    "client_nonce": client_nonce,
                    "owner_sid": row["owner_sid"],
                    "process_image_identity": row["process_image_identity"],
                    "terminal_instance_id": row["terminal_instance_id"],
                    "capability": CAPABILITY,
                }
                try:
                    key = key_resolver(row["key_id"], row["device_id"], row["identity_epoch"])
                    expected = compute_gateway_handshake_mac(key, fields)
                    if not hmac.compare_digest(expected, proof):
                        failure = "challenge_proof_mismatch"
                except Exception:
                    failure = "challenge_key_or_verifier_unavailable"

            if failure is not None:
                db.execute(
                    "UPDATE mgx_gateway_challenges SET status='REJECTED', outcome_at_utc=? WHERE challenge_id=? AND status='ISSUED'",
                    (wall, challenge_id),
                )
                db.commit()
            else:
                updated = db.execute(
                    "UPDATE mgx_gateway_challenges SET status='CONSUMED', outcome_at_utc=? WHERE challenge_id=? AND status='ISSUED'",
                    (wall, challenge_id),
                )
                if updated.rowcount != 1:
                    raise GatewayChallengeError("challenge_atomic_consume_failed")
                db.commit()
                result = {
                    "handshake_status": "ACCEPTED",
                    "capability": CAPABILITY,
                    "authorization_status": "NOT_AUTHORIZED",
                    "execution_allowed": False,
                }
        except GatewayChallengeError:
            if db.in_transaction:
                db.rollback()
            raise
        except sqlite3.Error as exc:
            if db.in_transaction:
                db.rollback()
            raise GatewayChallengeError("challenge_store_unavailable_fail_closed") from exc
        finally:
            db.close()
        if failure is not None:
            raise GatewayChallengeError(failure)
        return result

    def status(self, challenge_id: str) -> str | None:
        with closing(self._connect()) as db:
            row = db.execute(
                "SELECT status FROM mgx_gateway_challenges WHERE challenge_id=?",
                (challenge_id,),
            ).fetchone()
        return None if row is None else str(row["status"])
