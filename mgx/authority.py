"""MGX least-privilege authority policy. This is a policy primitive, not identity authentication."""
from dataclasses import dataclass
from enum import Enum


class Role(str, Enum):
    RESEARCHER = "RESEARCHER"
    COUNCIL_CHAIR = "COUNCIL_CHAIR"
    INDEPENDENT_REVIEWER = "INDEPENDENT_REVIEWER"
    RISK_VETO_OFFICER = "RISK_VETO_OFFICER"
    AUDITOR = "AUDITOR"
    OPERATOR = "OPERATOR"
    OWNER = "OWNER"


class Action(str, Enum):
    READ_RESEARCH = "READ_RESEARCH"
    SUBMIT_EVIDENCE = "SUBMIT_EVIDENCE"
    PROPOSE_DECISION = "PROPOSE_DECISION"
    REQUEST_REVIEW = "REQUEST_REVIEW"
    RECORD_REVIEW = "RECORD_REVIEW"
    APPROVE_RESEARCH = "APPROVE_RESEARCH"
    VETO_RESEARCH = "VETO_RESEARCH"
    SUSPEND_COUNCIL = "SUSPEND_COUNCIL"
    EXPORT_AUDIT = "EXPORT_AUDIT"
    CHANGE_RESEARCH_POLICY = "CHANGE_RESEARCH_POLICY"
    CONNECT_BROKER_ACCOUNT = "CONNECT_BROKER_ACCOUNT"
    CHANGE_RISK_LIMITS = "CHANGE_RISK_LIMITS"
    ENABLE_PAID_SERVICE = "ENABLE_PAID_SERVICE"
    PUBLIC_PUBLISH = "PUBLIC_PUBLISH"
    LIVE_ORDER = "LIVE_ORDER"


@dataclass(frozen=True)
class AuthorityDecision:
    allowed: bool
    reason: str
    requires_owner_approval: bool = False


ROLE_ACTIONS = {
    Role.RESEARCHER: {Action.READ_RESEARCH, Action.SUBMIT_EVIDENCE, Action.PROPOSE_DECISION, Action.REQUEST_REVIEW},
    Role.COUNCIL_CHAIR: {Action.READ_RESEARCH, Action.SUBMIT_EVIDENCE, Action.PROPOSE_DECISION, Action.REQUEST_REVIEW, Action.SUSPEND_COUNCIL},
    Role.INDEPENDENT_REVIEWER: {Action.READ_RESEARCH, Action.RECORD_REVIEW, Action.REQUEST_REVIEW},
    Role.RISK_VETO_OFFICER: {Action.READ_RESEARCH, Action.RECORD_REVIEW, Action.VETO_RESEARCH, Action.SUSPEND_COUNCIL},
    Role.AUDITOR: {Action.READ_RESEARCH, Action.EXPORT_AUDIT, Action.RECORD_REVIEW},
    Role.OPERATOR: {Action.READ_RESEARCH, Action.SUBMIT_EVIDENCE, Action.REQUEST_REVIEW, Action.EXPORT_AUDIT},
    Role.OWNER: set(Action),
}

OWNER_GATED = {
    Action.CONNECT_BROKER_ACCOUNT,
    Action.CHANGE_RISK_LIMITS,
    Action.ENABLE_PAID_SERVICE,
    Action.PUBLIC_PUBLISH,
}


def authorize(role: Role, action: Action, *, explicit_owner_approval: bool = False,
              trusted_approval_verified: bool = False) -> AuthorityDecision:
    if not isinstance(role, Role) or not isinstance(action, Action):
        return AuthorityDecision(False, "unknown_role_or_action")
    if action == Action.LIVE_ORDER:
        return AuthorityDecision(False, "live_orders_disabled_by_system_policy")
    if action in OWNER_GATED:
        if role != Role.OWNER:
            return AuthorityDecision(False, "owner_role_required", True)
        if not explicit_owner_approval or not trusted_approval_verified:
            return AuthorityDecision(False, "trusted_explicit_owner_approval_required", True)
        return AuthorityDecision(True, "owner_approval_verified", True)
    if action not in ROLE_ACTIONS[role]:
        return AuthorityDecision(False, "role_lacks_action_capability")
    return AuthorityDecision(True, "least_privilege_capability_granted")


def role_capabilities(role: Role) -> tuple[str, ...]:
    if not isinstance(role, Role):
        return ()
    return tuple(sorted(action.value for action in ROLE_ACTIONS[role]))
