from __future__ import annotations

from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from uuid import uuid4

from mgx.contracts.mt5_snapshot_attestation import canonical_snapshot_bytes, compute_attestation_mac
from mgx.import_mt5_account_snapshots import main
from mgx.phase3_runtime import Phase3Journal


class Mt5SnapshotImportCliTests(unittest.TestCase):
    def test_attested_cli_import_uses_external_keyring_and_stays_unverified(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            snapshot = {
                "contract_version": "1.0", "record_type": "MT5_ACCOUNT_SNAPSHOT",
                "snapshot_id": str(uuid4()), "sequence": "1",
                "observed_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
                "broker_server_id": "Broker-Demo-01", "terminal_instance_id": "terminal-12345678",
                "account_fingerprint": "a" * 64, "account_mode": "DEMO",
                "margin_mode": "HEDGING", "account_currency": "USD",
                "balance": 1000.0, "equity": 1010.0, "free_margin": 900.0,
                "margin_level_percent": 500.0, "positions_count": 0, "positions": [],
                "data_quality": "VALID", "trust_status": "UNVERIFIED",
                "execution_authority": "MGX_CORE_ONLY",
            }
            key = bytes(range(32))
            now = datetime.now(timezone.utc).replace(microsecond=0)
            attestation = {
                "contract_family": "MGX_MT5_SNAPSHOT_ATTESTATION",
                "contract_version": "1.0", "algorithm": "HMAC-SHA-256",
                "attestation_id": "attestation-cli-0001", "device_id": "device-local-0001",
                "identity_epoch": "identity-epoch-01", "key_id": "key-id-local-0001",
                "terminal_instance_id": snapshot["terminal_instance_id"],
                "account_fingerprint": snapshot["account_fingerprint"],
                "sequence": 1, "nonce": "c" * 64,
                "issued_at_utc": now.isoformat(),
                "expires_at_utc": (now + timedelta(seconds=60)).isoformat(),
                "snapshot_sha256": hashlib.sha256(canonical_snapshot_bytes(snapshot)).hexdigest(),
                "mac": "0" * 64,
            }
            attestation["mac"] = compute_attestation_mac(key, attestation)

            snapshot_path = root / "snapshots.jsonl"
            snapshot_path.write_text(json.dumps(snapshot) + "\n", encoding="utf-8")
            attestation_path = root / "attestations.json"
            attestation_path.write_text(
                json.dumps({snapshot["snapshot_id"]: attestation}), encoding="utf-8"
            )
            keyring_path = root / "trust-keyring.json"
            keyring_path.write_text(json.dumps({
                "schema_version": "1",
                "keys": [{
                    "key_id": "key-id-local-0001", "device_id": "device-local-0001",
                    "identity_epoch": "identity-epoch-01", "key_hex": key.hex(),
                }],
            }), encoding="utf-8")
            if os.name == "posix":
                keyring_path.chmod(0o600)
            journal_path = root / "mgx.sqlite3"
            Phase3Journal.create_new(journal_path)

            output = io.StringIO()
            with redirect_stdout(output):
                exit_code = main([
                    "--jsonl", str(snapshot_path),
                    "--journal", str(journal_path),
                    "--core-instance-id", "mgx-core-12345678",
                    "--attestations-json", str(attestation_path),
                    "--trust-keyring-json", str(keyring_path),
                    "--expected-device-id", "device-local-0001",
                    "--expected-identity-epoch", "identity-epoch-01",
                ])

            self.assertEqual(exit_code, 0)
            journal = Phase3Journal(journal_path)
            events = journal.list_events(limit=10)
            self.assertEqual([event.event_type for event in events], [
                "security_event", "account_twin_snapshot"
            ])
            self.assertEqual(events[1].payload["effective_trust_status"], "UNVERIFIED")
            self.assertFalse(events[1].payload["attestation"]["execution_allowed"])
            self.assertTrue(journal.verify())

    def test_partial_attestation_cli_configuration_is_rejected(self):
        with self.assertRaises(SystemExit) as raised:
            main([
                "--jsonl", "snapshots.jsonl", "--journal", "journal.sqlite3",
                "--core-instance-id", "mgx-core-12345678",
                "--attestations-json", "attestations.json",
            ])
        self.assertEqual(raised.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
