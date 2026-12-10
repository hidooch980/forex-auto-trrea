import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from mgx.contracts.envelope_replay_store import (
    EnvelopeReplayError, PersistentEnvelopeReplayStore,
)
from mgx.contracts.mt5_snapshot_attestation import (
    canonical_snapshot_bytes, compute_attestation_mac,
)

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
KEY = bytes(range(32))


def make_snapshot(account="a" * 64):
    return {
        "terminal_instance_id": "terminal-instance-001",
        "account_fingerprint": account,
        "sequence": "1",
        "trust_status": "UNVERIFIED",
        "execution_authority": "MGX_CORE_ONLY",
    }


def make_pair(sequence=1, *, nonce=None, attestation_id=None, account="a" * 64):
    snap = make_snapshot(account)
    snap["sequence"] = str(sequence)
    att = {
        "contract_family": "MGX_MT5_SNAPSHOT_ATTESTATION",
        "contract_version": "1.0", "algorithm": "HMAC-SHA-256",
        "attestation_id": attestation_id or f"attestation-{sequence:04d}",
        "device_id": "device-local-0001", "identity_epoch": "identity-epoch-01",
        "key_id": "key-id-local-0001", "terminal_instance_id": snap["terminal_instance_id"],
        "account_fingerprint": account, "sequence": sequence,
        "nonce": nonce or f"{sequence:064x}",
        "issued_at_utc": NOW.isoformat(), "expires_at_utc": "2026-12-10T12:01:00Z",
        "snapshot_sha256": __import__("hashlib").sha256(canonical_snapshot_bytes(snap)).hexdigest(),
        "mac": "0" * 64,
    }
    att["mac"] = compute_attestation_mac(KEY, att)
    return att, snap


class Mt5AttestationReplayStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "mgx-replay.sqlite3"
        self.store = PersistentEnvelopeReplayStore(self.path)

    def tearDown(self):
        self.temp.cleanup()

    def record(self, att, snap):
        return self.store.record_verified_mt5_attestation(
            att, snap, key_resolver=lambda key_id, device_id, epoch: KEY,
            expected_device_id=att["device_id"],
            expected_identity_epoch=att["identity_epoch"],
            expected_terminal_instance_id=att["terminal_instance_id"],
            expected_account_fingerprint=att["account_fingerprint"], now=NOW,
        )

    def test_records_and_persists_sequence_across_store_restart(self):
        att, snap = make_pair()
        result = self.record(att, snap)
        self.assertEqual(result["replay_status"], "RECORDED")
        self.assertFalse(result["execution_allowed"])
        reopened = PersistentEnvelopeReplayStore(self.path)
        self.assertEqual(reopened.last_mt5_attestation_sequence(
            device_id=att["device_id"], identity_epoch=att["identity_epoch"],
            terminal_instance_id=att["terminal_instance_id"],
            account_fingerprint=att["account_fingerprint"]), 1)

    def test_duplicate_attestation_and_nonce_are_rejected(self):
        att, snap = make_pair()
        self.record(att, snap)
        with self.assertRaisesRegex(EnvelopeReplayError, "duplicate_mt5"):
            self.record(att, snap)
        nonce_reuse, snap2 = make_pair(sequence=2, nonce=att["nonce"])
        with self.assertRaisesRegex(EnvelopeReplayError, "duplicate_mt5"):
            self.record(nonce_reuse, snap2)

    def test_non_monotonic_sequence_is_rejected(self):
        first, snap = make_pair(sequence=2)
        self.record(first, snap)
        stale, snap2 = make_pair(sequence=1)
        with self.assertRaisesRegex(EnvelopeReplayError, "sequence_replay"):
            self.record(stale, snap2)

    def test_bad_mac_and_snapshot_binding_fail_closed(self):
        att, snap = make_pair()
        att["mac"] = "f" * 64
        with self.assertRaisesRegex(EnvelopeReplayError, "verification_failed"):
            self.record(att, snap)
        att, snap = make_pair()
        snap["equity"] = 900
        with self.assertRaisesRegex(EnvelopeReplayError, "verification_failed"):
            self.record(att, snap)

    def test_independent_account_scope_has_independent_sequence(self):
        first, snap = make_pair(sequence=3)
        self.record(first, snap)
        other, other_snapshot = make_pair(sequence=1, account="d" * 64)
        self.assertEqual(self.record(other, other_snapshot)["replay_status"], "RECORDED")


if __name__ == "__main__":
    unittest.main()
