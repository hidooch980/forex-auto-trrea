"""SQLite-backed atomic nonce reservation for durable replay detection.

The database path is supplied by the caller. This module does not create remote
services, store authentication secrets, or define retention/deletion policy.
"""
import sqlite3
from threading import Lock


class SQLiteNonceStore:
    """Atomically reserve (specialist, key, nonce) tuples in a local SQLite DB."""

    def __init__(self, database_path: str) -> None:
        if not isinstance(database_path, str) or not database_path.strip():
            raise ValueError("database_path must be a non-empty path")
        self._lock = Lock()
        self._connection = sqlite3.connect(
            database_path, timeout=5.0, isolation_level=None,
            check_same_thread=False,
        )
        # SQLite reports an empty main filename for memory/temporary stores.
        # Inspect the open database, not the caller's spelling of its path.
        self._is_file_backed = any(
            name == "main" and bool(filename)
            for _, name, filename in self._connection.execute("PRAGMA database_list")
        )
        self._connection.execute("PRAGMA busy_timeout = 5000")
        self._connection.execute(
            """CREATE TABLE IF NOT EXISTS asi_nonce_reservations (
                specialist_id TEXT NOT NULL,
                key_id TEXT NOT NULL,
                nonce TEXT NOT NULL,
                reserved_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (specialist_id, key_id, nonce)
            )"""
        )

    @property
    def is_file_backed(self) -> bool:
        """Whether the main database is file-backed, not an in-memory store."""
        return self._is_file_backed

    def reserve(self, specialist_id: str, key_id: str, nonce: str) -> bool:
        """Return False for replay; raise sqlite3.Error if durability is unavailable."""
        if any(not isinstance(value, str) or not value.strip()
               for value in (specialist_id, key_id, nonce)):
            raise ValueError("nonce reservation fields must be non-empty strings")
        with self._lock:
            cursor = self._connection.execute(
                """INSERT INTO asi_nonce_reservations
                   (specialist_id, key_id, nonce) VALUES (?, ?, ?)
                   ON CONFLICT(specialist_id, key_id, nonce) DO NOTHING""",
                (specialist_id, key_id, nonce),
            )
            return cursor.rowcount == 1

    def close(self) -> None:
        with self._lock:
            self._connection.close()
