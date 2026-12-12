import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from asi_core.sqlite_backup import create_encrypted_backup, restore_encrypted_backup


class SQLiteBackupTests(unittest.TestCase):
    def make_database(self, path, value):
        with sqlite3.connect(path) as connection:
            connection.execute("CREATE TABLE sample (id INTEGER PRIMARY KEY, value TEXT NOT NULL)")
            connection.execute("INSERT INTO sample(value) VALUES (?)", (value,))

    def test_encrypted_backup_restores_consistent_database(self):
        with tempfile.TemporaryDirectory() as directory:
            source = str(Path(directory) / "source.db")
            backup = str(Path(directory) / "source.asi-backup")
            target = str(Path(directory) / "restored.db")
            self.make_database(source, "verified-state")
            key = b"K" * 32
            encrypted_size = create_encrypted_backup(source, backup, encryption_key=key)
            self.assertGreater(encrypted_size, 0)
            raw = Path(backup).read_bytes()
            self.assertNotIn(b"verified-state", raw)
            restored_size = restore_encrypted_backup(backup, target, encryption_key=key)
            self.assertGreater(restored_size, 0)
            with sqlite3.connect(target) as connection:
                self.assertEqual(connection.execute("PRAGMA integrity_check").fetchone(), ("ok",))
                self.assertEqual(
                    connection.execute("SELECT value FROM sample").fetchone(),
                    ("verified-state",),
                )

    def test_wrong_key_or_tampered_backup_never_replaces_destination(self):
        with tempfile.TemporaryDirectory() as directory:
            source = str(Path(directory) / "source.db")
            backup = str(Path(directory) / "source.asi-backup")
            target = str(Path(directory) / "target.db")
            self.make_database(source, "source")
            self.make_database(target, "keep-existing")
            key = b"A" * 32
            create_encrypted_backup(source, backup, encryption_key=key)
            with self.assertRaises(ValueError):
                restore_encrypted_backup(backup, target, encryption_key=b"B" * 32)
            with sqlite3.connect(target) as connection:
                self.assertEqual(connection.execute("SELECT value FROM sample").fetchone(),
                                 ("keep-existing",))
            damaged = bytearray(Path(backup).read_bytes())
            damaged[-1] ^= 0x01
            Path(backup).write_bytes(damaged)
            with self.assertRaises(ValueError):
                restore_encrypted_backup(backup, target, encryption_key=key)
            with sqlite3.connect(target) as connection:
                self.assertEqual(connection.execute("SELECT value FROM sample").fetchone(),
                                 ("keep-existing",))

    def test_backup_rejects_weak_key_and_size_limit(self):
        with tempfile.TemporaryDirectory() as directory:
            source = str(Path(directory) / "source.db")
            self.make_database(source, "x" * 100)
            with self.assertRaises(ValueError):
                create_encrypted_backup(source, str(Path(directory) / "backup"), encryption_key=b"short")
            with self.assertRaises(ValueError):
                create_encrypted_backup(
                    source, str(Path(directory) / "backup"),
                    encryption_key=b"C" * 32, max_database_bytes=10,
                )

    def test_restore_refuses_live_sqlite_sidecars(self):
        with tempfile.TemporaryDirectory() as directory:
            source = str(Path(directory) / "source.db")
            backup = str(Path(directory) / "backup")
            target = str(Path(directory) / "target.db")
            self.make_database(source, "x")
            create_encrypted_backup(source, backup, encryption_key=b"D" * 32)
            Path(target + "-wal").write_bytes(b"active")
            with self.assertRaises(RuntimeError):
                restore_encrypted_backup(backup, target, encryption_key=b"D" * 32)


    def test_restore_rejects_oversized_encrypted_file_before_reading(self):
        with tempfile.TemporaryDirectory() as directory:
            backup = Path(directory) / "oversized.backup"
            target = Path(directory) / "target.db"
            backup.write_bytes(b"X" * 256)
            with self.assertRaises(ValueError):
                restore_encrypted_backup(
                    str(backup), str(target), encryption_key=b"E" * 32,
                    max_database_bytes=64,
                )
            self.assertFalse(target.exists())

    def test_restore_rejects_same_backup_and_database_path(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "same.db"
            path.write_bytes(b"not-a-backup")
            with self.assertRaises(ValueError):
                restore_encrypted_backup(
                    str(path), str(path), encryption_key=b"F" * 32,
                )
            self.assertEqual(path.read_bytes(), b"not-a-backup")


if __name__ == "__main__":
    unittest.main()
