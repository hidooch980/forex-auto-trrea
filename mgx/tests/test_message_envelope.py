import unittest
import tempfile
from pathlib import Path
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from mgx.contracts.message_envelope import validate_untrusted_envelope
from mgx.contracts.envelope_replay_store import (
    EnvelopeReplayError, PersistentEnvelopeReplayStore,
)


NOW = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
ACCOUNT = "a" * 64
TERMINAL = "terminal-instance-001"


def valid_envelope():
    return {
        "contract_family": "MGX_SHARED_CONTRACTS",
        "contract_version": "1.0",
        "message_id": str(uuid4()),
        "message_type": "MARKET_TELEMETRY",
        "producer": {
            "component": "MT5_EA",
            "instance_id": TERMINAL,
            "software_version": "0.1.0",
        },
        "consumer": {"component": "MGX_CORE"},
        "account_context": {
            "broker_server_id": "broker-server",
            "account_fingerprint": ACCOUNT,
            "account_mode": "DEMO",
        },
        "terminal_context": {"terminal_instance_id": TERMINAL},
        "occurred_at_utc": (NOW - timedelta(seconds=2)).isoformat(),
        "issued_at_utc": NOW.isoformat(),
        "expires_at_utc": (NOW + timedelta(seconds=60)).isoformat(),
        "sequence": 1,
        "correlation_id": str(uuid4()),
        "idempotency_key": "message-key-000001",
        "payload": {"symbol": "EURUSD"},
        "trust": {
            "authentication_status": "UNVERIFIED",
            "integrity_status": "UNVERIFIED",
            "authorization_status": "NOT_AUTHORIZED",
        },
    }


class MessageEnvelopeValidationTests(unittest.TestCase):
    def validate(self, envelope):
        return validate_untrusted_envelope(
            envelope,
            expected_account_fingerprint=ACCOUNT,
            expected_terminal_instance_id=TERMINAL,
            receiver_component="MGX_CORE",
            now=NOW,
        )

    def test_valid_envelope_remains_untrusted(self):
        result = self.validate(valid_envelope())
        self.assertEqual(result["trust"]["authentication_status"], "UNVERIFIED")
        self.assertEqual(result["trust"]["authorization_status"], "NOT_AUTHORIZED")

    def test_rejects_wrong_account_and_terminal(self):
        envelope = valid_envelope()
        envelope["account_context"]["account_fingerprint"] = "b" * 64
        with self.assertRaisesRegex(ValueError, "account identity mismatch"):
            self.validate(envelope)
        envelope = valid_envelope()
        envelope["terminal_context"]["terminal_instance_id"] = "another-terminal"
        with self.assertRaisesRegex(ValueError, "terminal identity mismatch"):
            self.validate(envelope)

    def test_rejects_expired_stale_future_and_excessive_ttl(self):
        envelope = valid_envelope()
        envelope["issued_at_utc"] = (NOW - timedelta(minutes=2)).isoformat()
        envelope["expires_at_utc"] = (NOW - timedelta(minutes=1)).isoformat()
        with self.assertRaisesRegex(ValueError, "expired"):
            self.validate(envelope)
        envelope = valid_envelope()
        envelope["issued_at_utc"] = (NOW - timedelta(seconds=60)).isoformat()
        with self.assertRaisesRegex(ValueError, "stale"):
            validate_untrusted_envelope(
                envelope,
                expected_account_fingerprint=ACCOUNT,
                expected_terminal_instance_id=TERMINAL,
                receiver_component="MGX_CORE",
                now=NOW,
                max_age_seconds=30,
            )
        envelope = valid_envelope()
        envelope["issued_at_utc"] = (NOW + timedelta(minutes=2)).isoformat()
        with self.assertRaisesRegex(ValueError, "future"):
            self.validate(envelope)
        envelope = valid_envelope()
        envelope["expires_at_utc"] = (NOW + timedelta(minutes=10)).isoformat()
        with self.assertRaisesRegex(ValueError, "maximum TTL"):
            self.validate(envelope)

    def test_rejects_execution_message_and_trust_escalation(self):
        envelope = valid_envelope()
        envelope["message_type"] = "EXECUTE_ORDER"
        with self.assertRaisesRegex(ValueError, "message type"):
            self.validate(envelope)
        envelope = valid_envelope()
        envelope["trust"]["authorization_status"] = "AUTHORIZED"
        with self.assertRaisesRegex(ValueError, "trust status"):
            self.validate(envelope)

    def test_persistent_replay_store_rejects_duplicate_and_non_monotonic_sequence(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = PersistentEnvelopeReplayStore(Path(tmp) / "replay.sqlite3")
            first = valid_envelope()
            store.validate_and_record(
                first, expected_account_fingerprint=ACCOUNT,
                expected_terminal_instance_id=TERMINAL,
                receiver_component="MGX_CORE", now=NOW,
            )
            with self.assertRaisesRegex(EnvelopeReplayError, "duplicate"):
                store.validate_and_record(
                    first, expected_account_fingerprint=ACCOUNT,
                    expected_terminal_instance_id=TERMINAL,
                    receiver_component="MGX_CORE", now=NOW,
                )
            older = valid_envelope()
            older["idempotency_key"] = "message-key-000002"
            older["sequence"] = 1
            with self.assertRaisesRegex(EnvelopeReplayError, "non_monotonic"):
                store.validate_and_record(
                    older, expected_account_fingerprint=ACCOUNT,
                    expected_terminal_instance_id=TERMINAL,
                    receiver_component="MGX_CORE", now=NOW,
                )
            self.assertEqual(
                store.last_sequence(
                    receiver_component="MGX_CORE",
                    producer_instance_id=TERMINAL,
                    account_fingerprint=ACCOUNT,
                    terminal_instance_id=TERMINAL,
                ),
                1,
            )

    def test_persistent_replay_state_survives_store_reopen(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "replay.sqlite3"
            first_store = PersistentEnvelopeReplayStore(path)
            first = valid_envelope()
            first_store.validate_and_record(
                first, expected_account_fingerprint=ACCOUNT,
                expected_terminal_instance_id=TERMINAL,
                receiver_component="MGX_CORE", now=NOW,
            )
            reopened = PersistentEnvelopeReplayStore(path)
            second = valid_envelope()
            second["idempotency_key"] = "message-key-000002"
            second["sequence"] = 1
            with self.assertRaisesRegex(EnvelopeReplayError, "non_monotonic"):
                reopened.validate_and_record(
                    second, expected_account_fingerprint=ACCOUNT,
                    expected_terminal_instance_id=TERMINAL,
                    receiver_component="MGX_CORE", now=NOW,
                )
            second["sequence"] = 2
            accepted = reopened.validate_and_record(
                second, expected_account_fingerprint=ACCOUNT,
                expected_terminal_instance_id=TERMINAL,
                receiver_component="MGX_CORE", now=NOW,
            )
            self.assertEqual(accepted["trust"]["authorization_status"], "NOT_AUTHORIZED")

    def test_replay_store_rejects_in_memory_database(self):
        with self.assertRaisesRegex(ValueError, "persistent_file_required"):
            PersistentEnvelopeReplayStore(":memory:")

    def test_rejects_wrong_receiver_and_unknown_fields(self):
        envelope = valid_envelope()
        envelope["consumer"]["component"] = "MGX_MOBILE"
        with self.assertRaisesRegex(ValueError, "different consumer"):
            self.validate(envelope)
        envelope = valid_envelope()
        envelope["unexpected"] = True
        with self.assertRaisesRegex(ValueError, "strict V1 field set"):
            self.validate(envelope)


if __name__ == "__main__":
    unittest.main()
