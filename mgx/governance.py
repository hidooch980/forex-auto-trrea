"""Fail-closed authorization policy for MGX research foundations.

Approval evidence is untrusted until an application supplies a trusted
approval_verifier. This module is not wired into every legacy action path.
Live orders are unconditionally denied in this foundation.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Callable


class Action(str, Enum):
    RESEARCH = "research"
    INTERNAL_REPORT = "internal_report"
    EXTERNAL_PUBLICATION = "external_publication"
    PAID_SUBSCRIPTION = "paid_subscription"
    SENSITIVE_ACCOUNT_CONNECT = "sensitive_account_connect"
    CHANGE_RISK_LIMIT = "change_risk_limit"
    LIVE_ORDER = "live_order"


@dataclass(frozen=True)
class ApprovalEvidence:
    """An action-scoped approval assertion supplied by a trusted app boundary."""
    approval_id: str
    action: Action
    approver_id: str
    issued_at_utc: str
    expires_at_utc: str


@dataclass(frozen=True)
class AuthorizationContext:
    approval: ApprovalEvidence | None = None


@dataclass(frozen=True)
class AuthorizationResult:
    allowed: bool
    reason: str


ApprovalVerifier = Callable[[ApprovalEvidence], bool]

_SENSITIVE = {
    Action.EXTERNAL_PUBLICATION,
    Action.PAID_SUBSCRIPTION,
    Action.SENSITIVE_ACCOUNT_CONNECT,
    Action.CHANGE_RISK_LIMIT,
}


def _parse_utc(value: str) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        return None
    return parsed.astimezone(timezone.utc)


def _valid_approval(
    action: Action,
    evidence: ApprovalEvidence | None,
    now_utc: str | None,
    verifier: ApprovalVerifier | None,
) -> tuple[bool, str]:
    if evidence is None:
        return False, "action-scoped human approval is required"
    if not isinstance(evidence, ApprovalEvidence):
        return False, "approval evidence has an invalid type"
    if evidence.action != action:
        return False, "approval scope does not match requested action"
    if not all(isinstance(value, str) and value.strip() for value in (
        evidence.approval_id, evidence.approver_id
    )):
        return False, "approval identity is incomplete"
    now = _parse_utc(now_utc) if now_utc is not None else None
    issued = _parse_utc(evidence.issued_at_utc)
    expires = _parse_utc(evidence.expires_at_utc)
    if now is None or issued is None or expires is None:
        return False, "approval timestamps must be explicit UTC timestamps"
    if expires <= issued:
        return False, "approval expiry must be later than issue time"
    if issued > now:
        return False, "approval is not yet valid"
    if now >= expires:
        return False, "approval has expired"
    if verifier is None:
        return False, "no trusted approval verifier is configured"
    try:
        verified = verifier(evidence) is True
    except Exception:
        verified = False
    if not verified:
        return False, "approval signature or authority could not be verified"
    return True, "verified, scoped human approval"


def authorize_action(
    action: Action,
    context: AuthorizationContext,
    *,
    now_utc: str | None = None,
    approval_verifier: ApprovalVerifier | None = None,
) -> AuthorizationResult:
    """Authorize only explicitly permitted research actions; fail closed."""
    if not isinstance(action, Action):
        return AuthorizationResult(False, "unknown action type")
    if not isinstance(context, AuthorizationContext):
        return AuthorizationResult(False, "invalid authorization context")

    if action == Action.LIVE_ORDER:
        return AuthorizationResult(False, "live order path is not implemented and remains disabled")

    if action not in _SENSITIVE:
        return AuthorizationResult(True, "permitted within research-only scope")

    valid, reason = _valid_approval(
        action, context.approval, now_utc, approval_verifier
    )
    return AuthorizationResult(valid, reason)
