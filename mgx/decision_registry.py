"""MGX decision and evidence registry backed by the append-only event ledger.

This records claims and review outcomes. It does not authenticate identities,
grant execution permission, or authorize broker/account actions.
"""
from dataclasses import dataclass
from enum import Enum
from typing import Iterable

from mgx.ledger import IntelligenceLedger, LedgerEvent, LedgerValidationError, _utc


class EvidenceKind(str, Enum):
    MARKET_DATA = "MARKET_DATA"
    NEWS = "NEWS"
    BROKER_DOCUMENT = "BROKER_DOCUMENT"
    RESEARCH = "RESEARCH"
    TEST_RESULT = "TEST_RESULT"
    USER_INPUT = "USER_INPUT"
    OTHER = "OTHER"


class DecisionState(str, Enum):
    PROPOSED = "PROPOSED"
    NEEDS_MORE_EVIDENCE = "NEEDS_MORE_EVIDENCE"
    READY_FOR_REVIEW = "READY_FOR_REVIEW"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    SUPERSEDED = "SUPERSEDED"


@dataclass(frozen=True)
class EvidenceRecord:
    evidence_id: str
    subject_id: str
    kind: EvidenceKind
    title: str
    source_ids: tuple[str, ...]
    dataset_id: str
    captured_at_utc: str
    recorded_at_utc: str
    content_hash: str
    quality_status: str
    limitations: tuple[str, ...] = ()


@dataclass(frozen=True)
class DecisionRecord:
    decision_id: str
    subject_id: str
    title: str
    proposal: str
    owner_identity_id: str
    created_at_utc: str
    supporting_evidence_ids: tuple[str, ...]
    contradicting_evidence_ids: tuple[str, ...]
    assumptions: tuple[str, ...]
    alternatives_considered: tuple[str, ...]
    invalidation_conditions: tuple[str, ...]
    state: DecisionState
    latest_review_event_id: str | None = None


@dataclass(frozen=True)
class DecisionReview:
    review_id: str
    decision_id: str
    reviewer_identity_id: str
    reviewer_role: str
    outcome: DecisionState
    rationale: str
    reviewed_at_utc: str
    evidence_ids: tuple[str, ...] = ()


class DecisionRegistryError(ValueError):
    """Raised when a decision/evidence record violates registry policy."""


class DecisionEvidenceRegistry:
    """Typed registry over the existing hash-chained ledger."""

    def __init__(self, ledger: IntelligenceLedger | None = None):
        self.ledger = ledger or IntelligenceLedger()
        if not self.ledger.verify():
            raise DecisionRegistryError("underlying_ledger_invalid")
        self._evidence: dict[str, EvidenceRecord] = {}
        self._decisions: dict[str, DecisionRecord] = {}
        self._reviews: dict[str, DecisionReview] = {}
        self._rebuild()

    @property
    def evidence_records(self) -> tuple[EvidenceRecord, ...]:
        return tuple(self._evidence.values())

    @property
    def decisions(self) -> tuple[DecisionRecord, ...]:
        return tuple(self._decisions.values())

    @property
    def reviews(self) -> tuple[DecisionReview, ...]:
        return tuple(self._reviews.values())

    def _append(self, event_id: str, subject_id: str, at: str, payload: dict) -> LedgerEvent:
        try:
            return self.ledger.append(event_id=event_id, event_type="decision",
                                      subject_id=subject_id, recorded_at_utc=at,
                                      payload=payload)
        except LedgerValidationError as exc:
            raise DecisionRegistryError(str(exc)) from exc

    def _rebuild(self) -> None:
        for event in self.ledger.events:
            payload = event.payload
            kind = payload.get("record_kind")
            if kind == "evidence":
                self._evidence[event.subject_id] = EvidenceRecord(
                    evidence_id=event.event_id, subject_id=event.subject_id,
                    kind=EvidenceKind(payload["kind"]), title=payload["title"],
                    source_ids=tuple(payload["source_ids"]), dataset_id=payload["dataset_id"],
                    captured_at_utc=payload["captured_at_utc"],
                    recorded_at_utc=event.recorded_at_utc, content_hash=payload["content_hash"],
                    quality_status=payload["quality_status"],
                    limitations=tuple(payload.get("limitations", ())))
            elif kind == "decision":
                if payload.get("subject_id") != event.subject_id:
                    raise DecisionRegistryError("decision_event_subject_mismatch")
                self._decisions[event.event_id] = DecisionRecord(
                    decision_id=event.event_id, subject_id=payload["subject_id"],
                    title=payload["title"], proposal=payload["proposal"],
                    owner_identity_id=payload["owner_identity_id"],
                    created_at_utc=event.recorded_at_utc,
                    supporting_evidence_ids=tuple(payload["supporting_evidence_ids"]),
                    contradicting_evidence_ids=tuple(payload["contradicting_evidence_ids"]),
                    assumptions=tuple(payload["assumptions"]),
                    alternatives_considered=tuple(payload["alternatives_considered"]),
                    invalidation_conditions=tuple(payload["invalidation_conditions"]),
                    state=DecisionState(payload.get("initial_state", DecisionState.PROPOSED.value)))
            elif kind == "review":
                if payload.get("decision_id") not in self._decisions:
                    raise DecisionRegistryError("review_event_references_unknown_decision")
                review = DecisionReview(
                    review_id=event.event_id, decision_id=payload["decision_id"],
                    reviewer_identity_id=payload["reviewer_identity_id"],
                    reviewer_role=payload["reviewer_role"],
                    outcome=DecisionState(payload["outcome"]), rationale=payload["rationale"],
                    reviewed_at_utc=event.recorded_at_utc,
                    evidence_ids=tuple(payload.get("evidence_ids", ())))
                self._reviews[review.review_id] = review
                prior = self._decisions.get(review.decision_id)
                if prior:
                    self._decisions[review.decision_id] = DecisionRecord(
                        **{**prior.__dict__, "state": review.outcome,
                           "latest_review_event_id": review.review_id})

    def register_evidence(self, *, evidence_id: str, subject_id: str,
                          kind: EvidenceKind, title: str, source_ids: Iterable[str],
                          dataset_id: str, captured_at_utc: str, recorded_at_utc: str,
                          content_hash: str, quality_status: str,
                          limitations: Iterable[str] = ()) -> EvidenceRecord:
        if not isinstance(kind, EvidenceKind):
            raise DecisionRegistryError("invalid_evidence_kind")
        if not isinstance(source_ids, (tuple, list, set)) or not isinstance(limitations, (tuple, list, set)):
            raise DecisionRegistryError("source_ids_and_limitations_must_be_collections")
        if not isinstance(title, str) or not isinstance(content_hash, str):
            raise DecisionRegistryError("evidence_title_and_hash_must_be_strings")
        sources, limits = tuple(sorted(set(source_ids))), tuple(sorted(set(limitations)))
        if not evidence_id or evidence_id in self._evidence:
            raise DecisionRegistryError("missing_or_duplicate_evidence_id")
        if not subject_id or not title.strip() or not dataset_id or not content_hash:
            raise DecisionRegistryError("evidence_identity_source_or_hash_missing")
        if not sources:
            raise DecisionRegistryError("evidence_requires_source_ids")
        if quality_status not in {"PASS", "REVIEW", "FAIL"}:
            raise DecisionRegistryError("invalid_evidence_quality_status")
        try:
            _utc(captured_at_utc)
            _utc(recorded_at_utc)
        except ValueError as exc:
            raise DecisionRegistryError(str(exc)) from exc
        payload = {"record_kind":"evidence","kind":kind.value,"title":title,
                   "source_ids":list(sources),"dataset_id":dataset_id,
                   "captured_at_utc":captured_at_utc,"content_hash":content_hash,
                   "quality_status":quality_status,"limitations":list(limits)}
        self._append(evidence_id, subject_id, recorded_at_utc, payload)
        record = EvidenceRecord(evidence_id,subject_id,kind,title,sources,dataset_id,
                                 captured_at_utc,recorded_at_utc,content_hash,quality_status,limits)
        self._evidence[evidence_id] = record
        return record

    def record_decision(self, *, decision_id: str, subject_id: str, title: str,
                        proposal: str, owner_identity_id: str, created_at_utc: str,
                        supporting_evidence_ids: Iterable[str],
                        contradicting_evidence_ids: Iterable[str] = (),
                        assumptions: Iterable[str] = (),
                        alternatives_considered: Iterable[str] = (),
                        invalidation_conditions: Iterable[str] = ()) -> DecisionRecord:
        for name, value in (("supporting_evidence_ids", supporting_evidence_ids),
                            ("contradicting_evidence_ids", contradicting_evidence_ids),
                            ("assumptions", assumptions),
                            ("alternatives_considered", alternatives_considered),
                            ("invalidation_conditions", invalidation_conditions)):
            if not isinstance(value, (tuple, list, set)):
                raise DecisionRegistryError(f"{name}_must_be_a_collection")
        support = tuple(sorted(set(supporting_evidence_ids)))
        counter = tuple(sorted(set(contradicting_evidence_ids)))
        assumptions = tuple(assumptions)
        alternatives = tuple(alternatives_considered)
        invalidations = tuple(invalidation_conditions)
        if not decision_id or decision_id in self._decisions:
            raise DecisionRegistryError("missing_or_duplicate_decision_id")
        if not all(isinstance(v, str) and v.strip() for v in (subject_id, title, proposal, owner_identity_id)):
            raise DecisionRegistryError("decision_identity_or_proposal_missing")
        if not support:
            raise DecisionRegistryError("decision_requires_supporting_evidence")
        refs = set(support + counter)
        missing = refs - set(self._evidence)
        if missing:
            raise DecisionRegistryError("unknown_evidence_ids:" + ",".join(sorted(missing)))
        if any(self._evidence[e].subject_id != subject_id for e in refs):
            raise DecisionRegistryError("evidence_subject_mismatch")
        if any(self._evidence[e].quality_status == "FAIL" for e in refs):
            raise DecisionRegistryError("failed_quality_evidence_cannot_support_decision")
        try:
            _utc(created_at_utc)
        except ValueError as exc:
            raise DecisionRegistryError(str(exc)) from exc
        state = (DecisionState.NEEDS_MORE_EVIDENCE
                 if any(self._evidence[e].quality_status == "REVIEW" for e in refs)
                 else DecisionState.PROPOSED)
        payload = {"record_kind":"decision","subject_id":subject_id,"title":title,
                   "proposal":proposal,"owner_identity_id":owner_identity_id,
                   "supporting_evidence_ids":list(support),
                   "contradicting_evidence_ids":list(counter),
                   "assumptions":list(assumptions),"alternatives_considered":list(alternatives),
                   "invalidation_conditions":list(invalidations),"initial_state":state.value}
        self._append(decision_id, subject_id, created_at_utc, payload)
        record = DecisionRecord(decision_id,subject_id,title,proposal,owner_identity_id,
                                created_at_utc,support,counter,assumptions,alternatives,
                                invalidations,state)
        self._decisions[decision_id] = record
        return record

    def review_decision(self, *, review_id: str, decision_id: str,
                        reviewer_identity_id: str, reviewer_role: str,
                        outcome: DecisionState, rationale: str,
                        reviewed_at_utc: str, evidence_ids: Iterable[str] = ()) -> DecisionReview:
        decision = self._decisions.get(decision_id)
        if not decision:
            raise DecisionRegistryError("unknown_decision_id")
        if decision.state in {DecisionState.APPROVED, DecisionState.REJECTED, DecisionState.SUPERSEDED}:
            raise DecisionRegistryError("terminal_decision_state_requires_new_decision")
        if not review_id or review_id in self._reviews:
            raise DecisionRegistryError("missing_or_duplicate_review_id")
        if not isinstance(outcome, DecisionState):
            raise DecisionRegistryError("invalid_review_outcome")
        if not isinstance(rationale, str) or not rationale.strip():
            raise DecisionRegistryError("review_rationale_required")
        if not reviewer_identity_id or reviewer_identity_id == decision.owner_identity_id:
            raise DecisionRegistryError("reviewer_must_be_independent_of_decision_owner")
        if reviewer_role not in {"INDEPENDENT_REVIEWER", "RISK_AUDITOR", "OWNER_FINAL_REVIEW"}:
            raise DecisionRegistryError("reviewer_role_not_permitted")
        if outcome not in {DecisionState.READY_FOR_REVIEW, DecisionState.APPROVED,
                           DecisionState.REJECTED, DecisionState.NEEDS_MORE_EVIDENCE,
                           DecisionState.SUPERSEDED}:
            raise DecisionRegistryError("invalid_review_outcome")
        refs = tuple(sorted(set(evidence_ids)))
        if set(refs) - set(self._evidence):
            raise DecisionRegistryError("review_references_unknown_evidence")
        if any(self._evidence[e].subject_id != decision.subject_id for e in refs):
            raise DecisionRegistryError("review_evidence_subject_mismatch")
        if outcome == DecisionState.APPROVED and reviewer_role != "OWNER_FINAL_REVIEW":
            raise DecisionRegistryError("approval_must_be_recorded_by_owner_final_reviewer")
        try:
            _utc(reviewed_at_utc)
        except ValueError as exc:
            raise DecisionRegistryError(str(exc)) from exc
        payload = {"record_kind":"review","decision_id":decision_id,
                   "reviewer_identity_id":reviewer_identity_id,"reviewer_role":reviewer_role,
                   "outcome":outcome.value,"rationale":rationale,"evidence_ids":list(refs)}
        self._append(review_id, decision.subject_id, reviewed_at_utc, payload)
        review = DecisionReview(review_id,decision_id,reviewer_identity_id,reviewer_role,
                                outcome,rationale,reviewed_at_utc,refs)
        self._reviews[review_id] = review
        self._decisions[decision_id] = DecisionRecord(
            **{**decision.__dict__, "state": outcome, "latest_review_event_id": review_id})
        return review

    def verify(self) -> bool:
        return self.ledger.verify()
