"""Authenticated encryption and atomic recovery for SQLite database files.

The caller supplies a 256-bit AES key from an OS/hardware secret store. This
module never stores keys. Restores require the application to be stopped and
all SQLite connections closed. A valid backup is not an external backup plan.
"""
from contextlib import closing
from pathlib import Path
import os
import sqlite3
import tempfile

from cryptography.hazmat.primitives.ciphers.aead import AESGCM


_MAGIC = b"ASIBK1\x00"
_AAD = b"ASI-SQLITE-BACKUP-V1\x00"
_NONCE_BYTES = 12
_DEFAULT_MAX_BYTES = 512 * 1024 * 1024


def _validate_key(key: bytes) -> None:
    if not isinstance(key, bytes) or len(key) != 32:
        raise ValueError("backup encryption key must be exactly 32 bytes")


def _atomic_write(destination: Path, payload: bytes) -> None:
    if destination.is_symlink():
        raise ValueError("refusing to replace a symlink")
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".asi-tmp-", dir=str(destination.parent))
    try:
        if hasattr(os, "fchmod"):
            os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, destination)
        if os.name == "posix":
            directory_fd = os.open(destination.parent, os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
    except Exception:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


def create_encrypted_backup(
    database_path: str,
    backup_path: str,
    *,
    encryption_key: bytes,
    max_database_bytes: int = _DEFAULT_MAX_BYTES,
) -> int:
    """Create a consistent SQLite online backup, then AES-256-GCM encrypt it."""
    _validate_key(encryption_key)
    if (not isinstance(max_database_bytes, int) or isinstance(max_database_bytes, bool)
            or max_database_bytes < 1):
        raise ValueError("max_database_bytes must be a positive integer")
    source = Path(database_path)
    destination = Path(backup_path)
    if source.is_symlink() or not source.is_file():
        raise ValueError("source database must be an existing regular file")
    if source.resolve() == destination.resolve():
        raise ValueError("backup destination must differ from source database")
    fd, snapshot_name = tempfile.mkstemp(prefix="asi-sqlite-snapshot-", suffix=".db")
    os.close(fd)
    try:
        source_uri = source.resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(source_uri, uri=True, timeout=10.0)) as source_db:
            with closing(sqlite3.connect(snapshot_name, timeout=10.0)) as snapshot_db:
                source_db.backup(snapshot_db)
                check = snapshot_db.execute("PRAGMA integrity_check").fetchone()
                if check != ("ok",):
                    raise RuntimeError("source SQLite snapshot failed integrity_check")
        size = os.path.getsize(snapshot_name)
        if size > max_database_bytes:
            raise ValueError("database snapshot exceeds configured size limit")
        with open(snapshot_name, "rb") as stream:
            plaintext = stream.read(max_database_bytes + 1)
        if len(plaintext) != size or len(plaintext) > max_database_bytes:
            raise RuntimeError("snapshot size changed or exceeded configured limit")
        nonce = os.urandom(_NONCE_BYTES)
        ciphertext = AESGCM(encryption_key).encrypt(nonce, plaintext, _AAD)
        _atomic_write(destination, _MAGIC + nonce + ciphertext)
        return len(ciphertext)
    finally:
        try:
            os.unlink(snapshot_name)
        except FileNotFoundError:
            pass


def restore_encrypted_backup(
    backup_path: str,
    database_path: str,
    *,
    encryption_key: bytes,
    max_database_bytes: int = _DEFAULT_MAX_BYTES,
) -> int:
    """Authenticate/decrypt, validate SQLite integrity, then atomically replace."""
    _validate_key(encryption_key)
    if (not isinstance(max_database_bytes, int) or isinstance(max_database_bytes, bool)
            or max_database_bytes < 1):
        raise ValueError("max_database_bytes must be a positive integer")
    backup = Path(backup_path)
    destination = Path(database_path)
    if backup.is_symlink() or not backup.is_file():
        raise ValueError("backup must be an existing regular file")
    if backup.resolve() == destination.resolve():
        raise ValueError("restore source and database destination must differ")
    if destination.is_symlink():
        raise ValueError("refusing to replace a symlink database")
    maximum_encrypted_bytes = len(_MAGIC) + _NONCE_BYTES + max_database_bytes + 16
    if backup.stat().st_size > maximum_encrypted_bytes:
        raise ValueError("encrypted backup exceeds configured size limit")
    if any(Path(str(destination) + suffix).exists() for suffix in ("-wal", "-shm", "-journal")):
        raise RuntimeError("close the database and remove/resolve SQLite sidecars before restore")
    maximum_backup_bytes = max_database_bytes + len(_MAGIC) + _NONCE_BYTES + 16
    if backup.stat().st_size > maximum_backup_bytes:
        raise ValueError("encrypted backup exceeds configured size limit")
    with backup.open("rb") as stream:
        payload = stream.read(maximum_encrypted_bytes + 1)
    if len(payload) > maximum_encrypted_bytes:
        raise ValueError("encrypted backup exceeds configured size limit")
    minimum = len(_MAGIC) + _NONCE_BYTES + 16
    if len(payload) < minimum or not payload.startswith(_MAGIC):
        raise ValueError("invalid or unsupported ASI backup format")
    nonce_start = len(_MAGIC)
    nonce = payload[nonce_start:nonce_start + _NONCE_BYTES]
    ciphertext = payload[nonce_start + _NONCE_BYTES:]
    try:
        plaintext = AESGCM(encryption_key).decrypt(nonce, ciphertext, _AAD)
    except Exception as exc:
        raise ValueError("backup authentication failed; key or backup is invalid") from exc
    if len(plaintext) > max_database_bytes:
        raise ValueError("decrypted database exceeds configured size limit")

    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".asi-restore-", suffix=".db", dir=str(destination.parent))
    try:
        if hasattr(os, "fchmod"):
            os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(plaintext)
            stream.flush()
            os.fsync(stream.fileno())
        restored = sqlite3.connect(temporary)
        try:
            check = restored.execute("PRAGMA integrity_check").fetchone()
            if check != ("ok",):
                raise ValueError("restored SQLite database failed integrity_check")
        finally:
            restored.close()
        os.replace(temporary, destination)
        if os.name == "posix":
            directory_fd = os.open(destination.parent, os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
        return len(plaintext)
    except Exception:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise
