"""Fail-closed specialist access boundary; metadata checks only, no code sandbox."""
from dataclasses import dataclass
from enum import Enum

from .registry import SpecialistRegistry


class SpecialistOperation(str, Enum):
    READ_EVIDENCE = "READ_EVIDENCE"
    SUBMIT_PROPOSAL = "SUBMIT_PROPOSAL"
    CALL_TOOL = "CALL_TOOL"
    MUTATE_POLICY = "MUTATE_POLICY"
    EXECUTE_ACTION = "EXECUTE_ACTION"


@dataclass(frozen=True)
class SpecialistGrant:
    specialist_name: str
    capabilities: frozenset[str]
    allowed_scopes: frozenset[str]
    allowed_evidence_ids: frozenset[str]

    def __post_init__(self) -> None:
        for name in ("specialist_name",):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} is required")
        for name in ("capabilities", "allowed_scopes", "allowed_evidence_ids"):
            value = getattr(self, name)
            if not isinstance(value, frozenset):
                raise TypeError(f"{name} must be an immutable frozenset")
            if any(not isinstance(item, str) or not item.strip() for item in value):
                raise ValueError(f"{name} must contain non-empty strings")


@dataclass(frozen=True)
class SpecialistRequest:
    specialist_name: str
    operation: SpecialistOperation
    scope: str
    evidence_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class AccessDecision:
    allowed: bool
    reason: str
    permitted_evidence_ids: tuple[str, ...] = ()
    execution_authorized: bool = False


class SpecialistAccessBoundary:
    """Checks declared grants and scopes; it does not isolate Python process execution."""

    def __init__(self, registry: SpecialistRegistry, grants: tuple[SpecialistGrant, ...]) -> None:
        if not isinstance(grants, tuple):
            raise TypeError("grants must be an immutable tuple")
        names = [grant.specialist_name for grant in grants]
        if len(set(names)) != len(names):
            raise ValueError("duplicate specialist grant")
        self._registry = registry
        self._grants = {grant.specialist_name: grant for grant in grants}

    def authorize(self, request: SpecialistRequest) -> AccessDecision:
        if not isinstance(request, SpecialistRequest):
            raise TypeError("request must be a SpecialistRequest")
        try:
            specialist = self._registry.get(request.specialist_name)
        except KeyError:
            return AccessDecision(False, "SPECIALIST_NOT_REGISTERED")
        grant = self._grants.get(request.specialist_name)
        if grant is None:
            return AccessDecision(False, "NO_EXPLICIT_GRANT")
        if not isinstance(request.operation, SpecialistOperation):
            return AccessDecision(False, "UNKNOWN_OPERATION")
        if not isinstance(request.scope, str) or not request.scope.strip():
            return AccessDecision(False, "INVALID_SCOPE")
        if request.scope not in grant.allowed_scopes:
            return AccessDecision(False, "SCOPE_NOT_GRANTED")
        if not isinstance(request.evidence_ids, tuple):
            return AccessDecision(False, "EVIDENCE_IDS_MUST_BE_IMMUTABLE")
        if any(not isinstance(item, str) or not item.strip() for item in request.evidence_ids):
            return AccessDecision(False, "INVALID_EVIDENCE_REFERENCE")
        if len(set(request.evidence_ids)) != len(request.evidence_ids):
            return AccessDecision(False, "DUPLICATE_EVIDENCE_REFERENCE")
        if not set(request.evidence_ids).issubset(grant.allowed_evidence_ids):
            return AccessDecision(False, "EVIDENCE_OUTSIDE_GRANT")
        effective = specialist.capabilities & grant.capabilities
        required = {
            SpecialistOperation.READ_EVIDENCE: "evidence:read",
            SpecialistOperation.SUBMIT_PROPOSAL: "analysis:propose",
        }
        if request.operation not in required:
            return AccessDecision(False, "OPERATION_NOT_IMPLEMENTED_OR_DENIED")
        capability = required[request.operation]
        if capability not in effective:
            return AccessDecision(False, "CAPABILITY_NOT_GRANTED")
        if request.operation == SpecialistOperation.SUBMIT_PROPOSAL and not request.evidence_ids:
            return AccessDecision(False, "PROPOSAL_REQUIRES_EVIDENCE_REFERENCES")
        return AccessDecision(
            True, "AUTHORIZED_WITHIN_DECLARED_SCOPE",
            tuple(sorted(request.evidence_ids)), False,
        )

    def grant_names(self) -> tuple[str, ...]:
        return tuple(sorted(self._grants))
