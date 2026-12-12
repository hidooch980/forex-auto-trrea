"""Fail-closed authorization policy; this package has no execution adapters."""
from dataclasses import dataclass
from enum import Enum


class ActionClass(str, Enum):
    ANALYSIS = "analysis"
    READ_ONLY = "read_only"
    SENSITIVE = "sensitive"
    IRREVERSIBLE = "irreversible"
    FINANCIAL_EXECUTION = "financial_execution"
    POLICY_CHANGE = "policy_change"


@dataclass(frozen=True)
class PolicyDecision:
    allowed: bool
    requires_human_approval: bool
    reason: str


def evaluate_action(action: ActionClass, *, human_approved: bool = False) -> PolicyDecision:
    """Authorize only harmless analysis/read-only work; deny sensitive work by default.

    Approval here is a policy input for tests/design only. No authenticated approval
    mechanism or action executor is implemented in this foundation.
    """
    if action in (ActionClass.ANALYSIS, ActionClass.READ_ONLY):
        return PolicyDecision(True, False, "non-mutating action")
    if human_approved:
        return PolicyDecision(False, True, "approval gateway is not implemented")
    return PolicyDecision(False, True, "human approval required; execution is unavailable")
