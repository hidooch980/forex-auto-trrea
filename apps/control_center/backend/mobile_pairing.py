"""Mobile companion QR pairing: one-time codes and revocable read-only tokens.

Security model (see docs/MGX_MOBILE_QR_PAIRING_DESIGN.md):
- A pairing session is created only by an authenticated Control Center admin.
- The QR carries a versioned `mgx://pair` URI with a 128-bit one-time code,
  the gateway host/port, the pinned TLS certificate SHA-256 and an expiry. It
  never carries a password, API key, session cookie or long-lived token.
- Only SHA-256 hashes of pairing codes and device tokens are stored.
- Codes expire after a short TTL (default 120 s) and can be redeemed once.
- Failed redemptions are throttled per source address and globally.
- Issued device tokens carry the single scope `mobile:read`; they are bound to
  the phone's public-key fingerprint, expire, and can be revoked by the owner.
- Nothing in this module can change an execution lock, trade or unpause.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import sqlite3
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from . import auth

MOBILE_READ_SCOPE = "mobile:read"
PAIRING_URI_VERSION = "1"
PAIRING_URI_PREFIX = "mgx://pair?"
PAIRING_URI_KEYS = ("v", "host", "port", "fp", "code", "dev", "exp")
MAX_ACTIVE_DEVICES = 5
REDEEM_WINDOW_SECONDS = 300
REDEEM_BLOCK_SECONDS = 900
REDEEM_MAX_FAILURES_PER_SOURCE = 5
REDEEM_MAX_FAILURES_GLOBAL = 20
_GLOBAL_IDENTITY = "global:mobile-pairing"
_HOSTNAME_RE = re.compile(r"^(?=.{1,253}$)(?!-)[A-Za-z0-9-]{1,63}(?<!-)(.(?!-)[A-Za-z0-9-]{1,63}(?<!-))*$")
_FINGERPRINT_RE = re.compile(r"^[0-9a-f]{64}$")
_CODE_RE = re.compile(r"^[A-Z2-7]{26}$")


class PairingError(ValueError):
    """Raised with a stable machine-readable reason; never contains secrets."""


class PairingNotConfigured(PairingError):
    pass


class PairingRateLimited(PairingError):
    def __init__(self, retry_after: int):
        super().__init__("mobile_pairing_rate_limited")
        self.retry_after = int(retry_after)


def _bounded_int_env(name: str, default: int, low: int, high: int) -> int:
    raw = os.getenv(name, str(default))
    try:
        value = int(raw)
    except (TypeError, ValueError) as exc:
        raise RuntimeError(f"{name}_MUST_BE_AN_INTEGER") from exc
    if not low <= value <= high:
        raise RuntimeError(f"{name}_OUT_OF_ALLOWED_RANGE")
    return value


def pairing_ttl_seconds() -> int:
    return _bounded_int_env("MGX_MOBILE_PAIRING_TTL_SECONDS", 120, 30, 300)


def token_ttl_seconds() -> int:
    return _bounded_int_env("MGX_MOBILE_TOKEN_TTL_SECONDS", 30 * 86400, 3600, 90 * 86400)


def db_path() -> Path:
    configured = os.getenv("MOBILE_PAIRING_DB_PATH", "").strip()
    if configured:
        return Path(configured).expanduser().resolve()
    return (Path(auth.DB_PATH).expanduser().resolve().parent / "mobile_pairing.sqlite3")


_SCHEMA = (
    """CREATE TABLE IF NOT EXISTS meta (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS pairing_sessions (
        session_id TEXT PRIMARY KEY,
        code_hash TEXT NOT NULL UNIQUE,
        created_by INTEGER NOT NULL,
        created_at INTEGER NOT NULL,
        expires_at INTEGER NOT NULL,
        consumed_at INTEGER,
        cancelled_at INTEGER
    )""",
    """CREATE TABLE IF NOT EXISTS paired_devices (
        device_id TEXT PRIMARY KEY,
        device_name TEXT NOT NULL,
        public_key_sha256 TEXT NOT NULL,
        token_hash TEXT NOT NULL UNIQUE,
        scope TEXT NOT NULL CHECK(scope = 'mobile:read'),
        paired_by INTEGER NOT NULL,
        pairing_session_id TEXT NOT NULL,
        created_at INTEGER NOT NULL,
        expires_at INTEGER NOT NULL,
        last_seen_at INTEGER,
        revoked_at INTEGER
    )""",
    """CREATE TABLE IF NOT EXISTS redeem_attempts (
        identity_hash TEXT PRIMARY KEY,
        attempts INTEGER NOT NULL,
        window_started INTEGER NOT NULL,
        blocked_until INTEGER NOT NULL DEFAULT 0
    )""",
)


def _connect() -> sqlite3.Connection:
    path = db_path()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=10, factory=auth._ClosingConnection)
    if os.name == "posix":
        try:
            path.chmod(0o600)
        except OSError as exc:
            conn.close()
            raise RuntimeError("MOBILE_PAIRING_DATABASE_PERMISSIONS_NOT_SECURE") from exc
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=10000")
    for statement in _SCHEMA:
        conn.execute(statement)
    return conn


def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def installation_id() -> str:
    """Random, non-secret identifier of this Control Center installation.

    It is generated once and persisted; it is not a hardware identifier and is
    not derived from any account credential.
    """
    with _connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT value FROM meta WHERE key = 'installation_id'").fetchone()
        if row:
            return row["value"]
        value = "cc-" + secrets.token_hex(8)
        db.execute("INSERT INTO meta(key, value) VALUES('installation_id', ?)", (value,))
        return value


_OVERLAY_V4 = ipaddress.ip_network("100.64.0.0/10")  # Tailscale / CGNAT overlay range


def overlay_hosts_allowed() -> bool:
    """Remote overlay (WireGuard/Tailscale) hosts are OFF unless explicitly enabled."""
    return os.getenv("MGX_MOBILE_ALLOW_OVERLAY_HOST", "").strip().lower() == "true"


def is_lan_host(host: str, allow_overlay: bool = False) -> bool:
    """True only for private LAN addresses (and overlay ranges when enabled).

    Public internet addresses, loopback, link-local, unspecified and multicast
    hosts are refused, so a QR can never point the phone at the internet.
    """
    host = (host or "").strip().lower()
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        if not _HOSTNAME_RE.match(host):
            return False
        if host.endswith(".local"):
            return True
        return allow_overlay and host.endswith(".ts.net")
    if address.is_unspecified or address.is_multicast or address.is_loopback or address.is_link_local:
        return False
    if address.version == 4 and address in _OVERLAY_V4:
        return allow_overlay
    return address.is_private


def gateway_config_path() -> Path:
    configured = os.getenv("MGX_MOBILE_GATEWAY_CONFIG", "").strip()
    if configured:
        return Path(configured).expanduser().resolve()
    return db_path().parent / "mobile_gateway.json"


def _gateway_raw() -> tuple[str, str, str]:
    host = os.getenv("MGX_MOBILE_GATEWAY_HOST", "").strip()
    port_raw = os.getenv("MGX_MOBILE_GATEWAY_PORT", "").strip()
    fingerprint = os.getenv("MGX_MOBILE_TLS_CERT_SHA256", "").strip()
    if host or port_raw or fingerprint:
        return host, port_raw, fingerprint
    # Fallback: the non-secret file written by the LAN gateway runner (mobile_gateway.py).
    path = gateway_config_path()
    try:
        doc = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    except (OSError, ValueError):
        doc = {}
    if not isinstance(doc, dict):
        doc = {}
    return str(doc.get("host", "")).strip(), str(doc.get("port", "")).strip(), str(doc.get("fp", "")).strip()


def gateway_settings() -> dict[str, Any]:
    """Read the LAN gateway coordinates that go into the QR. Fail closed if unset."""
    host, port_raw, fingerprint = _gateway_raw()
    fingerprint = fingerprint.lower().replace(":", "")
    if not host or not port_raw or not fingerprint:
        raise PairingNotConfigured("mobile_gateway_not_configured")
    if not is_lan_host(host, allow_overlay=overlay_hosts_allowed()):
        raise PairingNotConfigured("mobile_gateway_host_invalid")
    try:
        port = int(port_raw)
    except ValueError:
        raise PairingNotConfigured("mobile_gateway_port_invalid") from None
    if not 1 <= port <= 65535:
        raise PairingNotConfigured("mobile_gateway_port_invalid")
    if not _FINGERPRINT_RE.match(fingerprint):
        raise PairingNotConfigured("mobile_gateway_tls_fingerprint_invalid")
    return {"host": host, "port": port, "fp": fingerprint}


def build_pairing_uri(*, host: str, port: int, fp: str, code: str, dev: str, exp: int) -> str:
    query = urlencode([
        ("v", PAIRING_URI_VERSION), ("host", host), ("port", str(port)),
        ("fp", fp), ("code", code), ("dev", dev), ("exp", str(int(exp))),
    ])
    return PAIRING_URI_PREFIX + query


def create_pairing_session(user_id: int, now: int | None = None) -> dict[str, Any]:
    """Create one short-lived single-use pairing session for an authenticated admin.

    Any older pending session of the same admin is cancelled so at most one QR
    is redeemable per owner at a time. The plaintext code is returned once and
    only its hash is stored.
    """
    settings = gateway_settings()
    now = int(time.time()) if now is None else int(now)
    ttl = pairing_ttl_seconds()
    code = base64.b32encode(secrets.token_bytes(16)).decode("ascii").rstrip("=")
    session_id = secrets.token_hex(12)
    expires = now + ttl
    dev = installation_id()
    with _connect() as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "UPDATE pairing_sessions SET cancelled_at = ? "
            "WHERE created_by = ? AND consumed_at IS NULL AND cancelled_at IS NULL",
            (now, int(user_id)),
        )
        db.execute("DELETE FROM pairing_sessions WHERE expires_at < ?", (now - 86400,))
        db.execute(
            "INSERT INTO pairing_sessions(session_id, code_hash, created_by, created_at, expires_at) "
            "VALUES(?,?,?,?,?)",
            (session_id, _sha256(code), int(user_id), now, expires),
        )
    uri = build_pairing_uri(host=settings["host"], port=settings["port"], fp=settings["fp"],
                            code=code, dev=dev, exp=expires)
    return {
        "session_id": session_id,
        "pairing_uri": uri,
        "expires_at": expires,
        "ttl_seconds": ttl,
        "gateway": settings,
        "control_center_installation_id": dev,
        "scope": MOBILE_READ_SCOPE,
    }


def redeem_identities(peer: str) -> tuple[str, str]:
    normalized = str(peer).strip()
    try:
        address = ipaddress.ip_address(normalized)
        if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
            address = address.ipv4_mapped
        source = str(ipaddress.ip_network(f"{address}/{64 if address.version == 6 else 32}", strict=False))
    except ValueError:
        source = normalized or "unknown"
    return (f"redeem-ip:{source}", _GLOBAL_IDENTITY)


def _blocked(db: sqlite3.Connection, identity: str, now: int) -> int:
    row = db.execute(
        "SELECT attempts, window_started, blocked_until FROM redeem_attempts WHERE identity_hash = ?",
        (_sha256(identity),),
    ).fetchone()
    if row and row["blocked_until"] > now:
        return row["blocked_until"] - now
    return 0


def _record_failure(db: sqlite3.Connection, identity: str, limit: int, now: int) -> None:
    key = _sha256(identity)
    row = db.execute(
        "SELECT attempts, window_started FROM redeem_attempts WHERE identity_hash = ?", (key,)
    ).fetchone()
    if row is None or now - row["window_started"] >= REDEEM_WINDOW_SECONDS:
        attempts, started = 1, now
    else:
        attempts, started = row["attempts"] + 1, row["window_started"]
    blocked_until = now + REDEEM_BLOCK_SECONDS if attempts >= limit else 0
    db.execute(
        "INSERT INTO redeem_attempts(identity_hash, attempts, window_started, blocked_until) "
        "VALUES(?,?,?,?) ON CONFLICT(identity_hash) DO UPDATE SET attempts=excluded.attempts, "
        "window_started=excluded.window_started, blocked_until=excluded.blocked_until",
        (key, attempts, started, blocked_until),
    )


def _clean_device_name(name: str) -> str:
    if not isinstance(name, str):
        raise PairingError("device_name_invalid")
    cleaned = "".join(ch for ch in name.strip() if ch.isprintable())
    if not 1 <= len(cleaned) <= 64:
        raise PairingError("device_name_invalid")
    return cleaned


def public_key_fingerprint(public_key_b64: str) -> str:
    """SHA-256 of the phone's DER SubjectPublicKeyInfo (base64, strict)."""
    if not isinstance(public_key_b64, str) or not 40 <= len(public_key_b64) <= 2048:
        raise PairingError("device_public_key_invalid")
    try:
        der = base64.b64decode(public_key_b64, validate=True)
    except (binascii.Error, ValueError):
        raise PairingError("device_public_key_invalid") from None
    if not 32 <= len(der) <= 1024 or der[0] != 0x30:
        raise PairingError("device_public_key_invalid")
    return hashlib.sha256(der).hexdigest()


def redeem_pairing_code(code: str, device_name: str, public_key_b64: str, peer: str,
                        now: int | None = None) -> dict[str, Any]:
    """Exchange a one-time code for a read-only device token (returned once)."""
    now = int(time.time()) if now is None else int(now)
    name = _clean_device_name(device_name)
    key_fp = public_key_fingerprint(public_key_b64)
    source_identity, global_identity = redeem_identities(peer)
    normalized = code.strip().upper() if isinstance(code, str) else ""
    with _connect() as db:
        db.execute("BEGIN IMMEDIATE")
        retry = max(_blocked(db, source_identity, now), _blocked(db, global_identity, now))
        if retry:
            # Commit nothing new; the caller maps this to HTTP 429.
            raise PairingRateLimited(retry)
        row = None
        if _CODE_RE.match(normalized):
            row = db.execute(
                "SELECT * FROM pairing_sessions WHERE code_hash = ?", (_sha256(normalized),)
            ).fetchone()
        valid = (row is not None and row["consumed_at"] is None and row["cancelled_at"] is None
                 and row["expires_at"] >= now)
        if not valid:
            _record_failure(db, source_identity, REDEEM_MAX_FAILURES_PER_SOURCE, now)
            _record_failure(db, global_identity, REDEEM_MAX_FAILURES_GLOBAL, now)
            db.commit()
            raise PairingError("pairing_code_invalid_expired_or_used")
        active = db.execute(
            "SELECT COUNT(*) FROM paired_devices WHERE revoked_at IS NULL AND expires_at >= ?", (now,)
        ).fetchone()[0]
        if active >= MAX_ACTIVE_DEVICES:
            raise PairingError("paired_device_limit_reached")
        db.execute("UPDATE pairing_sessions SET consumed_at = ? WHERE session_id = ?",
                   (now, row["session_id"]))
        token = secrets.token_urlsafe(32)
        device_id = "ph-" + secrets.token_hex(8)
        expires = now + token_ttl_seconds()
        db.execute(
            "INSERT INTO paired_devices(device_id, device_name, public_key_sha256, token_hash, scope, "
            "paired_by, pairing_session_id, created_at, expires_at) VALUES(?,?,?,?,?,?,?,?,?)",
            (device_id, name, key_fp, _sha256(token), MOBILE_READ_SCOPE, row["created_by"],
             row["session_id"], now, expires),
        )
        db.execute("DELETE FROM redeem_attempts WHERE identity_hash = ?", (_sha256(source_identity),))
    return {
        "device_id": device_id,
        "access_token": token,
        "token_type": "Bearer",
        "scope": MOBILE_READ_SCOPE,
        "expires_at": expires,
        "public_key_sha256": key_fp,
        "control_center_installation_id": installation_id(),
    }


def _public_device(row: Any, now: int) -> dict[str, Any]:
    if row["revoked_at"] is not None:
        state = "REVOKED"
    elif row["expires_at"] < now:
        state = "EXPIRED"
    else:
        state = "ACTIVE"
    return {
        "device_id": row["device_id"], "device_name": row["device_name"],
        "public_key_sha256": row["public_key_sha256"], "scope": row["scope"],
        "created_at": row["created_at"], "expires_at": row["expires_at"],
        "last_seen_at": row["last_seen_at"], "revoked_at": row["revoked_at"], "state": state,
    }


def list_devices(now: int | None = None) -> list[dict[str, Any]]:
    now = int(time.time()) if now is None else int(now)
    with _connect() as db:
        rows = db.execute("SELECT * FROM paired_devices ORDER BY created_at DESC").fetchall()
        return [_public_device(row, now) for row in rows]


def revoke_device(device_id: str, now: int | None = None) -> bool:
    now = int(time.time()) if now is None else int(now)
    with _connect() as db:
        cur = db.execute(
            "UPDATE paired_devices SET revoked_at = ? WHERE device_id = ? AND revoked_at IS NULL",
            (now, str(device_id)),
        )
        return cur.rowcount == 1


def cancel_pending_sessions(user_id: int, now: int | None = None) -> int:
    now = int(time.time()) if now is None else int(now)
    with _connect() as db:
        cur = db.execute(
            "UPDATE pairing_sessions SET cancelled_at = ? "
            "WHERE created_by = ? AND consumed_at IS NULL AND cancelled_at IS NULL",
            (now, int(user_id)),
        )
        return cur.rowcount


def authenticate_device_token(token: str | None, now: int | None = None) -> dict[str, Any] | None:
    """Resolve a bearer token to an active read-only device, or None."""
    if not token or not isinstance(token, str) or len(token) > 256:
        return None
    now = int(time.time()) if now is None else int(now)
    token_hash = _sha256(token)
    with _connect() as db:
        row = db.execute("SELECT * FROM paired_devices WHERE token_hash = ?", (token_hash,)).fetchone()
        if (row is None or not hmac.compare_digest(row["token_hash"], token_hash)
                or row["revoked_at"] is not None or row["expires_at"] < now
                or row["scope"] != MOBILE_READ_SCOPE):
            return None
        db.execute("UPDATE paired_devices SET last_seen_at = ? WHERE device_id = ?", (now, row["device_id"]))
        return _public_device(row, now)


def revoke_device_token(token: str | None, now: int | None = None) -> bool:
    """Self-unpair: a phone revokes its own token. This only removes access."""
    if not token or not isinstance(token, str) or len(token) > 256:
        return False
    now = int(time.time()) if now is None else int(now)
    with _connect() as db:
        cur = db.execute(
            "UPDATE paired_devices SET revoked_at = ? WHERE token_hash = ? AND revoked_at IS NULL",
            (now, _sha256(token)),
        )
        return cur.rowcount == 1
