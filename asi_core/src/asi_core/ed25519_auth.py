"""Ed25519 public-key proposal signatures.

Private keys are injected by the caller and never persisted here. Verification
uses a separately configured public-key allowlist and optional durable nonce
store. This authenticates a key, not a human or organization.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
import re
from threading import Lock
from typing import Mapping

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey, Ed25519PublicKey,
)
from cryptography.hazmat.primitives.serialization import (
    Encoding, PrivateFormat, PublicFormat, NoEncryption,
)

from .durable_replay import SQLiteNonceStore
from .proposal_auth import _validate_token


_DOMAIN = b"ASI-CORE-PROPOSAL-ED25519-V1\x00"


@dataclass(frozen=True)
class Ed25519ProposalEnvelope:
    specialist_id: str
    key_id: str
    proposal_id: str
    nonce: str
    issued_at: str
    summary: str
    evidence_ids: tuple[str, ...]
    signature_hex: str


@dataclass(frozen=True)
class Ed25519TrustedKey:
    public_key_bytes: bytes
    not_before: str
    expires_at: str
    revoked: bool = False


@dataclass(frozen=True)
class Ed25519Verification:
    accepted: bool
    reason: str
    specialist_id: str = ""
    key_id: str = ""
    proposal_id: str = ""
    evidence_ids: tuple[str, ...] = ()
    authenticated: bool = False
    execution_authorized: bool = False


def _payload(envelope_fields: tuple) -> bytes:
    specialist_id, key_id, proposal_id, nonce, issued_at, summary, evidence_ids = envelope_fields
    body = {
        "evidence_ids": list(evidence_ids),
        "issued_at": issued_at,
        "key_id": key_id,
        "nonce": nonce,
        "proposal_id": proposal_id,
        "specialist_id": specialist_id,
        "summary": summary,
        "version": 1,
    }
    return _DOMAIN + json.dumps(
        body, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
    ).encode("utf-8")


def _validate_fields(specialist_id, key_id, proposal_id, nonce, issued_at, summary, evidence_ids):
    for name, value in (("specialist_id", specialist_id), ("key_id", key_id),
                        ("proposal_id", proposal_id), ("nonce", nonce)):
        _validate_token(name, value)
    if not isinstance(issued_at, str) or not issued_at.strip() or len(issued_at) > 64:
        raise ValueError("issued_at is required and bounded")
    if not isinstance(summary, str) or not summary.strip() or len(summary) > 2000:
        raise ValueError("summary is required and bounded")
    if not isinstance(evidence_ids, tuple) or not evidence_ids or len(evidence_ids) > 128:
        raise ValueError("evidence_ids must be a non-empty bounded tuple")
    if any(not isinstance(item, str) or not item.strip() or len(item) > 256 for item in evidence_ids):
        raise ValueError("evidence references must be non-empty bounded strings")
    if len(set(evidence_ids)) != len(evidence_ids):
        raise ValueError("duplicate evidence references are not allowed")


class Ed25519ProposalSigner:
    """Signing side; private key bytes are caller-managed and never stored."""

    def __init__(self, specialist_id: str, key_id: str, private_key_bytes: bytes) -> None:
        _validate_token("specialist_id", specialist_id)
        _validate_token("key_id", key_id)
        if not isinstance(private_key_bytes, bytes) or len(private_key_bytes) != 32:
            raise ValueError("Ed25519 private key must be 32 raw bytes")
        self.specialist_id = specialist_id
        self.key_id = key_id
        self._private_key = Ed25519PrivateKey.from_private_bytes(private_key_bytes)

    @classmethod
    def generate(cls, specialist_id: str, key_id: str):
        key = Ed25519PrivateKey.generate()
        raw = key.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
        return cls(specialist_id, key_id, raw), key.public_key().public_bytes(
            Encoding.Raw, PublicFormat.Raw,
        )

    def sign(self, proposal_id: str, nonce: str, issued_at: str,
             summary: str, evidence_ids: tuple[str, ...]) -> Ed25519ProposalEnvelope:
        _validate_fields(self.specialist_id, self.key_id, proposal_id, nonce,
                         issued_at, summary, evidence_ids)
        fields = (self.specialist_id, self.key_id, proposal_id, nonce, issued_at,
                  summary, evidence_ids)
        signature = self._private_key.sign(_payload(fields))
        return Ed25519ProposalEnvelope(*fields, signature.hex())


class Ed25519ProposalAuthenticator:
    """Verification side; public keys are allowlisted by specialist and key ID."""

    def __init__(
        self,
        trusted_public_keys: Mapping[tuple[str, str], bytes | Ed25519TrustedKey] | None = None,
        *,
        key_registry=None,
        nonce_store=None,
        clock=None,
        max_future_skew_seconds: int = 30,
    ):
        if key_registry is not None:
            if trusted_public_keys is not None:
                raise ValueError("provide either trusted_public_keys or key_registry, not both")
            if not callable(getattr(key_registry, "load_trusted_keys", None)):
                raise TypeError("key_registry must provide load_trusted_keys()")
            initial_keys = key_registry.load_trusted_keys()
            if not isinstance(initial_keys, Mapping) or not initial_keys:
                raise ValueError("key registry must contain at least one trusted key")
        else:
            if not isinstance(trusted_public_keys, Mapping) or not trusted_public_keys:
                raise ValueError("trusted public key mapping or key_registry is required")
            initial_keys = trusted_public_keys
        if (not isinstance(max_future_skew_seconds, int)
                or isinstance(max_future_skew_seconds, bool)
                or max_future_skew_seconds < 0):
            raise ValueError("max_future_skew_seconds must be a non-negative integer")
        if clock is not None and not callable(clock):
            raise TypeError("clock must be callable")
        self._key_registry = key_registry
        self._keys = {}
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._max_future_skew_seconds = max_future_skew_seconds
        for identity, entry in initial_keys.items():
            if not isinstance(identity, tuple) or len(identity) != 2:
                raise TypeError("key identity must be (specialist_id, key_id)")
            specialist_id, key_id = identity
            _validate_token("specialist_id", specialist_id)
            _validate_token("key_id", key_id)
            if isinstance(entry, Ed25519TrustedKey):
                record = entry
            elif isinstance(entry, bytes):
                record = Ed25519TrustedKey(
                    entry, "1970-01-01T00:00:00+00:00",
                    "9999-12-31T23:59:59+00:00", False,
                )
            else:
                raise TypeError("key entry must be raw public bytes or Ed25519TrustedKey")
            if not isinstance(record.public_key_bytes, bytes) or len(record.public_key_bytes) != 32:
                raise ValueError("Ed25519 public key must be 32 raw bytes")
            if not isinstance(record.revoked, bool):
                raise TypeError("revoked must be boolean")
            not_before = datetime.fromisoformat(record.not_before)
            expires_at = datetime.fromisoformat(record.expires_at)
            if not_before.tzinfo is None or expires_at.tzinfo is None or expires_at <= not_before:
                raise ValueError("key validity timestamps must be timezone-aware and ordered")
            self._keys[(specialist_id, key_id)] = (
                Ed25519PublicKey.from_public_bytes(record.public_key_bytes), record,
            )
        if nonce_store is not None and not callable(getattr(nonce_store, "reserve", None)):
            raise TypeError("nonce_store must provide reserve(specialist_id, key_id, nonce)")
        self._nonce_store = nonce_store
        self._seen = set()
        self._lock = Lock()

    @property
    def has_durable_replay_store(self) -> bool:
        """Whether the verifier uses the supported file-backed replay store.

        A duck-typed store can still be used for local verification, but its
        persistence cannot be assumed at a boundary that requires durability.
        File-backed storage does not imply power-loss or off-device recovery.
        """
        return (isinstance(self._nonce_store, SQLiteNonceStore)
                and self._nonce_store.is_file_backed)

    def verify(self, envelope: Ed25519ProposalEnvelope) -> Ed25519Verification:
        if not isinstance(envelope, Ed25519ProposalEnvelope):
            return Ed25519Verification(False, "INVALID_ENVELOPE_TYPE")
        try:
            _validate_fields(envelope.specialist_id, envelope.key_id, envelope.proposal_id,
                             envelope.nonce, envelope.issued_at, envelope.summary,
                             envelope.evidence_ids)
            if not isinstance(envelope.signature_hex, str) or not re.fullmatch(r"[0-9a-f]{128}", envelope.signature_hex):
                return Ed25519Verification(False, "INVALID_SIGNATURE_FORMAT")
            if self._key_registry is not None:
                try:
                    current_keys = self._key_registry.load_trusted_keys()
                except Exception:
                    return Ed25519Verification(False, "KEY_REGISTRY_UNAVAILABLE")
                if not isinstance(current_keys, Mapping):
                    return Ed25519Verification(False, "KEY_REGISTRY_UNAVAILABLE")
                entry = current_keys.get((envelope.specialist_id, envelope.key_id))
                if entry is None:
                    return Ed25519Verification(False, "UNKNOWN_OR_REVOKED_KEY")
                if not isinstance(entry, Ed25519TrustedKey):
                    return Ed25519Verification(False, "KEY_REGISTRY_UNAVAILABLE")
                try:
                    public_key = Ed25519PublicKey.from_public_bytes(entry.public_key_bytes)
                except (TypeError, ValueError):
                    return Ed25519Verification(False, "KEY_REGISTRY_UNAVAILABLE")
                key_record = entry
            else:
                key_entry = self._keys.get((envelope.specialist_id, envelope.key_id))
                if key_entry is None:
                    return Ed25519Verification(False, "UNKNOWN_OR_REVOKED_KEY")
                public_key, key_record = key_entry
            if key_record.revoked:
                return Ed25519Verification(False, "KEY_REVOKED")
            try:
                issued_at = datetime.fromisoformat(envelope.issued_at)
                not_before = datetime.fromisoformat(key_record.not_before)
                expires_at = datetime.fromisoformat(key_record.expires_at)
            except (TypeError, ValueError, OverflowError):
                return Ed25519Verification(False, "INVALID_KEY_OR_ENVELOPE_TIME")
            try:
                now = self._clock()
            except Exception:
                return Ed25519Verification(False, "TRUSTED_CLOCK_UNAVAILABLE")
            if (
                not isinstance(now, datetime)
                or issued_at.tzinfo is None or issued_at.utcoffset() is None
                or now.tzinfo is None or now.utcoffset() is None
                or not_before.tzinfo is None or not_before.utcoffset() is None
                or expires_at.tzinfo is None or expires_at.utcoffset() is None
            ):
                return Ed25519Verification(False, "TIMEZONE_REQUIRED")
            if expires_at <= not_before:
                return Ed25519Verification(False, "INVALID_KEY_VALIDITY_WINDOW")
            if issued_at.astimezone(timezone.utc) > (
                now.astimezone(timezone.utc)
                + timedelta(seconds=self._max_future_skew_seconds)
            ):
                return Ed25519Verification(False, "FUTURE_DATED_ENVELOPE")
            if issued_at < not_before or issued_at > expires_at:
                return Ed25519Verification(False, "SIGNATURE_OUTSIDE_KEY_VALIDITY")
            if now < not_before or now > expires_at:
                return Ed25519Verification(False, "KEY_NOT_CURRENTLY_VALID")
            fields = (envelope.specialist_id, envelope.key_id, envelope.proposal_id,
                      envelope.nonce, envelope.issued_at, envelope.summary, envelope.evidence_ids)
            try:
                public_key.verify(bytes.fromhex(envelope.signature_hex), _payload(fields))
            except (InvalidSignature, ValueError):
                return Ed25519Verification(False, "SIGNATURE_VERIFICATION_FAILED")
            replay_key = (envelope.specialist_id, envelope.key_id, envelope.nonce)
            if self._nonce_store is not None:
                try:
                    reserved = self._nonce_store.reserve(*replay_key)
                except Exception:
                    return Ed25519Verification(False, "REPLAY_STORE_UNAVAILABLE")
                if reserved is not True:
                    if reserved is False:
                        return Ed25519Verification(False, "REPLAY_DETECTED")
                    return Ed25519Verification(False, "REPLAY_STORE_UNAVAILABLE")
            else:
                with self._lock:
                    if replay_key in self._seen:
                        return Ed25519Verification(False, "REPLAY_DETECTED")
                    self._seen.add(replay_key)
            return Ed25519Verification(
                True, "AUTHENTICATED_ED25519", envelope.specialist_id,
                envelope.key_id, envelope.proposal_id,
                tuple(sorted(envelope.evidence_ids)), True, False,
            )
        except (TypeError, ValueError):
            return Ed25519Verification(False, "INVALID_ENVELOPE_FIELDS")
