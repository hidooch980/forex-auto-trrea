from datetime import datetime, timezone
import hashlib
import unittest

from mgx.contracts.mt5_snapshot_attestation import (
    canonical_snapshot_bytes, compute_attestation_mac,
    verify_mt5_snapshot_attestation,
)

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
KEY = bytes(range(32))
DEVICE = "device-local-0001"
EPOCH = "identity-epoch-01"
TERMINAL = "terminal-instance-001"
ACCOUNT = "a" * 64


def snapshot():
    return {
        "contract_version": "1.0", "record_type": "MT5_ACCOUNT_SNAPSHOT",
        "snapshot_id": "11111111-1111-4111-8111-111111111111",
        "sequence": "1", "observed_at_utc": "2026-12-10T12:00:00Z",
        "broker_server_id": "Broker-Demo-01", "terminal_instance_id": TERMINAL,
        "account_fingerprint": ACCOUNT, "account_mode": "DEMO",
        "margin_mode": "HEDGING", "account_currency": "USD",
        "balance": 1000.0, "equity": 1000.0, "free_margin": 1000.0,
        "margin_level_percent": None, "positions_count": 0, "positions": [],
        "data_quality": "UNVERIFIED", "trust_status": "UNVERIFIED",
        "execution_authority": "MGX_CORE_ONLY",
    }


def attestation(payload):
    item = {
        "contract_family": "MGX_MT5_SNAPSHOT_ATTESTATION",
        "contract_version": "1.0", "algorithm": "HMAC-SHA-256",
        "attestation_id": "attestation-0001", "device_id": DEVICE,
        "identity_epoch": EPOCH, "key_id": "key-id-local-0001",
        "terminal_instance_id": TERMINAL, "account_fingerprint": ACCOUNT,
        "sequence": 1, "nonce": "b" * 64,
        "issued_at_utc": NOW.isoformat(), "expires_at_utc": "2026-12-10T12:01:00Z",
        "snapshot_sha256": hashlib.sha256(canonical_snapshot_bytes(payload)).hexdigest(),
        "mac": "0" * 64,
    }
    item["mac"] = compute_attestation_mac(KEY, item)
    return item


class Mt5SnapshotAttestationTests(unittest.TestCase):
    def verify(self, att, snap):
        return verify_mt5_snapshot_attestation(
            att, snap, key_resolver=lambda key_id, device_id, epoch: KEY,
            expected_device_id=DEVICE, expected_identity_epoch=EPOCH,
            expected_terminal_instance_id=TERMINAL,
            expected_account_fingerprint=ACCOUNT, now=NOW,
        )

    def test_valid_mac_does_not_authorize_or_upgrade_snapshot(self):
        snap = snapshot()
        result = self.verify(attestation(snap), snap)
        self.assertEqual(result["verification_status"], "MAC_VERIFIED")
        self.assertEqual(result["authorization_status"], "NOT_AUTHORIZED")
        self.assertFalse(result["execution_allowed"])
        self.assertEqual(result["snapshot_trust_status"], "UNVERIFIED")
        self.assertEqual(snap["trust_status"], "UNVERIFIED")

    def test_tampered_snapshot_is_rejected(self):
        snap = snapshot()
        att = attestation(snap)
        snap["equity"] = 900.0
        with self.assertRaisesRegex(ValueError, "snapshot_digest_mismatch"):
            self.verify(att, snap)

    def test_wrong_device_or_epoch_is_rejected(self):
        snap = snapshot()
        att = attestation(snap)
        att["device_id"] = "other-device-0001"
        with self.assertRaisesRegex(ValueError, "device_identity_mismatch"):
            self.verify(att, snap)
        att = attestation(snap)
        att["identity_epoch"] = "other-epoch-00001"
        with self.assertRaisesRegex(ValueError, "identity_epoch_mismatch"):
            self.verify(att, snap)

    def test_mac_tampering_and_missing_key_fail_closed(self):
        snap = snapshot()
        att = attestation(snap)
        att["mac"] = "f" * 64
        with self.assertRaisesRegex(ValueError, "attestation_mac_invalid"):
            self.verify(att, snap)
        att = attestation(snap)
        with self.assertRaisesRegex(ValueError, "attestation_trust_key_unavailable"):
            verify_mt5_snapshot_attestation(
                att, snap, key_resolver=lambda *args: None,
                expected_device_id=DEVICE, expected_identity_epoch=EPOCH,
                expected_terminal_instance_id=TERMINAL,
                expected_account_fingerprint=ACCOUNT, now=NOW,
            )

    def test_expired_attestation_rejected(self):
        snap = snapshot()
        att = attestation(snap)
        att["issued_at_utc"] = "2026-12-10T11:58:00Z"
        att["expires_at_utc"] = "2026-12-10T11:59:00Z"
        att["mac"] = compute_attestation_mac(KEY, att)
        with self.assertRaisesRegex(ValueError, "attestation_expired_or_stale"):
            self.verify(att, snap)

    def test_naive_verification_clock_and_invalid_freshness_limits_rejected(self):
        snap = snapshot()
        att = attestation(snap)
        with self.assertRaisesRegex(ValueError, "now_must_be_timezone_aware"):
            verify_mt5_snapshot_attestation(
                att, snap, key_resolver=lambda *args: KEY,
                expected_device_id=DEVICE, expected_identity_epoch=EPOCH,
                expected_terminal_instance_id=TERMINAL,
                expected_account_fingerprint=ACCOUNT,
                now=datetime(2026, 12, 10, 12, 0),
            )
        for kwargs in ({"max_ttl_seconds": float("nan")}, {"max_age_seconds": 0},
                       {"max_future_skew_seconds": -1}):
            with self.subTest(kwargs=kwargs):
                with self.assertRaisesRegex(ValueError, "_invalid"):
                    verify_mt5_snapshot_attestation(
                        att, snap, key_resolver=lambda *args: KEY,
                        expected_device_id=DEVICE, expected_identity_epoch=EPOCH,
                        expected_terminal_instance_id=TERMINAL,
                        expected_account_fingerprint=ACCOUNT, now=NOW, **kwargs,
                    )

    def test_unknown_fields_and_short_key_rejected(self):
        snap = snapshot()
        att = attestation(snap)
        att["unexpected"] = True
        with self.assertRaisesRegex(ValueError, "field_set_invalid"):
            self.verify(att, snap)
        with self.assertRaisesRegex(ValueError, "attestation_key"):
            compute_attestation_mac(b"short", attestation(snap))


if __name__ == "__main__":
    unittest.main()
