"""Cryptographically verified, single-action human approval records.

This module verifies a human approval signature bound to one exact action digest,
role, request ID, and expiry. It never executes the action. Ed25519 proves
possession of an allowlisted key, not the real-world identity of its holder.
"""
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import re
from typing import Mapping

from .ed25519_auth import Ed25519ProposalAuthenticator, Ed25519ProposalEnvelope
from .proposal_auth import _validate_token


_HEX_256 = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True)
class HumanApprovalRequest:
    request_id: str
    action_type: str
    target: str
    payload_sha256: str
    required_role: str
    created_at: str
    expires_at: str


@dataclass(frozen=True)
class HumanApprovalDecision:
    accepted: bool
    reason: str
    approver_id: str = ""
    request_id: str = ""
    action_digest: str = ""
    verified_at: str = ""
    execution_authorized: bool = False


def _parse_aware(value: str, field: str) -> datetime:
    if not isinstance(value, str) or not value.strip() or len(value) > 64:
        raise ValueError(f"{field} must be a bounded ISO-8601 timestamp")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field} must include a timezone")
    return parsed.astimezone(timezone.utc)


def approval_manifest(request: HumanApprovalRequest) -> str:
    """Canonical representation signed by the human approver."""
    if not isinstance(request, HumanApprovalRequest):
        raise TypeError("request must be a HumanApprovalRequest")
    _validate_token("request_id", request.request_id)
    for field, limit in (
        ("action_type", 64), ("target", 256), ("required_role", 64),
    ):
        value = getattr(request, field)
        if not isinstance(value, str) or not value.strip() or len(value) > limit:
            raise ValueError(f"{field} must be non-empty bounded text")
    if request.action_type not in {
        "SENSITIVE", "IRREVERSIBLE", "FINANCIAL_EXECUTION", "POLICY_CHANGE",
    }:
        raise ValueError("approval is restricted to sensitive action classes")
    if not isinstance(request.payload_sha256, str) or not _HEX_256.fullmatch(request.payload_sha256):
        raise ValueError("payload_sha256 must be a lowercase SHA-256 digest")
    created = _parse_aware(request.created_at, "created_at")
    expires = _parse_aware(request.expires_at, "expires_at")
    if expires <= created:
        raise ValueError("approval expiry must follow request creation")
    body = {
        "action_type": request.action_type,
        "created_at": created.isoformat(),
        "expires_at": expires.isoformat(),
        "payload_sha256": request.payload_sha256,
        "request_id": request.request_id,
        "required_role": request.required_role,
        "target": request.target,
        "version": 1,
    }
    return json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


class HumanApprovalGate:
    """Verifies role-bound, expiring, single-use approvals; never runs actions."""

    def __init__(
        self,
        authenticator: Ed25519ProposalAuthenticator,
        *,
        approver_roles: Mapping[str, frozenset[str]],
        clock=None,
        max_ttl_seconds: int = 900,
    ) -> None:
        if not isinstance(authenticator, Ed25519ProposalAuthenticator):
            raise TypeError("authenticator must be an Ed25519ProposalAuthenticator")
        if not authenticator.has_durable_replay_store:
            raise ValueError("human approval requires a durable replay store")
        if not isinstance(approver_roles, Mapping) or not approver_roles:
            raise ValueError("approver_roles must be a non-empty mapping")
        if (not isinstance(max_ttl_seconds, int) or isinstance(max_ttl_seconds, bool)
                or max_ttl_seconds < 1 or max_ttl_seconds > 86400):
            raise ValueError("max_ttl_seconds must be between 1 and 86400")
        if clock is not None and not callable(clock):
            raise TypeError("clock must be callable")
        normalized = {}
        for approver, roles in approver_roles.items():
            if not isinstance(approver, str) or not approver.strip() or len(approver) > 128:
                raise ValueError("approver IDs must be bounded non-empty text")
            if not isinstance(roles, frozenset) or not roles:
                raise ValueError("each approver must have a non-empty immutable role set")
            if any(not isinstance(role, str) or not role.strip() or len(role) > 64 for role in roles):
                raise ValueError("approver roles must be bounded non-empty text")
            normalized[approver] = roles
        self._authenticator = authenticator
        self._approver_roles = normalized
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._max_ttl_seconds = max_ttl_seconds

    def verify(
        self,
        request: HumanApprovalRequest,
        envelope: Ed25519ProposalEnvelope,
    ) -> HumanApprovalDecision:
        def deny(reason: str) -> HumanApprovalDecision:
            return HumanApprovalDecision(False, reason, request_id=getattr(request, "request_id", ""),
                                         execution_authorized=False)
        try:
            manifest = approval_manifest(request)
            created = _parse_aware(request.created_at, "created_at")
            expires = _parse_aware(request.expires_at, "expires_at")
            now = self._clock()
            if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
                return deny("TRUSTED_CLOCK_UNAVAILABLE")
            now = now.astimezone(timezone.utc)
            if (expires - created).total_seconds() > self._max_ttl_seconds:
                return deny("APPROVAL_TTL_EXCEEDS_POLICY")
            if now < created:
                return deny("APPROVAL_REQUEST_NOT_YET_VALID")
            if now >= expires:
                return deny("APPROVAL_REQUEST_EXPIRED")
            if not isinstance(envelope, Ed25519ProposalEnvelope):
                return deny("INVALID_APPROVAL_ENVELOPE")
            roles = self._approver_roles.get(envelope.specialist_id)
            if roles is None:
                return deny("UNTRUSTED_APPROVER")
            if request.required_role not in roles:
                return deny("APPROVER_ROLE_NOT_AUTHORIZED")
            if (envelope.proposal_id != request.request_id
                    or envelope.summary != manifest
                    or envelope.evidence_ids != ("action-sha256:" + request.payload_sha256,)):
                return deny("APPROVAL_NOT_BOUND_TO_REQUEST")
            issued = _parse_aware(envelope.issued_at, "issued_at")
            if issued < created or issued >= expires or issued > now:
                return deny("APPROVAL_SIGNATURE_TIME_OUTSIDE_REQUEST")
            verification = self._authenticator.verify(envelope)
            if not verification.accepted:
                return deny("SIGNATURE_" + verification.reason)
            return HumanApprovalDecision(
                True, "HUMAN_APPROVAL_SIGNATURE_VERIFIED",
                envelope.specialist_id, request.request_id,
                request.payload_sha256, now.isoformat(), False,
            )
        except (TypeError, ValueError, AttributeError, OverflowError):
            return deny("INVALID_APPROVAL_REQUEST")
