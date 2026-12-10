"""Fail-closed structural and freshness checks for untrusted MGX message envelopes.

This validator does NOT authenticate senders, verify signatures, persist replay
state, authorize owner requests, or authorize trading. A successful result is
only structurally valid untrusted input.
"""
from __future__ import annotations

from datetime import datetime, timezone
from math import isfinite
import re
from typing import Any, Mapping
from uuid import UUID


_COMPONENTS = {"MGX_CORE", "META_MGX_5", "MGX_MOBILE", "MT5_EA"}
_MESSAGE_TYPES = {
    "MARKET_TELEMETRY", "MARKET_EVIDENCE", "RESEARCH_OUTPUT", "RISK_STATE",
    "DECISION_PROPOSAL", "OWNER_APPROVAL_REQUEST", "HEALTH_STATUS", "AUDIT_EVENT",
}
_ACCOUNT_MODES = {"DEMO", "REAL", "PROP_FUNDED", "UNKNOWN"}
_FINGERPRINT = re.compile(r"^[A-Fa-f0-9]{64}$")
_IDEMPOTENCY = re.compile(r"^[A-Za-z0-9._:-]{16,128}$")


def _timestamp(value: Any, field: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be an ISO-8601 timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field} must be an ISO-8601 timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field} must include a timezone")
    return parsed.astimezone(timezone.utc)


def validate_untrusted_envelope(
    payload: Mapping[str, Any],
    *,
    expected_account_fingerprint: str,
    expected_terminal_instance_id: str,
    receiver_component: str,
    now: datetime | None = None,
    max_ttl_seconds: float = 300.0,
    max_age_seconds: float = 900.0,
    max_future_skew_seconds: float = 30.0,
) -> dict[str, Any]:
    """Validate schema-critical identity/freshness fields without granting trust.

    Raises ValueError on any malformed, stale, expired, wrong-account, or
    wrong-terminal envelope. The returned copy remains UNVERIFIED and
    NOT_AUTHORIZED; callers must not treat it as an authenticated command.
    """
    if not isinstance(payload, Mapping):
        raise ValueError("envelope must be an object")
    required = {
        "contract_family", "contract_version", "message_id", "message_type",
        "producer", "consumer", "account_context", "terminal_context",
        "occurred_at_utc", "issued_at_utc", "expires_at_utc", "sequence",
        "correlation_id", "idempotency_key", "payload", "trust",
    }
    if set(payload) != required:
        raise ValueError("envelope fields do not match the strict V1 field set")
    if payload["contract_family"] != "MGX_SHARED_CONTRACTS" or payload["contract_version"] != "1.0":
        raise ValueError("unsupported MGX contract family or version")
    if not isinstance(payload["message_type"], str) or payload["message_type"] not in _MESSAGE_TYPES:
        raise ValueError("unsupported or executable message type")
    if not isinstance(receiver_component, str) or receiver_component not in _COMPONENTS:
        raise ValueError("unknown receiver component")
    if not isinstance(payload["sequence"], int) or isinstance(payload["sequence"], bool) or payload["sequence"] < 1:
        raise ValueError("sequence must be a positive integer")
    try:
        UUID(str(payload["message_id"]))
        UUID(str(payload["correlation_id"]))
    except (ValueError, TypeError, AttributeError) as exc:
        raise ValueError("message_id and correlation_id must be UUIDs") from exc
    if not isinstance(payload["idempotency_key"], str) or not _IDEMPOTENCY.fullmatch(payload["idempotency_key"]):
        raise ValueError("idempotency_key has an invalid format")
    if not isinstance(payload["payload"], Mapping):
        raise ValueError("message payload must be an object")

    producer = payload["producer"]
    consumer = payload["consumer"]
    account = payload["account_context"]
    terminal = payload["terminal_context"]
    trust = payload["trust"]
    if not isinstance(producer, Mapping) or set(producer) != {"component", "instance_id", "software_version"}:
        raise ValueError("producer identity is malformed")
    if not isinstance(producer["component"], str) or producer["component"] not in _COMPONENTS:
        raise ValueError("unknown producer component")
    if any(not isinstance(producer[key], str) or not producer[key].strip() for key in ("instance_id", "software_version")):
        raise ValueError("producer instance and software version are required")
    if len(producer["instance_id"]) < 8 or len(producer["instance_id"]) > 128:
        raise ValueError("producer instance_id length is invalid")
    if not isinstance(consumer, Mapping) or set(consumer) - {"component", "instance_id"} or "component" not in consumer:
        raise ValueError("consumer identity is malformed")
    if consumer["component"] != receiver_component:
        raise ValueError("message addressed to a different consumer")
    if "instance_id" in consumer and (
        not isinstance(consumer["instance_id"], str)
        or not 8 <= len(consumer["instance_id"]) <= 128
    ):
        raise ValueError("consumer instance_id is invalid")
    if not isinstance(account, Mapping) or set(account) != {"broker_server_id", "account_fingerprint", "account_mode"}:
        raise ValueError("account context is malformed")
    if not isinstance(account["broker_server_id"], str) or not account["broker_server_id"].strip():
        raise ValueError("broker_server_id is required")
    fingerprint = account["account_fingerprint"]
    if not isinstance(fingerprint, str) or not _FINGERPRINT.fullmatch(fingerprint):
        raise ValueError("account_fingerprint must be a 64-character hex keyed fingerprint")
    if not isinstance(expected_account_fingerprint, str) or not _FINGERPRINT.fullmatch(expected_account_fingerprint):
        raise ValueError("expected account fingerprint is invalid")
    if fingerprint.casefold() != expected_account_fingerprint.casefold():
        raise ValueError("account identity mismatch")
    if not isinstance(account["account_mode"], str) or account["account_mode"] not in _ACCOUNT_MODES:
        raise ValueError("unknown account mode")
    if not isinstance(terminal, Mapping) or set(terminal) - {"terminal_instance_id", "terminal_build"} or "terminal_instance_id" not in terminal:
        raise ValueError("terminal context is malformed")
    if terminal["terminal_instance_id"] != expected_terminal_instance_id:
        raise ValueError("terminal identity mismatch")
    if not isinstance(expected_terminal_instance_id, str) or len(expected_terminal_instance_id) < 8:
        raise ValueError("expected terminal instance ID is invalid")
    if "terminal_build" in terminal and not isinstance(terminal["terminal_build"], str):
        raise ValueError("terminal_build must be text")
    if not isinstance(trust, Mapping) or dict(trust) != {
        "authentication_status": "UNVERIFIED",
        "integrity_status": "UNVERIFIED",
        "authorization_status": "NOT_AUTHORIZED",
    }:
        raise ValueError("envelope trust status must remain unverified and unauthorized")

    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None or current.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    current = current.astimezone(timezone.utc)
    for name, value in (("max_ttl_seconds", max_ttl_seconds), ("max_age_seconds", max_age_seconds)):
        if not isinstance(value, (int, float)) or not isfinite(value) or value <= 0:
            raise ValueError(f"{name} must be positive and finite")
    if (
        not isinstance(max_future_skew_seconds, (int, float))
        or not isfinite(max_future_skew_seconds)
        or max_future_skew_seconds < 0
    ):
        raise ValueError("max_future_skew_seconds must be finite and non-negative")
    occurred = _timestamp(payload["occurred_at_utc"], "occurred_at_utc")
    issued = _timestamp(payload["issued_at_utc"], "issued_at_utc")
    expires = _timestamp(payload["expires_at_utc"], "expires_at_utc")
    if occurred.timestamp() > current.timestamp() + max_future_skew_seconds:
        raise ValueError("occurred_at_utc is too far in the future")
    if issued.timestamp() > current.timestamp() + max_future_skew_seconds:
        raise ValueError("issued_at_utc is too far in the future")
    if expires <= issued:
        raise ValueError("expires_at_utc must be later than issued_at_utc")
    if (expires - issued).total_seconds() > max_ttl_seconds:
        raise ValueError("message lifetime exceeds the maximum TTL")
    if expires <= current:
        raise ValueError("message is expired")
    if (current - issued).total_seconds() > max_age_seconds:
        raise ValueError("message is stale")

    return dict(payload)
