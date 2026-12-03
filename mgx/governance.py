"""Research governance guardrails for MGX.

This is a policy contract and testable library. It is not yet wired into any
broker execution path; the repository remains research-only.
"""
from dataclasses import dataclass
from enum import Enum


class Action(str, Enum):
    RESEARCH = "research"
    INTERNAL_REPORT = "internal_report"
    EXTERNAL_PUBLICATION = "external_publication"
    PAID_SUBSCRIPTION = "paid_subscription"
    SENSITIVE_ACCOUNT_CONNECT = "sensitive_account_connect"
    CHANGE_RISK_LIMIT = "change_risk_limit"
    LIVE_ORDER = "live_order"


@dataclass(frozen=True)
class AuthorizationContext:
    human_approved: bool = False
    live_execution_enabled: bool = False


@dataclass(frozen=True)
class AuthorizationResult:
    allowed: bool
    reason: str


_SENSITIVE = {
    Action.EXTERNAL_PUBLICATION,
    Action.PAID_SUBSCRIPTION,
    Action.SENSITIVE_ACCOUNT_CONNECT,
    Action.CHANGE_RISK_LIMIT,
}


def authorize_action(action: Action, context: AuthorizationContext) -> AuthorizationResult:
    """Fail closed for sensitive actions and always block live orders by default."""
    if not isinstance(action, Action):
        return AuthorizationResult(False, "unknown action type")
    if action == Action.LIVE_ORDER:
        if not context.live_execution_enabled:
            return AuthorizationResult(False, "live execution is disabled by policy")
        if not context.human_approved:
            return AuthorizationResult(False, "explicit human approval is required")
        return AuthorizationResult(False, "live order path is not implemented in MGX research foundation")
    if action in _SENSITIVE and not context.human_approved:
        return AuthorizationResult(False, "explicit human approval is required")
    return AuthorizationResult(True, "permitted within research-only scope")
