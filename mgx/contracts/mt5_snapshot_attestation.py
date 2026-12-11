"""Core-side verifier for versioned MT5 read-only snapshot attestations.

A valid MAC proves possession of a provisioned shared key only. It does not
prove a hardware identity, authorize trading, or change the snapshot's V1
UNVERIFIED trust and MGX_CORE_ONLY execution-authority fields.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import hmac
import json
import math
import re
from typing import Any, Callable, Mapping

_DOMAIN = b"MGX:MT5:SNAPSHOT:ATTESTATION:V1\x00"
_HEX_64 = re.compile(r"^[0-9a-f]{64}$")
_KEY_ID = re.compile(r"^[A-Za-z0-9._:-]{8,128}$")
_DEVICE_ID = re.compile(r"^[A-Za-z0-9._:-]{8,128}$")
_ATTESTATION_FIELDS = {
    "contract_family", "contract_version", "algorithm", "attestation_id",
    "device_id", "identity_epoch", "key_id", "terminal_instance_id",
    "account_fingerprint", "sequence", "nonce", "issued_at_utc",
    "expires_at_utc", "snapshot_sha256", "mac",
}


def _utc(value: Any, field: str) -> datetime:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{field}_invalid")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field}_invalid") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field}_timezone_required")
    return parsed.astimezone(timezone.utc)


def canonical_snapshot_bytes(snapshot: Mapping[str, Any]) -> bytes:
    """Canonical JSON bytes bound by the attestation; reject NaN/Infinity."""
    if not isinstance(snapshot, Mapping):
        raise ValueError("snapshot_must_be_object")
    try:
        return json.dumps(snapshot, sort_keys=True, separators=(",", ":"),
                          ensure_ascii=True, allow_nan=False).encode("ascii")
    except (TypeError, ValueError, UnicodeEncodeError) as exc:
        raise ValueError("snapshot_not_canonical_json") from exc


def _unsigned_attestation(attestation: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(attestation, Mapping) or set(attestation) != _ATTESTATION_FIELDS:
        raise ValueError("attestation_field_set_invalid")
    return {key: attestation[key] for key in sorted(_ATTESTATION_FIELDS - {"mac"})}


def canonical_attestation_bytes(attestation: Mapping[str, Any]) -> bytes:
    unsigned = _unsigned_attestation(attestation)
    try:
        body = json.dumps(unsigned, sort_keys=True, separators=(",", ":"),
                          ensure_ascii=True, allow_nan=False).encode("ascii")
    except (TypeError, ValueError, UnicodeEncodeError) as exc:
        raise ValueError("attestation_not_canonical_json") from exc
    return _DOMAIN + body


def compute_attestation_mac(key: bytes, attestation: Mapping[str, Any]) -> str:
    if not isinstance(key, bytes) or len(key) < 32:
        raise ValueError("attestation_key_must_be_at_least_32_bytes")
    return hmac.new(key, canonical_attestation_bytes(attestation), hashlib.sha256).hexdigest()


def verify_mt5_snapshot_attestation(
    attestation: Mapping[str, Any],
    snapshot: Mapping[str, Any],
    *,
    key_resolver: Callable[[str, str, str], bytes | None],
    expected_device_id: str,
    expected_identity_epoch: str,
    expected_terminal_instance_id: str,
    expected_account_fingerprint: str,
    now: datetime | None = None,
    max_ttl_seconds: float = 120.0,
    max_age_seconds: float = 180.0,
    max_future_skew_seconds: float = 15.0,
) -> dict[str, Any]:
    """Verify MAC, payload digest, identity binding and freshness; never authorize."""
    _unsigned_attestation(attestation)
    if attestation["contract_family"] != "MGX_MT5_SNAPSHOT_ATTESTATION":
        raise ValueError("attestation_family_unsupported")
    if attestation["contract_version"] != "1.0" or attestation["algorithm"] != "HMAC-SHA-256":
        raise ValueError("attestation_version_or_algorithm_unsupported")

    for field in ("attestation_id", "identity_epoch", "terminal_instance_id"):
        value = attestation[field]
        if not isinstance(value, str) or not 8 <= len(value) <= 128:
            raise ValueError(f"{field}_invalid")
    if not isinstance(attestation["device_id"], str) or not _DEVICE_ID.fullmatch(attestation["device_id"]):
        raise ValueError("device_id_invalid")
    if not isinstance(attestation["key_id"], str) or not _KEY_ID.fullmatch(attestation["key_id"]):
        raise ValueError("key_id_invalid")
    if not isinstance(attestation["account_fingerprint"], str) or not _HEX_64.fullmatch(attestation["account_fingerprint"]):
        raise ValueError("account_fingerprint_invalid")
    if not isinstance(attestation["snapshot_sha256"], str) or not _HEX_64.fullmatch(attestation["snapshot_sha256"]):
        raise ValueError("snapshot_sha256_invalid")
    if not isinstance(attestation["nonce"], str) or not _HEX_64.fullmatch(attestation["nonce"]):
        raise ValueError("nonce_must_be_256_bit_hex")
    if not isinstance(attestation["sequence"], int) or isinstance(attestation["sequence"], bool) or attestation["sequence"] < 1:
        raise ValueError("sequence_invalid")
    if not isinstance(attestation["mac"], str) or not _HEX_64.fullmatch(attestation["mac"]):
        raise ValueError("mac_invalid")

    if attestation["device_id"] != expected_device_id:
        raise ValueError("device_identity_mismatch")
    if attestation["identity_epoch"] != expected_identity_epoch:
        raise ValueError("identity_epoch_mismatch")
    if attestation["terminal_instance_id"] != expected_terminal_instance_id:
        raise ValueError("terminal_identity_mismatch")
    if attestation["account_fingerprint"] != expected_account_fingerprint:
        raise ValueError("account_identity_mismatch")

    if snapshot.get("trust_status") != "UNVERIFIED" or snapshot.get("execution_authority") != "MGX_CORE_ONLY":
        raise ValueError("snapshot_trust_or_authority_contract_invalid")
    if snapshot.get("terminal_instance_id") != expected_terminal_instance_id:
        raise ValueError("snapshot_terminal_identity_mismatch")
    if snapshot.get("account_fingerprint") != expected_account_fingerprint:
        raise ValueError("snapshot_account_identity_mismatch")
    if snapshot.get("sequence") != str(attestation["sequence"]):
        raise ValueError("snapshot_sequence_mismatch")
    digest = hashlib.sha256(canonical_snapshot_bytes(snapshot)).hexdigest()
    if not hmac.compare_digest(digest, attestation["snapshot_sha256"]):
        raise ValueError("snapshot_digest_mismatch")

    for name, value, allow_zero in (
        ("max_ttl_seconds", max_ttl_seconds, False),
        ("max_age_seconds", max_age_seconds, False),
        ("max_future_skew_seconds", max_future_skew_seconds, True),
    ):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValueError(f"{name}_invalid")
        if value < 0 or (not allow_zero and value == 0):
            raise ValueError(f"{name}_invalid")
    if now is not None and (not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None):
        raise ValueError("now_must_be_timezone_aware")
    issued = _utc(attestation["issued_at_utc"], "issued_at_utc")
    expires = _utc(attestation["expires_at_utc"], "expires_at_utc")
    current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    ttl = (expires - issued).total_seconds()
    age = (current - issued).total_seconds()
    if ttl <= 0 or ttl > max_ttl_seconds:
        raise ValueError("attestation_ttl_invalid")
    if age > max_age_seconds or current > expires:
        raise ValueError("attestation_expired_or_stale")
    if age < -max_future_skew_seconds:
        raise ValueError("attestation_issued_in_future")

    key = key_resolver(attestation["key_id"], attestation["device_id"], attestation["identity_epoch"])
    if not isinstance(key, bytes) or len(key) < 32:
        raise ValueError("attestation_trust_key_unavailable")
    expected_mac = compute_attestation_mac(key, attestation)
    if not hmac.compare_digest(expected_mac, attestation["mac"]):
        raise ValueError("attestation_mac_invalid")

    return {
        "verification_status": "MAC_VERIFIED",
        "authorization_status": "NOT_AUTHORIZED",
        "execution_allowed": False,
        "snapshot_trust_status": "UNVERIFIED",
        "attestation_id": attestation["attestation_id"],
        "device_id": attestation["device_id"],
        "identity_epoch": attestation["identity_epoch"],
        "key_id": attestation["key_id"],
        "terminal_instance_id": attestation["terminal_instance_id"],
        "account_fingerprint": attestation["account_fingerprint"],
        "sequence": attestation["sequence"],
        "snapshot_sha256": digest,
    }
