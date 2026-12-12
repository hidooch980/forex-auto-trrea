"""Append-only review corrections and exact-match error recurrence warnings.

This module records human-supplied assessments; it does not infer causality.
"""
from dataclasses import dataclass
from enum import Enum
from threading import RLock
from typing import Iterable

from .episodic_memory import EpisodicMemory
from .ledger import EvidenceLedger


class CauseAssessment(str, Enum):
    UNKNOWN = "UNKNOWN"
    PLAUSIBLE = "PLAUSIBLE"
    CONFLICTED = "CONFLICTED"
    REVIEWED_SUPPORTED = "REVIEWED_SUPPORTED"


@dataclass(frozen=True)
class LearningCorrection:
    correction_id: str
    episode_id: str
    reviewer_id: str
    assessment: CauseAssessment
    rationale: str
    evidence_ids: tuple[str, ...]
    supersedes_correction_id: str | None = None

    def __post_init__(self) -> None:
        for name in ("correction_id", "episode_id", "reviewer_id", "rationale"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} is required")
        limits = {
            "correction_id": 128, "episode_id": 128,
            "reviewer_id": 128, "rationale": 2000,
        }
        if any(len(getattr(self, name)) > limit for name, limit in limits.items()):
            raise ValueError("correction metadata exceeds configured bounds")
        if not isinstance(self.assessment, CauseAssessment):
            raise ValueError("assessment must be a CauseAssessment")
        if not isinstance(self.evidence_ids, tuple):
            raise TypeError("evidence_ids must be an immutable tuple")
        if (len(self.evidence_ids) > 128
                or any(not isinstance(item, str) or not item.strip() or len(item) > 256
                       for item in self.evidence_ids)):
            raise ValueError("evidence_ids must contain non-empty bounded strings")
        if len(set(self.evidence_ids)) != len(self.evidence_ids):
            raise ValueError("evidence_ids must be unique")
        if (self.supersedes_correction_id is not None
                and (not isinstance(self.supersedes_correction_id, str)
                     or not self.supersedes_correction_id.strip())):
            raise ValueError("supersedes_correction_id must be non-empty when supplied")
        if self.supersedes_correction_id == self.correction_id:
            raise ValueError("a correction cannot supersede itself")


@dataclass(frozen=True)
class ErrorWarning:
    error_code: str
    matching_episode_ids: tuple[str, ...]
    occurrence_count: int
    message: str


class CorrectionJournal:
    """Immutable correction history; a correction never edits its original episode."""

    def __init__(self) -> None:
        self._items: list[LearningCorrection] = []
        self._ids: set[str] = set()
        self._ledger = EvidenceLedger()
        self._lock = RLock()

    def append(
        self,
        correction: LearningCorrection,
        *,
        memory: EpisodicMemory,
        available_evidence_ids: Iterable[str],
    ) -> LearningCorrection:
        if not isinstance(correction, LearningCorrection):
            raise TypeError("correction must be a LearningCorrection")
        if not isinstance(memory, EpisodicMemory):
            raise TypeError("memory must be an EpisodicMemory")
        if not memory.verify():
            raise ValueError("source episodic memory failed integrity verification")
        if isinstance(available_evidence_ids, (str, bytes)):
            raise TypeError("available_evidence_ids must be an iterable of IDs, not text")
        try:
            available = set(available_evidence_ids)
        except (TypeError, ValueError) as exc:
            raise TypeError("available_evidence_ids must be an iterable of strings") from exc
        if any(not isinstance(value, str) or not value.strip() for value in available):
            raise ValueError("available evidence IDs must be non-empty strings")
        with self._lock:
            if correction.correction_id in self._ids:
                raise ValueError("duplicate correction id")
            episode_ids = {
                item.episode_id for item in memory.replay(limit=memory.episode_count or 1)
            }
            if correction.episode_id not in episode_ids:
                raise ValueError("correction must reference an existing memory episode")
            if correction.supersedes_correction_id is not None:
                prior = next(
                    (item for item in self._items
                     if item.correction_id == correction.supersedes_correction_id),
                    None,
                )
                if prior is None or prior.episode_id != correction.episode_id:
                    raise ValueError("superseded correction must exist and reference the same episode")
                if any(item.supersedes_correction_id == prior.correction_id for item in self._items):
                    raise ValueError("a correction can be superseded only once")
            missing = sorted(set(correction.evidence_ids) - available)
            if missing:
                raise ValueError("correction references unavailable evidence: " + ", ".join(missing))
            self._ledger.append("learning_correction_recorded", {
                "correction_id": correction.correction_id,
                "episode_id": correction.episode_id,
                "reviewer_id": correction.reviewer_id,
                "assessment": correction.assessment.value,
                "rationale": correction.rationale,
                "evidence_ids": list(correction.evidence_ids),
                "supersedes_correction_id": correction.supersedes_correction_id,
            })
            self._items.append(correction)
            self._ids.add(correction.correction_id)
            return correction

    def history(self, episode_id: str) -> tuple[LearningCorrection, ...]:
        if not isinstance(episode_id, str) or not episode_id.strip():
            raise ValueError("episode_id is required")
        with self._lock:
            return tuple(item for item in self._items if item.episode_id == episode_id)

    def verify(self) -> bool:
        with self._lock:
            events = self._ledger.events
            return (
                self._ledger.verify()
                and len(events) == len(self._items)
                and len(self._ids) == len(self._items)
            )


def find_repeated_errors(memory: EpisodicMemory, error_code: str) -> ErrorWarning:
    """Return exact-string matches only; this is a warning, not a causal diagnosis."""
    if not isinstance(memory, EpisodicMemory):
        raise TypeError("memory must be an EpisodicMemory")
    if not isinstance(error_code, str) or not error_code.strip():
        raise ValueError("error_code is required")
    matches = tuple(
        item.episode_id for item in memory.replay(outcome="FAILURE", limit=memory.episode_count or 1)
        if error_code in item.failure_reasons
    )
    return ErrorWarning(
        error_code, matches, len(matches),
        "Previously recorded exact-match error; review context and evidence before drawing conclusions."
        if matches else "No exact-match error is recorded in the available episodic memory.",
    )
