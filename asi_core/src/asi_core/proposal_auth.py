"""HMAC-authenticated proposal envelopes with explicit trust-boundary limits.

HMAC proves possession of a shared secret inside the caller's key-management
boundary. It is not a public-key digital signature, non-repudiation, or durable
replay protection. Keys are injected and never persisted by this module.
"""
from dataclasses import dataclass
import hashlib
import hmac
import json
import re
from threading import Lock


_TOKEN = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")
_DOMAIN = b"ASI-CORE-PROPOSAL-HMAC-SHA256-V1\x00"


@dataclass(frozen=True)
class SignedProposalEnvelope:
    specialist_id: str
    key_id: str
    proposal_id: str
    nonce: str
    issued_at: str
    summary: str
    evidence_ids: tuple[str, ...]
    mac_hex: str


@dataclass(frozen=True)
class EnvelopeVerification:
    accepted: bool
    reason: str
    specialist_id: str = ""
    proposal_id: str = ""
    evidence_ids: tuple[str, ...] = ()
    authenticated: bool = False
    execution_authorized: bool = False


def _validate_token(name: str, value: str) -> None:
    if not isinstance(value, str) or not _TOKEN.fullmatch(value):
        raise ValueError(f"{name} must be a non-empty bounded token")


def _canonical_payload(
    specialist_id: str, key_id: str, proposal_id: str, nonce: str,
    issued_at: str, summary: str, evidence_ids: tuple[str, ...],
) -> bytes:
    payload = {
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
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
    ).encode("utf-8")


class HMACProposalAuthenticator:
    """Authenticates shared-key envelopes; keys must come from a secure caller."""

    def __init__(self, keys_by_specialist: dict[str, tuple[str, bytes]], *, nonce_store=None) -> None:
        if not isinstance(keys_by_specialist, dict) or not keys_by_specialist:
            raise ValueError("at least one specialist key mapping is required")
        self._keys: dict[str, tuple[str, bytes]] = {}
        for specialist_id, entry in keys_by_specialist.items():
            _validate_token("specialist_id", specialist_id)
            if not isinstance(entry, tuple) or len(entry) != 2:
                raise TypeError("key entry must be (key_id, secret_bytes)")
            key_id, secret = entry
            _validate_token("key_id", key_id)
            if not isinstance(secret, bytes) or len(secret) < 32:
                raise ValueError("HMAC secrets must contain at least 32 bytes")
            self._keys[specialist_id] = (key_id, secret)
        if nonce_store is not None and not callable(getattr(nonce_store, "reserve", None)):
            raise TypeError("nonce_store must provide reserve(specialist_id, key_id, nonce)")
        self._nonce_store = nonce_store
        self._seen: set[tuple[str, str, str]] = set()
        self._lock = Lock()

    def sign(
        self, specialist_id: str, proposal_id: str, nonce: str, issued_at: str,
        summary: str, evidence_ids: tuple[str, ...],
    ) -> SignedProposalEnvelope:
        _validate_token("specialist_id", specialist_id)
        _validate_token("proposal_id", proposal_id)
        _validate_token("nonce", nonce)
        if not isinstance(issued_at, str) or not issued_at.strip() or len(issued_at) > 64:
            raise ValueError("issued_at is required and bounded")
        if not isinstance(summary, str) or not summary.strip() or len(summary) > 2000:
            raise ValueError("summary is required and bounded")
        if not isinstance(evidence_ids, tuple) or not evidence_ids or len(evidence_ids) > 128:
            raise ValueError("evidence_ids must be a non-empty bounded tuple")
        if any(not isinstance(item, str) or not item.strip() or len(item) > 256
               for item in evidence_ids):
            raise ValueError("evidence references must be non-empty bounded strings")
        if len(set(evidence_ids)) != len(evidence_ids):
            raise ValueError("duplicate evidence references are not allowed")
        try:
            key_id, secret = self._keys[specialist_id]
        except KeyError as exc:
            raise ValueError("unknown specialist identity") from exc
        payload = _canonical_payload(
            specialist_id, key_id, proposal_id, nonce, issued_at, summary, evidence_ids,
        )
        mac_hex = hmac.new(secret, payload, hashlib.sha256).hexdigest()
        return SignedProposalEnvelope(
            specialist_id, key_id, proposal_id, nonce, issued_at,
            summary, evidence_ids, mac_hex,
        )

    def verify(self, envelope: SignedProposalEnvelope) -> EnvelopeVerification:
        if not isinstance(envelope, SignedProposalEnvelope):
            return EnvelopeVerification(False, "INVALID_ENVELOPE_TYPE")
        try:
            _validate_token("specialist_id", envelope.specialist_id)
            _validate_token("key_id", envelope.key_id)
            _validate_token("proposal_id", envelope.proposal_id)
            _validate_token("nonce", envelope.nonce)
            if (not isinstance(envelope.issued_at, str) or not envelope.issued_at.strip()
                    or len(envelope.issued_at) > 64):
                return EnvelopeVerification(False, "INVALID_TIMESTAMP")
            if not isinstance(envelope.summary, str) or not envelope.summary.strip() or len(envelope.summary) > 2000:
                return EnvelopeVerification(False, "INVALID_SUMMARY")
            if (not isinstance(envelope.evidence_ids, tuple) or not envelope.evidence_ids
                    or len(envelope.evidence_ids) > 128):
                return EnvelopeVerification(False, "INVALID_EVIDENCE_REFERENCES")
            if any(not isinstance(item, str) or not item.strip() or len(item) > 256
                   for item in envelope.evidence_ids):
                return EnvelopeVerification(False, "INVALID_EVIDENCE_REFERENCES")
            if len(set(envelope.evidence_ids)) != len(envelope.evidence_ids):
                return EnvelopeVerification(False, "DUPLICATE_EVIDENCE_REFERENCES")
            if not isinstance(envelope.mac_hex, str) or not re.fullmatch(r"[0-9a-f]{64}", envelope.mac_hex):
                return EnvelopeVerification(False, "INVALID_MAC_FORMAT")
            key_entry = self._keys.get(envelope.specialist_id)
            if key_entry is None:
                return EnvelopeVerification(False, "UNKNOWN_SPECIALIST")
            key_id, secret = key_entry
            if not hmac.compare_digest(key_id, envelope.key_id):
                return EnvelopeVerification(False, "KEY_ID_MISMATCH")
            payload = _canonical_payload(
                envelope.specialist_id, envelope.key_id, envelope.proposal_id,
                envelope.nonce, envelope.issued_at, envelope.summary, envelope.evidence_ids,
            )
            expected = hmac.new(secret, payload, hashlib.sha256).hexdigest()
            if not hmac.compare_digest(expected, envelope.mac_hex):
                return EnvelopeVerification(False, "AUTHENTICATION_FAILED")
            replay_key = (envelope.specialist_id, envelope.key_id, envelope.nonce)
            if self._nonce_store is not None:
                try:
                    reserved = self._nonce_store.reserve(*replay_key)
                except Exception:
                    return EnvelopeVerification(False, "REPLAY_STORE_UNAVAILABLE")
                if reserved is not True:
                    if reserved is False:
                        return EnvelopeVerification(False, "REPLAY_DETECTED")
                    return EnvelopeVerification(False, "REPLAY_STORE_UNAVAILABLE")
            else:
                with self._lock:
                    if replay_key in self._seen:
                        return EnvelopeVerification(False, "REPLAY_DETECTED")
                    self._seen.add(replay_key)
            return EnvelopeVerification(
                True, "AUTHENTICATED_SHARED_SECRET", envelope.specialist_id,
                envelope.proposal_id, tuple(sorted(envelope.evidence_ids)), True, False,
            )
        except (TypeError, ValueError):
            return EnvelopeVerification(False, "INVALID_ENVELOPE_FIELDS")
