"""Durable local duplicate/sequence guard for structurally valid untrusted MGX envelopes.

This SQLite ledger provides process-restart persistence and atomic local replay
checks. It is NOT cryptographic authentication, tamper-proof storage, distributed
consensus, or authorization. A successful record remains UNVERIFIED.
"""
from __future__ import annotations

from contextlib import closing
from pathlib import Path
import sqlite3
import time
from typing import Any, Mapping

from mgx.contracts.message_envelope import validate_untrusted_envelope


class EnvelopeReplayError(ValueError):
    """Envelope duplicate, replay, or persistent replay-ledger failure."""


class PersistentEnvelopeReplayStore:
    """Single-host SQLite ledger for consumed message IDs, idempotency keys and sequences."""

    def __init__(self, db_path: str | Path):
        self.db_path = str(db_path)
        if self.db_path == ":memory:":
            raise ValueError("persistent_file_required_for_replay_protection")
        target = Path(self.db_path).expanduser()
        target.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS mgx_envelope_consumed (
                    message_id TEXT PRIMARY KEY,
                    idempotency_key TEXT NOT NULL UNIQUE,
                    consumer_component TEXT NOT NULL,
                    consumer_instance_id TEXT NOT NULL DEFAULT '',
                    producer_component TEXT NOT NULL,
                    producer_instance_id TEXT NOT NULL,
                    account_fingerprint TEXT NOT NULL,
                    terminal_instance_id TEXT NOT NULL,
                    sequence INTEGER NOT NULL CHECK(sequence > 0),
                    issued_at_utc TEXT NOT NULL,
                    recorded_at_utc INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS mgx_envelope_sequence (
                    consumer_component TEXT NOT NULL,
                    consumer_instance_id TEXT NOT NULL DEFAULT '',
                    producer_component TEXT NOT NULL,
                    producer_instance_id TEXT NOT NULL,
                    account_fingerprint TEXT NOT NULL,
                    terminal_instance_id TEXT NOT NULL,
                    last_sequence INTEGER NOT NULL CHECK(last_sequence > 0),
                    updated_at_utc INTEGER NOT NULL,
                    PRIMARY KEY (
                        consumer_component, consumer_instance_id, producer_component,
                        producer_instance_id, account_fingerprint, terminal_instance_id
                    )
                );
                CREATE INDEX IF NOT EXISTS idx_mgx_envelope_consumed_scope
                    ON mgx_envelope_consumed(
                        consumer_component, producer_instance_id,
                        account_fingerprint, terminal_instance_id
                    );
            """)

    def _connect(self):
        db = sqlite3.connect(self.db_path, timeout=15, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=15000")
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA synchronous=FULL")
        return db

    def validate_and_record(
        self,
        envelope: Mapping[str, Any],
        *,
        expected_account_fingerprint: str,
        expected_terminal_instance_id: str,
        receiver_component: str,
        now=None,
        max_ttl_seconds: float = 300.0,
        max_age_seconds: float = 900.0,
        max_future_skew_seconds: float = 30.0,
    ) -> dict[str, Any]:
        """Validate then atomically persist one envelope; never elevates trust."""
        validated = validate_untrusted_envelope(
            envelope,
            expected_account_fingerprint=expected_account_fingerprint,
            expected_terminal_instance_id=expected_terminal_instance_id,
            receiver_component=receiver_component,
            now=now,
            max_ttl_seconds=max_ttl_seconds,
            max_age_seconds=max_age_seconds,
            max_future_skew_seconds=max_future_skew_seconds,
        )
        producer = validated["producer"]
        consumer = validated["consumer"]
        account = validated["account_context"]
        terminal = validated["terminal_context"]
        fingerprint = account["account_fingerprint"].casefold()
        stamp = int(time.time()) if now is None else int(now.timestamp())
        if stamp < 0:
            raise EnvelopeReplayError("invalid_replay_record_timestamp")

        db = self._connect()
        try:
            db.execute("BEGIN IMMEDIATE")
            duplicate = db.execute(
                "SELECT 1 FROM mgx_envelope_consumed WHERE message_id=? OR idempotency_key=?",
                (validated["message_id"], validated["idempotency_key"]),
            ).fetchone()
            if duplicate:
                raise EnvelopeReplayError("duplicate_message_or_idempotency_key")

            scope = (
                consumer["component"], consumer.get("instance_id", ""),
                producer["component"], producer["instance_id"], fingerprint,
                terminal["terminal_instance_id"],
            )
            state = db.execute(
                """SELECT last_sequence FROM mgx_envelope_sequence
                   WHERE consumer_component=? AND consumer_instance_id=?
                     AND producer_component=? AND producer_instance_id=?
                     AND account_fingerprint=? AND terminal_instance_id=?""",
                scope,
            ).fetchone()
            if state is not None and validated["sequence"] <= state["last_sequence"]:
                raise EnvelopeReplayError("replayed_or_non_monotonic_sequence")

            db.execute(
                """INSERT INTO mgx_envelope_consumed(
                    message_id,idempotency_key,consumer_component,consumer_instance_id,
                    producer_component,producer_instance_id,account_fingerprint,
                    terminal_instance_id,sequence,issued_at_utc,recorded_at_utc
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    validated["message_id"], validated["idempotency_key"],
                    consumer["component"], consumer.get("instance_id", ""),
                    producer["component"], producer["instance_id"], fingerprint,
                    terminal["terminal_instance_id"], validated["sequence"],
                    validated["issued_at_utc"], stamp,
                ),
            )
            db.execute(
                """INSERT INTO mgx_envelope_sequence(
                    consumer_component,consumer_instance_id,producer_component,
                    producer_instance_id,account_fingerprint,terminal_instance_id,
                    last_sequence,updated_at_utc
                ) VALUES(?,?,?,?,?,?,?,?)
                ON CONFLICT(consumer_component,consumer_instance_id,producer_component,producer_instance_id,account_fingerprint,terminal_instance_id)
                DO UPDATE SET last_sequence=excluded.last_sequence,
                              updated_at_utc=excluded.updated_at_utc""",
                (*scope, validated["sequence"], stamp),
            )
            db.commit()
        except EnvelopeReplayError:
            db.rollback()
            raise
        except sqlite3.IntegrityError as exc:
            db.rollback()
            raise EnvelopeReplayError("duplicate_or_conflicting_envelope") from exc
        except sqlite3.Error as exc:
            db.rollback()
            raise EnvelopeReplayError("replay_ledger_unavailable_fail_closed") from exc
        finally:
            db.close()
        return dict(validated)

    def last_sequence(
        self, *, receiver_component: str, producer_instance_id: str,
        account_fingerprint: str, terminal_instance_id: str,
        producer_component: str = "MT5_EA", consumer_instance_id: str = "",
    ) -> int | None:
        with closing(self._connect()) as db:
            row = db.execute(
                """SELECT last_sequence FROM mgx_envelope_sequence
                   WHERE consumer_component=? AND consumer_instance_id=?
                     AND producer_component=? AND producer_instance_id=?
                     AND account_fingerprint=? AND terminal_instance_id=?""",
                (
                    receiver_component, consumer_instance_id, producer_component,
                    producer_instance_id, account_fingerprint.casefold(),
                    terminal_instance_id,
                ),
            ).fetchone()
        return None if row is None else int(row["last_sequence"])
