"""SQLite-backed user accounts and opaque server-side sessions.

Set ADMIN_USERNAME and ADMIN_PASSWORD before first startup to provision the first
administrator. No default credentials are created.
"""
from __future__ import annotations

import hashlib
import ipaddress
import hmac
import os
import secrets
import sqlite3
import time
from pathlib import Path
from typing import Any

ROLES = {"admin", "trader", "analyst", "viewer"}
DB_PATH = Path(os.getenv("AUTH_DB_PATH", "data/auth.sqlite3"))
def _parse_session_ttl(raw: str) -> int:
    try:
        value = int(raw)
    except (TypeError, ValueError) as exc:
        raise RuntimeError("SESSION_TTL_SECONDS_MUST_BE_AN_INTEGER") from exc
    if not 60 <= value <= 86400:
        raise RuntimeError("SESSION_TTL_SECONDS_OUT_OF_ALLOWED_RANGE")
    return value


SESSION_TTL_SECONDS = _parse_session_ttl(os.getenv("SESSION_TTL_SECONDS", "28800"))


class _ClosingConnection(sqlite3.Connection):
    """Commit/rollback like sqlite3.Connection, then always close on context exit.

    sqlite3.Connection's own context manager never closes the handle, which
    leaks file handles and keeps the database locked on Windows.
    """

    def __exit__(self, exc_type, exc, tb):
        try:
            return super().__exit__(exc_type, exc, tb)
        finally:
            self.close()


def _connect(*, create: bool = False) -> sqlite3.Connection:
    path = Path(DB_PATH).expanduser().resolve()
    if create:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        conn = sqlite3.connect(path, timeout=10, factory=_ClosingConnection)
    else:
        if not path.is_file():
            raise RuntimeError("AUTH_DATABASE_MISSING_OR_UNAVAILABLE")
        conn = sqlite3.connect(
            f"{path.as_uri()}?mode=rw", uri=True, timeout=10, factory=_ClosingConnection
        )
    if os.name == "posix":
        try:
            path.parent.chmod(0o700)
            if path.exists():
                path.chmod(0o600)
        except OSError as exc:
            conn.close()
            raise RuntimeError("AUTH_DATABASE_PERMISSIONS_NOT_SECURE") from exc
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=10000")
    return conn


def _verify_schema(db: sqlite3.Connection) -> None:
    required = {
        "users": {"id", "username", "password_hash", "salt", "role", "active", "created_at"},
        "login_attempts": {"identity_hash", "attempts", "window_started", "blocked_until"},
        "sessions": {"token_hash", "user_id", "csrf_token", "expires_at"},
    }
    try:
        if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise RuntimeError("AUTH_DATABASE_INTEGRITY_FAILED")
        tables = {row[0] for row in db.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()}
        for table, columns in required.items():
            if table not in tables:
                raise RuntimeError("AUTH_DATABASE_SCHEMA_MISSING")
            actual = {row[1] for row in db.execute(f"PRAGMA table_info({table})").fetchall()}
            if not columns.issubset(actual):
                raise RuntimeError("AUTH_DATABASE_SCHEMA_INVALID")
    except sqlite3.Error as exc:
        raise RuntimeError("AUTH_DATABASE_SCHEMA_INVALID") from exc


def init_auth(*, initialize: bool = False) -> None:
    path = Path(DB_PATH).expanduser().resolve()
    if initialize and path.exists():
        raise RuntimeError("AUTH_DATABASE_ALREADY_EXISTS_REFUSING_REINITIALIZE")
    db = _connect(create=initialize)
    try:
        with db:
            if initialize:
                db.execute("""
                    CREATE TABLE users (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                        password_hash TEXT NOT NULL,
                        salt TEXT NOT NULL,
                        role TEXT NOT NULL CHECK(role IN ('admin','trader','analyst','viewer')),
                        active INTEGER NOT NULL DEFAULT 1,
                        created_at INTEGER NOT NULL
                    )
                """)
                db.execute("""
                    CREATE TABLE login_attempts (
                        identity_hash TEXT PRIMARY KEY,
                        attempts INTEGER NOT NULL,
                        window_started INTEGER NOT NULL,
                        blocked_until INTEGER NOT NULL DEFAULT 0
                    )
                """)
                db.execute("""
                    CREATE TABLE sessions (
                        token_hash TEXT PRIMARY KEY,
                        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                        csrf_token TEXT NOT NULL,
                        expires_at INTEGER NOT NULL
                    )
                """)
            else:
                _verify_schema(db)
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA synchronous=FULL")
            db.execute("DELETE FROM sessions WHERE expires_at < ?", (int(time.time()),))
            # Bootstrap only when explicitly configured; never overwrite an existing user.
            username = os.getenv("ADMIN_USERNAME", "").strip()
            password = os.getenv("ADMIN_PASSWORD", "")
            if username and password and not db.execute(
                "SELECT 1 FROM users WHERE username = ?", (username,)
            ).fetchone():
                if len(password) < 14:
                    raise RuntimeError("ADMIN_PASSWORD must contain at least 14 characters.")
                salt = secrets.token_bytes(16)
                digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
                db.execute(
                    "INSERT INTO users(username,password_hash,salt,role,active,created_at) VALUES(?,?,?,?,1,?)",
                    (username, digest.hex(), salt.hex(), "admin", int(time.time())),
                )
    finally:
        db.close()


def _password_digest(password: str, salt_hex: str) -> str:
    return hashlib.scrypt(
        password.encode("utf-8"), salt=bytes.fromhex(salt_hex),
        n=2**14, r=8, p=1
    ).hex()


def authenticate(username: str, password: str) -> dict[str, Any] | None:
    with _connect() as db:
        row = db.execute(
            "SELECT * FROM users WHERE username = ? AND active = 1",
            (username.strip(),),
        ).fetchone()
        if not row:
            # Perform a dummy scrypt to reduce username enumeration timing.
            _password_digest(password, "00112233445566778899aabbccddeeff")
            return None
        candidate = _password_digest(password, row["salt"])
        if not hmac.compare_digest(candidate, row["password_hash"]):
            return None
        return public_user(row)


def public_user(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"], "username": row["username"],
        "role": row["role"], "active": bool(row["active"]),
    }


def create_session(user_id: int) -> tuple[str, str, int]:
    token = secrets.token_urlsafe(32)
    csrf = secrets.token_urlsafe(32)
    expires = int(time.time()) + SESSION_TTL_SECONDS
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    with _connect() as db:
        db.execute(
            "INSERT INTO sessions(token_hash,user_id,csrf_token,expires_at) VALUES(?,?,?,?)",
            (token_hash, user_id, csrf, expires),
        )
    return token, csrf, expires


def get_session(token: str | None) -> tuple[dict[str, Any], str] | None:
    if not token:
        return None
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    with _connect() as db:
        row = db.execute("""
            SELECT u.*, s.csrf_token, s.expires_at
            FROM sessions s JOIN users u ON u.id = s.user_id
            WHERE s.token_hash = ? AND s.expires_at >= ? AND u.active = 1
        """, (token_hash, int(time.time()))).fetchone()
        if not row:
            return None
        return public_user(row), row["csrf_token"]


def revoke_session(token: str | None) -> None:
    if not token:
        return
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    with _connect() as db:
        db.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))


def list_users() -> list[dict[str, Any]]:
    with _connect() as db:
        rows = db.execute(
            "SELECT id,username,role,active FROM users ORDER BY id"
        ).fetchall()
        return [public_user(row) for row in rows]


def add_user(username: str, password: str, role: str) -> dict[str, Any]:
    username = username.strip()
    if not 3 <= len(username) <= 64 or not username.replace("_", "").replace("-", "").isalnum():
        raise ValueError("Username must be 3-64 letters, digits, '_' or '-'.")
    if role not in ROLES or role == "admin":
        raise ValueError("New accounts may be trader, analyst or viewer. Bootstrap admin separately.")
    if len(password) < 14:
        raise ValueError("Password must contain at least 14 characters.")
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    try:
        with _connect() as db:
            cur = db.execute(
                "INSERT INTO users(username,password_hash,salt,role,active,created_at) VALUES(?,?,?,?,1,?)",
                (username, digest.hex(), salt.hex(), role, int(time.time())),
            )
            user_id = cur.lastrowid
    except sqlite3.IntegrityError as exc:
        raise ValueError("Username already exists.") from exc
    return {"id": user_id, "username": username, "role": role, "active": True}


def set_user_active(
    user_id: int, active: bool, actor_user_id: int | None = None
) -> bool:
    """Change account status without allowing self-lockout or last-admin removal."""
    with _connect() as db:
        db.execute("BEGIN IMMEDIATE")
        target = db.execute(
            "SELECT id, role, active FROM users WHERE id = ?", (user_id,)
        ).fetchone()
        if target is None:
            return False
        if not active:
            if actor_user_id is not None and actor_user_id == user_id:
                raise ValueError("Administrators cannot deactivate their own account.")
            if target["role"] == "admin" and target["active"]:
                active_admins = db.execute(
                    "SELECT COUNT(*) FROM users WHERE role = 'admin' AND active = 1"
                ).fetchone()[0]
                if active_admins <= 1:
                    raise ValueError("The last active administrator cannot be deactivated.")
        db.execute("UPDATE users SET active = ? WHERE id = ?", (int(active), user_id))
        if not active:
            db.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
        return True


def login_rate_limit_identities(peer: str, username: str) -> tuple[str, str]:
    """Build source-IP and IP/account-pair throttle keys.

    Avoid a hard global account lockout: it would let an attacker deny service
    to a known username by deliberately exhausting its shared account bucket.
    """
    normalized_peer = str(peer).strip()
    normalized_user = str(username).strip().casefold() or "unknown"
    try:
        address = ipaddress.ip_address(normalized_peer)
        if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
            address = address.ipv4_mapped
        # Aggregate IPv6 privacy-address rotation within the normal /64
        # subscriber prefix; IPv4 remains keyed by its exact address.
        network = ipaddress.ip_network(
            f"{address}/{64 if address.version == 6 else 32}",
            strict=False,
        )
        source_key = str(network)
        pair_peer = str(address)
    except ValueError:
        # Non-IP ASGI peer names are kept distinct and are never taken from
        # untrusted X-Forwarded-For headers.
        source_key = normalized_peer or "unknown"
        pair_peer = source_key
    return (
        f"ip:{source_key}",
        f"pair:{pair_peer}|{normalized_user}",
    )


def login_is_blocked(identity: str, now: int | None = None) -> tuple[bool, int]:
    """Persistent per-identity login throttling; identity is hashed before storage."""
    now = int(time.time()) if now is None else int(now)
    key = hashlib.sha256(identity.encode("utf-8")).hexdigest()
    with _connect() as db:
        row = db.execute(
            "SELECT attempts, window_started, blocked_until FROM login_attempts WHERE identity_hash = ?",
            (key,),
        ).fetchone()
        if row is None:
            return False, 0
        if row["blocked_until"] > now:
            return True, row["blocked_until"] - now
        if now - row["window_started"] >= 300:
            db.execute("DELETE FROM login_attempts WHERE identity_hash = ?", (key,))
        return False, 0


def record_login_failure(identity: str, now: int | None = None) -> None:
    now = int(time.time()) if now is None else int(now)
    key = hashlib.sha256(identity.encode("utf-8")).hexdigest()
    with _connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT attempts, window_started FROM login_attempts WHERE identity_hash = ?",
            (key,),
        ).fetchone()
        if row is None or now - row["window_started"] >= 300:
            attempts = 1
            started = now
        else:
            attempts = row["attempts"] + 1
            started = row["window_started"]
        blocked_until = now + 900 if attempts >= 8 else 0
        db.execute(
            "INSERT INTO login_attempts(identity_hash,attempts,window_started,blocked_until) "
            "VALUES(?,?,?,?) ON CONFLICT(identity_hash) DO UPDATE SET "
            "attempts=excluded.attempts, window_started=excluded.window_started, "
            "blocked_until=excluded.blocked_until",
            (key, attempts, started, blocked_until),
        )


def clear_login_failures(identity: str) -> None:
    key = hashlib.sha256(identity.encode("utf-8")).hexdigest()
    with _connect() as db:
        db.execute("DELETE FROM login_attempts WHERE identity_hash = ?", (key,))
