from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import unittest

from mgx.mt5_snapshot_trust_store import load_mt5_snapshot_trust_keyring


class Mt5SnapshotTrustStoreTests(unittest.TestCase):
    def write_keyring(self, directory: str, document: dict) -> Path:
        path = Path(directory) / "trust-keyring.json"
        path.write_text(json.dumps(document), encoding="utf-8")
        if os.name == "posix":
            path.chmod(0o600)
        return path

    def valid_document(self):
        return {
            "schema_version": "1",
            "keys": [{
                "key_id": "key-id-local-0001",
                "device_id": "device-local-0001",
                "identity_epoch": "identity-epoch-01",
                "key_hex": bytes(range(32)).hex(),
            }],
        }

    def test_exact_scope_resolves_and_wrong_scope_does_not(self):
        with tempfile.TemporaryDirectory() as directory:
            path = self.write_keyring(directory, self.valid_document())
            resolver, count = load_mt5_snapshot_trust_keyring(path)
            self.assertEqual(count, 1)
            self.assertEqual(
                resolver("key-id-local-0001", "device-local-0001", "identity-epoch-01"),
                bytes(range(32)),
            )
            self.assertIsNone(resolver("key-id-local-0001", "other-device-0001", "identity-epoch-01"))
            self.assertIsNone(resolver("key-id-local-0001", "device-local-0001", "other-epoch-0001"))

    @unittest.skipUnless(os.name == "posix", "POSIX mode bits are not portable to Windows ACLs")
    def test_group_or_world_readable_keyring_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = self.write_keyring(directory, self.valid_document())
            path.chmod(0o644)
            with self.assertRaisesRegex(ValueError, "permissions_too_open"):
                load_mt5_snapshot_trust_keyring(path)

    def test_symlink_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            target = self.write_keyring(directory, self.valid_document())
            link = Path(directory) / "linked-keyring.json"
            link.symlink_to(target)
            with self.assertRaisesRegex(ValueError, "must_not_be_symlink"):
                load_mt5_snapshot_trust_keyring(link)

    def test_duplicate_scope_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            document = self.valid_document()
            document["keys"].append(dict(document["keys"][0]))
            path = self.write_keyring(directory, document)
            with self.assertRaisesRegex(ValueError, "duplicate_scope"):
                load_mt5_snapshot_trust_keyring(path)

    def test_short_or_malformed_key_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            document = self.valid_document()
            document["keys"][0]["key_hex"] = "ab" * 31
            path = self.write_keyring(directory, document)
            with self.assertRaisesRegex(ValueError, "key_hex_invalid"):
                load_mt5_snapshot_trust_keyring(path)

    def test_duplicate_json_object_keys_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "trust-keyring.json"
            path.write_text(
                '{"schema_version":"1","schema_version":"1","keys":[]}',
                encoding="utf-8",
            )
            if os.name == "posix":
                path.chmod(0o600)
            with self.assertRaisesRegex(ValueError, "json_invalid"):
                load_mt5_snapshot_trust_keyring(path)

    def test_unknown_fields_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            document = self.valid_document()
            document["keys"][0]["comment"] = "not accepted"
            path = self.write_keyring(directory, document)
            with self.assertRaisesRegex(ValueError, "entry_fields_invalid"):
                load_mt5_snapshot_trust_keyring(path)


if __name__ == "__main__":
    unittest.main()
