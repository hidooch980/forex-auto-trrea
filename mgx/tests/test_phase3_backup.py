import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path

from mgx.phase3_backup import (
    Phase3BackupError,
    create_verified_backup,
    restore_verified_backup,
    verify_backup,
)
from mgx.phase3_runtime import Phase3Journal


class Phase3BackupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.live_path = self.root / "live.sqlite3"
        self.journal = Phase3Journal.create_new(self.live_path)
        self.journal.append(
            event_id="backup-event-1",
            event_type="research_artifact",
            subject_id="EURUSD:H1",
            actor_ref="local-test",
            recorded_at_utc="2026-12-04T10:00:00Z",
            idempotency_key="backup-idem-1",
            payload={"source_ids": ["feed-a"], "claims": ["offline"], "limitations": ["fixture"]},
        )

    def tearDown(self):
        self.temp.cleanup()

    def test_backup_verify_and_restore_to_new_path(self):
        backup_path = self.root / "backups" / "phase3.sqlite3"
        report = create_verified_backup(self.journal, backup_path)
        self.assertTrue(report.chain_valid)
        self.assertEqual(report.event_count, 1)
        self.assertEqual(report.head_hash, self.journal.head_hash)

        verified = verify_backup(backup_path)
        self.assertEqual(verified.head_hash, report.head_hash)

        restored_path = self.root / "recovery" / "restored.sqlite3"
        restored = restore_verified_backup(backup_path, restored_path)
        reopened = Phase3Journal(restored_path)
        self.assertEqual(restored.event_count, 1)
        self.assertEqual(reopened.count, 1)
        self.assertEqual(reopened.head_hash, self.journal.head_hash)
        self.assertTrue(reopened.verify())

    def test_tampered_backup_is_rejected(self):
        backup_path = self.root / "backup.sqlite3"
        create_verified_backup(self.journal, backup_path)
        tampered_path = self.root / "tampered.sqlite3"
        shutil.copyfile(backup_path, tampered_path)
        conn = sqlite3.connect(tampered_path)
        try:
            conn.execute("DROP TRIGGER mgx_events_no_update")
            conn.execute("UPDATE mgx_events SET payload_json=? WHERE sequence=1",
                         ('{"tampered":true}',))
            conn.commit()
        finally:
            conn.close()
        with self.assertRaises(Phase3BackupError):
            verify_backup(tampered_path)

    def test_backup_and_restore_refuse_overwrite(self):
        backup_path = self.root / "backup.sqlite3"
        create_verified_backup(self.journal, backup_path)
        with self.assertRaises(Phase3BackupError):
            create_verified_backup(self.journal, backup_path)
        target = self.root / "existing.sqlite3"
        target.write_bytes(b"keep-existing")
        with self.assertRaises(Phase3BackupError):
            restore_verified_backup(backup_path, target)
        self.assertEqual(target.read_bytes(), b"keep-existing")

    def test_backup_destination_cannot_be_live_journal(self):
        with self.assertRaises(Phase3BackupError):
            create_verified_backup(self.journal, self.live_path)


if __name__ == "__main__":
    unittest.main()
