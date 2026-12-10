import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from mgx.contracts.envelope_replay_store import (
    EnvelopeReplayError, PersistentEnvelopeReplayStore,
)

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)


def make_attestation(sequence=1, *, nonce=None, attestation_id=None):
    return {
        "contract_family": "MGX_MT5_SNAPSHOT_ATTESTATION",
        "contract_version": "1.0",
        "algorithm": "HMAC-SHA-256",
        "attestation_id": attestation_id or f"attestation-{sequence:04d}",
        "device_id": "device-local-0001",
        "identity_epoch": "identity-epoch-01",
        "key_id": "key-id-local-0001",
        "terminal_instance_id": "terminal-instance-001",
        "account_fingerprint": "a" * 64,
        "sequence": sequence,
        "nonce": nonce or f"{sequence:064x}",
        "issued_at_utc": "2026-12-10T12:00:00Z",
        "expires_at_utc": "2026-12-10T12:01:00Z",
        "snapshot_sha256": "b" * 64,
        "mac": "c" * 64,
    }


def verified(att):
    return {
        "verification_status": "MAC_VERIFIED",
        "authorization_status": "NOT_AUTHORIZED",
        "execution_allowed": False,
        "attestation_id": att["attestation_id"],
        "device_id": att["device_id"],
        "identity_epoch": att["identity_epoch"],
        "key_id": att["key_id"],
        "terminal_instance_id": att["terminal_instance_id"],
        "account_fingerprint": att["account_fingerprint"],
        "sequence": att["sequence"],
        "snapshot_sha256": att["snapshot_sha256"],
    }


class Mt5AttestationReplayStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "mgx-replay.sqlite3"
        self.store = PersistentEnvelopeReplayStore(self.path)

    def tearDown(self):
        self.temp.cleanup()

    def record(self, att):
        return self.store.record_verified_mt5_attestation(att, verified(att), now=NOW)

    def test_records_and_persists_sequence_across_store_restart(self):
        att = make_attestation()
        result = self.record(att)
        self.assertEqual(result["replay_status"], "RECORDED")
        self.assertFalse(result["execution_allowed"])
        reopened = PersistentEnvelopeReplayStore(self.path)
        self.assertEqual(reopened.last_mt5_attestation_sequence(
            device_id=att["device_id"], identity_epoch=att["identity_epoch"],
            terminal_instance_id=att["terminal_instance_id"],
            account_fingerprint=att["account_fingerprint"]), 1)

    def test_duplicate_attestation_and_nonce_are_rejected(self):
        att = make_attestation()
        self.record(att)
        with self.assertRaisesRegex(EnvelopeReplayError, "duplicate_mt5"):
            self.record(att)
        nonce_reuse = make_attestation(sequence=2, nonce=att["nonce"])
        with self.assertRaisesRegex(EnvelopeReplayError, "duplicate_mt5"):
            self.record(nonce_reuse)

    def test_non_monotonic_sequence_is_rejected(self):
        first = make_attestation(sequence=2)
        self.record(first)
        stale = make_attestation(sequence=1)
        with self.assertRaisesRegex(EnvelopeReplayError, "sequence_replay"):
            self.record(stale)

    def test_unverified_or_mismatched_result_is_rejected(self):
        att = make_attestation()
        bad = verified(att)
        bad["execution_allowed"] = True
        with self.assertRaisesRegex(EnvelopeReplayError, "not_verified"):
            self.store.record_verified_mt5_attestation(att, bad, now=NOW)

    def test_independent_account_scope_has_independent_sequence(self):
        one = make_attestation(sequence=3)
        self.record(one)
        other = make_attestation(sequence=1, attestation_id="attestation-other-account")
        other["account_fingerprint"] = "d" * 64
        proof = verified(other)
        self.assertEqual(self.store.record_verified_mt5_attestation(
            other, proof, now=NOW)["replay_status"], "RECORDED")


if __name__ == "__main__":
    unittest.main()
