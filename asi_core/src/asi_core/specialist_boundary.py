"""Fail-closed specialist access boundary; metadata checks only, no code sandbox."""
from dataclasses import dataclass
from enum import Enum

from .registry import SpecialistRegistry
from .orchestrator import SpecialistProposal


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
        if not isinstance(registry, SpecialistRegistry):
            raise TypeError("registry must be a SpecialistRegistry")
        if not isinstance(grants, tuple):
            raise TypeError("grants must be an immutable tuple")
        if any(not isinstance(grant, SpecialistGrant) for grant in grants):
            raise TypeError("every grant must be a SpecialistGrant")
        names = [grant.specialist_name for grant in grants]
        if len(set(names)) != len(names):
            raise ValueError("duplicate specialist grant")
        for grant in grants:
            try:
                specialist = registry.get(grant.specialist_name)
            except KeyError as exc:
                raise ValueError("grant references an unregistered specialist") from exc
            if not grant.capabilities.issubset(specialist.capabilities):
                raise ValueError("grant cannot exceed registered specialist capabilities")
        self._registry = registry
        self._grants = {grant.specialist_name: grant for grant in grants}

    def authorize(self, request: SpecialistRequest) -> AccessDecision:
        if not isinstance(request, SpecialistRequest):
            raise TypeError("request must be a SpecialistRequest")
        if not isinstance(request.specialist_name, str) or not request.specialist_name.strip():
            return AccessDecision(False, "INVALID_SPECIALIST_NAME")
        try:
            specialist = self._registry.get(request.specialist_name)
        except KeyError:
            return AccessDecision(False, "SPECIALIST_NOT_REGISTERED")
        grant = self._grants.get(request.specialist_name)
        if grant is None:
            return AccessDecision(False, "NO_EXPLICIT_GRANT")
        if not isinstance(request.operation, SpecialistOperation):
            return AccessDecision(False, "UNKNOWN_OPERATION")
        if (not isinstance(request.scope, str) or not request.scope.strip()
                or len(request.scope) > 256):
            return AccessDecision(False, "INVALID_SCOPE")
        if request.scope not in grant.allowed_scopes:
            return AccessDecision(False, "SCOPE_NOT_GRANTED")
        if not isinstance(request.evidence_ids, tuple):
            return AccessDecision(False, "EVIDENCE_IDS_MUST_BE_IMMUTABLE")
        if any(not isinstance(item, str) or not item.strip() or len(item) > 256
               for item in request.evidence_ids):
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

    def validate_proposal(
        self,
        specialist_name: str,
        proposal: SpecialistProposal,
        *,
        max_summary_chars: int = 2000,
        max_evidence_refs: int = 32,
    ) -> AccessDecision:
        """Validate an untrusted proposal envelope; never execute its contents."""
        if not isinstance(proposal, SpecialistProposal):
            return AccessDecision(False, "INVALID_PROPOSAL_TYPE")
        if not isinstance(specialist_name, str) or not specialist_name.strip():
            return AccessDecision(False, "INVALID_SPECIALIST_NAME")
        if proposal.specialist != specialist_name:
            return AccessDecision(False, "SPECIALIST_IDENTITY_MISMATCH")
        grant = self._grants.get(specialist_name)
        if grant is None:
            return AccessDecision(False, "NO_EXPLICIT_GRANT")
        if not isinstance(proposal.summary, str) or not proposal.summary.strip():
            return AccessDecision(False, "EMPTY_PROPOSAL_SUMMARY")
        if (
            not isinstance(proposal.uncertainty, str) or len(proposal.uncertainty) > 128
            or not isinstance(proposal.disposition, str) or len(proposal.disposition) > 128
        ):
            return AccessDecision(False, "INVALID_PROPOSAL_METADATA")
        if (not isinstance(max_summary_chars, int) or isinstance(max_summary_chars, bool)
                or max_summary_chars < 1):
            return AccessDecision(False, "INVALID_SUMMARY_LIMIT")
        if (not isinstance(max_evidence_refs, int) or isinstance(max_evidence_refs, bool)
                or max_evidence_refs < 1):
            return AccessDecision(False, "INVALID_EVIDENCE_LIMIT")
        if len(proposal.summary) > max_summary_chars:
            return AccessDecision(False, "PROPOSAL_SUMMARY_TOO_LARGE")
        if not isinstance(proposal.evidence_ids, tuple):
            return AccessDecision(False, "EVIDENCE_IDS_MUST_BE_IMMUTABLE")
        if len(proposal.evidence_ids) > max_evidence_refs:
            return AccessDecision(False, "TOO_MANY_EVIDENCE_REFERENCES")
        if any(not isinstance(item, str) or not item.strip() or len(item) > 256
               for item in proposal.evidence_ids):
            return AccessDecision(False, "INVALID_EVIDENCE_REFERENCE")
        if len(set(proposal.evidence_ids)) != len(proposal.evidence_ids):
            return AccessDecision(False, "DUPLICATE_EVIDENCE_REFERENCE")
        if not set(proposal.evidence_ids).issubset(grant.allowed_evidence_ids):
            return AccessDecision(False, "EVIDENCE_OUTSIDE_GRANT")
        if not proposal.evidence_ids:
            return AccessDecision(False, "PROPOSAL_REQUIRES_EVIDENCE_REFERENCES")
        return AccessDecision(
            True, "PROPOSAL_ENVELOPE_VALIDATED",
            tuple(sorted(proposal.evidence_ids)), False,
        )

    def grant_names(self) -> tuple[str, ...]:
        return tuple(sorted(self._grants))
