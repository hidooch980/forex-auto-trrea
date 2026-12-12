"""Private LAN pairing primitives. No broker, order, or network endpoints."""
from __future__ import annotations

from contextlib import closing
from dataclasses import dataclass
import hashlib
from ipaddress import IPv4Address, IPv4Network
from pathlib import Path
import re
import secrets
import sqlite3
import time
from urllib.parse import parse_qsl, urlencode, urlsplit

_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}")
_TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")
_SHA = re.compile(r"[a-f0-9]{64}")
_LAN = tuple(IPv4Network(x) for x in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
SCOPES = ("account:read", "positions:read", "history:read", "risk:read")
INVITE_SECONDS = 120
DEVICE_SECONDS = 30 * 24 * 60 * 60


class PairingDenied(ValueError):
    """Do not reveal whether an unknown invite, owner or account exists."""


def _identity(value):
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise PairingDenied("Invalid local pairing scope.")
    return value


def _digest(token):
    if not isinstance(token, str) or not _TOKEN.fullmatch(token):
        raise PairingDenied("Invalid or expired pairing authorization.")
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def _endpoint(value):
    if not isinstance(value, str) or len(value) > 85:
        raise PairingDenied("Private HTTPS endpoint required.")
    try:
        split = urlsplit(value)
        address = IPv4Address(split.hostname or "")
        port = split.port
    except ValueError as exc:
        raise PairingDenied("Private HTTPS endpoint required.") from exc
    if (split.scheme != "https" or not port or split.path or split.query or split.fragment
            or split.username is not None or split.password is not None
            or value != f"https://{address}:{port}" or not any(address in net for net in _LAN)):
        raise PairingDenied("Private HTTPS endpoint required.")
    return value


@dataclass(frozen=True)
class InviteLink:
    endpoint: str
    tls_fingerprint_sha256: str
    invite: str
    expires_utc_epoch: int

    def to_qr_payload(self):
        _endpoint(self.endpoint)
        _digest(self.invite)
        if not isinstance(self.tls_fingerprint_sha256, str) or not _SHA.fullmatch(self.tls_fingerprint_sha256):
            raise PairingDenied("Invalid TLS fingerprint.")
        if type(self.expires_utc_epoch) is not int or not 1 <= self.expires_utc_epoch <= 4_102_444_800:
            raise PairingDenied("Invalid invite expiry.")
        return "mgx-pair://v1?" + urlencode({
            "endpoint": self.endpoint, "pin": self.tls_fingerprint_sha256,
            "invite": self.invite, "exp": self.expires_utc_epoch,
        })

    @classmethod
    def from_qr_payload(cls, payload):
        if not isinstance(payload, str) or not 1 <= len(payload) <= 480:
            raise PairingDenied("Invalid invitation code.")
        try:
            u = urlsplit(payload)
            pairs = parse_qsl(u.query, strict_parsing=True, max_num_fields=4)
            fields = dict(pairs)
            if (u.scheme, u.netloc, u.path, u.fragment) != ("mgx-pair", "v1", "", "") or len(pairs) != 4 or (
                    set(fields) != {"endpoint", "pin", "invite", "exp"}):
                raise ValueError("invalid QR fields")
            code = cls(fields["endpoint"], fields["pin"], fields["invite"], int(fields["exp"]))
            code.to_qr_payload()
            return code
        except ValueError as exc:
            raise PairingDenied("Invalid invitation code.") from exc


@dataclass(frozen=True)
class AccountScope:
    installation_id: str
    owner_id: str
    account_ref: str
    permissions: tuple[str, ...] = SCOPES


@dataclass(frozen=True)
class DeviceGrant:
    device_id: str
    bearer: str
    expires_utc_epoch: int


class PairingRegistry:
    """File-backed invite and device registry for trusted local application code.

    Only server-side authenticated owner code may call register_installation,
    issue_invite or revoke_device. The phone must never supply account scope.
    """
    def __init__(self, path: Path, *, clock=time.time):
        supplied = Path(path)
        # Refuse SQLite special memory paths and URI-style configuration.
        if str(supplied) == ":memory:" or supplied.name.startswith("file:"):
            raise ValueError("Pairing state requires a private database file.")
        self.path = supplied.resolve()
        self.clock = clock
        with closing(self._connect()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS pairing_installations (
                    id TEXT PRIMARY KEY, owner TEXT NOT NULL, account TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS pairing_invites (
                    digest TEXT PRIMARY KEY, installation TEXT NOT NULL
                      REFERENCES pairing_installations(id),
                    issued INTEGER NOT NULL, expires INTEGER NOT NULL, redeemed INTEGER
                );
                CREATE TABLE IF NOT EXISTS pairing_devices (
                    id TEXT PRIMARY KEY, digest TEXT NOT NULL UNIQUE,
                    installation TEXT NOT NULL REFERENCES pairing_installations(id),
                    issued INTEGER NOT NULL, expires INTEGER NOT NULL, revoked INTEGER
                );
                CREATE TABLE IF NOT EXISTS pairing_update_grants (
                    device TEXT PRIMARY KEY REFERENCES pairing_devices(id)
                );
                CREATE TABLE IF NOT EXISTS pairing_update_requests (
                    id TEXT PRIMARY KEY,
                    device TEXT NOT NULL REFERENCES pairing_devices(id),
                    installation TEXT NOT NULL REFERENCES pairing_installations(id),
                    created INTEGER NOT NULL,
                    state TEXT NOT NULL CHECK(state IN ('QUEUED_DEMO','CANCELLED'))
                );
                CREATE UNIQUE INDEX IF NOT EXISTS pairing_single_pending_update
                    ON pairing_update_requests(installation) WHERE state='QUEUED_DEMO';
            """)

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=5)
        db.execute("PRAGMA foreign_keys = ON")
        return db

    def _now(self):
        return int(self.clock())

    def register_installation(self, *, owner_id, installation_id, account_ref):
        """Bind once. A phone cannot select or change the account."""
        owner, install, account = map(_identity, (owner_id, installation_id, account_ref))
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT owner, account FROM pairing_installations WHERE id=?",
                             (install,)).fetchone()
            if row is not None and row != (owner, account):
                raise PairingDenied("Invalid local pairing scope.")
            if row is None:
                db.execute("INSERT INTO pairing_installations VALUES(?,?,?)",
                           (install, owner, account))

    def issue_invite(self, *, owner_id, installation_id, endpoint, tls_fingerprint_sha256):
        owner, install = map(_identity, (owner_id, installation_id))
        now = self._now()
        qr = InviteLink(endpoint, tls_fingerprint_sha256, secrets.token_urlsafe(32),
                        now + INVITE_SECONDS)
        qr.to_qr_payload()
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM pairing_installations WHERE id=? AND owner=?",
                          (install, owner)).fetchone() is None:
                raise PairingDenied("Invalid local pairing scope.")
            # A fresh invite replaces any still-open invite for this installation.
            db.execute("DELETE FROM pairing_invites WHERE expires<=? OR "
                       "(installation=? AND redeemed IS NULL)", (now, install))
            db.execute("INSERT INTO pairing_invites VALUES(?,?,?,?,NULL)",
                       (_digest(qr.invite), install, now, qr.expires_utc_epoch))
        return qr

    def redeem_invite(self, invite):
        invite_digest = _digest(invite)
        now = self._now()
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("""
                SELECT installation FROM pairing_invites
                WHERE digest=? AND issued<=? AND expires>? AND redeemed IS NULL
            """, (invite_digest, now, now)).fetchone()
            if not row:
                raise PairingDenied("Invalid or expired pairing authorization.")
            device = DeviceGrant(secrets.token_hex(16), secrets.token_urlsafe(32), now + DEVICE_SECONDS)
            db.execute("UPDATE pairing_invites SET redeemed=? WHERE digest=?", (now, invite_digest))
            db.execute("INSERT INTO pairing_devices VALUES(?,?,?,?,?,NULL)",
                       (device.device_id, _digest(device.bearer), row[0], now,
                        device.expires_utc_epoch))
        return device

    def scope_for_device(self, bearer):
        digest, now = _digest(bearer), self._now()
        with closing(self._connect()) as db:
            row = db.execute("""
                SELECT i.id,i.owner,i.account FROM pairing_devices d
                JOIN pairing_installations i ON d.installation=i.id
                WHERE d.digest=? AND d.issued<=? AND d.expires>? AND d.revoked IS NULL
            """, (digest, now, now)).fetchone()
        if not row:
            raise PairingDenied("Invalid or expired pairing authorization.")
        return AccountScope(*row)

    def revoke_device(self, *, owner_id, device_id):
        owner, device = map(_identity, (owner_id, device_id))
        with closing(self._connect()) as db, db:
            updated = db.execute("""
                UPDATE pairing_devices SET revoked=? WHERE id=? AND revoked IS NULL
                AND installation IN (SELECT id FROM pairing_installations WHERE owner=?)
            """, (self._now(), device, owner))
            if updated.rowcount != 1:
                raise PairingDenied("Invalid local pairing scope.")
            db.execute("DELETE FROM pairing_update_grants WHERE device=?", (device,))
            db.execute("UPDATE pairing_update_requests SET state='CANCELLED' "
                       "WHERE device=? AND state='QUEUED_DEMO'", (device,))

    def set_update_permission(self, *, owner_id, device_id, allowed):
        """Owner-only local opt-in. A viewer cannot give itself this permission."""
        owner, device = map(_identity, (owner_id, device_id))
        if type(allowed) is not bool:
            raise PairingDenied("Invalid local pairing scope.")
        now = self._now()
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("""
                SELECT 1 FROM pairing_devices d JOIN pairing_installations i ON d.installation=i.id
                WHERE d.id=? AND i.owner=? AND d.revoked IS NULL AND d.expires>?
            """, (device, owner, now)).fetchone() is None:
                raise PairingDenied("Invalid local pairing scope.")
            if allowed:
                db.execute("INSERT OR IGNORE INTO pairing_update_grants VALUES(?)", (device,))
            else:
                db.execute("DELETE FROM pairing_update_grants WHERE device=?", (device,))
                db.execute("UPDATE pairing_update_requests SET state='CANCELLED' "
                           "WHERE device=? AND state='QUEUED_DEMO'", (device,))

    def request_demo_update(self, bearer):
        """Queue official demo version verification only; never execute/install."""
        digest, now = _digest(bearer), self._now()
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("""
                SELECT d.id,d.installation FROM pairing_devices d
                JOIN pairing_update_grants g ON g.device=d.id
                WHERE d.digest=? AND d.issued<=? AND d.expires>? AND d.revoked IS NULL
            """, (digest, now, now)).fetchone()
            if row is None:
                raise PairingDenied("Invalid or expired update authorization.")
            device, installation = row
            # A request queued by an expired grant cannot block a fresh device forever.
            db.execute("""
                UPDATE pairing_update_requests SET state='CANCELLED'
                WHERE installation=? AND state='QUEUED_DEMO' AND device IN
                    (SELECT id FROM pairing_devices WHERE expires<=?)
            """, (installation, now))
            queued = db.execute("""
                SELECT id,device FROM pairing_update_requests
                WHERE installation=? AND state='QUEUED_DEMO'
            """, (installation,)).fetchone()
            if queued is not None and queued[1] != device:
                return {"state": "ALREADY_QUEUED", "execution_allowed": False}
            ticket = queued[0] if queued else secrets.token_hex(16)
            if queued is None:
                db.execute("INSERT INTO pairing_update_requests VALUES(?,?,?,?,'QUEUED_DEMO')",
                           (ticket, device, installation, now))
        return {"request_id": ticket, "state": "QUEUED_DEMO", "execution_allowed": False}
