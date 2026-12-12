"""Append-only episodic memory with replayable in-memory snapshots."""
from dataclasses import dataclass
from datetime import datetime
from threading import RLock
from typing import Iterable

from .ledger import EvidenceLedger


OUTCOMES = frozenset({"SUCCESS", "FAILURE", "INCONCLUSIVE", "WAIT"})


@dataclass(frozen=True)
class MemoryEpisode:
    episode_id: str
    occurred_at: str
    topic: str
    summary: str
    outcome: str
    evidence_ids: tuple[str, ...]
    failure_reasons: tuple[str, ...] = ()
    tags: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        for name in ("episode_id", "topic", "summary", "occurred_at", "outcome"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} is required")
        limits = {"episode_id": 128, "topic": 128, "summary": 4000, "occurred_at": 64}
        if any(len(getattr(self, name)) > limit for name, limit in limits.items()):
            raise ValueError("episode metadata exceeds configured field bounds")
        if self.outcome not in OUTCOMES:
            raise ValueError("unsupported episode outcome")
        try:
            parsed = datetime.fromisoformat(self.occurred_at.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError("occurred_at must be a valid ISO-8601 timestamp") from exc
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError("occurred_at must include a timezone")
        for field_name in ("evidence_ids", "failure_reasons", "tags"):
            values = getattr(self, field_name)
            if not isinstance(values, tuple):
                raise TypeError(f"{field_name} must be an immutable tuple")
            if any(not isinstance(value, str) or not value.strip() for value in values):
                raise ValueError(f"{field_name} entries must be non-empty strings")
            max_count, max_length = {
                "evidence_ids": (128, 256),
                "failure_reasons": (16, 512),
                "tags": (32, 64),
            }[field_name]
            if len(values) > max_count or any(len(value) > max_length for value in values):
                raise ValueError(f"{field_name} exceeds configured bounds")
            if len(set(values)) != len(values):
                raise ValueError(f"{field_name} entries must be unique")
        if self.outcome == "FAILURE" and not self.failure_reasons:
            raise ValueError("failure episodes require at least one recorded reason")
        if self.outcome != "FAILURE" and self.failure_reasons:
            raise ValueError("failure reasons are only valid for FAILURE episodes")


@dataclass(frozen=True)
class MemorySnapshot:
    version: int
    episode_count: int
    head_hash: str


class EpisodicMemory:
    """Bounded append-only memory. Snapshots provide read views, never destructive rollback."""

    def __init__(self, *, max_episodes: int = 10000) -> None:
        if (not isinstance(max_episodes, int) or isinstance(max_episodes, bool)
                or max_episodes < 1 or max_episodes > 100000):
            raise ValueError("max_episodes must be an integer from 1 to 100000")
        self._max_episodes = max_episodes
        self._episodes: list[MemoryEpisode] = []
        self._ids: set[str] = set()
        self._ledger = EvidenceLedger()
        self._lock = RLock()

    def append(self, episode: MemoryEpisode, *, available_evidence_ids: Iterable[str]) -> MemoryEpisode:
        if not isinstance(episode, MemoryEpisode):
            raise TypeError("episode must be a MemoryEpisode")
        if isinstance(available_evidence_ids, (str, bytes)):
            raise TypeError("available_evidence_ids must be an iterable of IDs, not text")
        try:
            available = set(available_evidence_ids)
        except (TypeError, ValueError) as exc:
            raise TypeError("available_evidence_ids must be an iterable of strings") from exc
        if any(not isinstance(value, str) or not value.strip() for value in available):
            raise ValueError("available evidence IDs must be non-empty strings")
        with self._lock:
            if episode.episode_id in self._ids:
                raise ValueError("duplicate episode id")
            if len(self._episodes) >= self._max_episodes:
                raise ValueError("memory capacity reached")
            missing = sorted(set(episode.evidence_ids) - available)
            if missing:
                raise ValueError("episode references unavailable evidence: " + ", ".join(missing))
            payload = {
                "episode_id": episode.episode_id,
                "occurred_at": episode.occurred_at,
                "topic": episode.topic,
                "summary": episode.summary,
                "outcome": episode.outcome,
                "evidence_ids": list(episode.evidence_ids),
                "failure_reasons": list(episode.failure_reasons),
                "tags": list(episode.tags),
            }
            self._ledger.append("episode_recorded", payload)
            self._episodes.append(episode)
            self._ids.add(episode.episode_id)
            return episode

    def snapshot(self) -> MemorySnapshot:
        with self._lock:
            events = self._ledger.events
            head = events[-1].event_hash if events else "0" * 64
            return MemorySnapshot(1, len(events), head)

    def read_snapshot(self, snapshot: MemorySnapshot) -> tuple[MemoryEpisode, ...]:
        if not isinstance(snapshot, MemorySnapshot):
            raise TypeError("snapshot must be a MemorySnapshot")
        with self._lock:
            if (snapshot.version != 1 or not isinstance(snapshot.episode_count, int)
                    or isinstance(snapshot.episode_count, bool) or snapshot.episode_count < 0):
                raise ValueError("unsupported memory snapshot")
            if snapshot.episode_count > len(self._episodes):
                raise ValueError("snapshot is from a future memory state")
            events = self._ledger.events
            expected_hash = (
                events[snapshot.episode_count - 1].event_hash
                if snapshot.episode_count else "0" * 64
            )
            if snapshot.head_hash != expected_hash:
                raise ValueError("snapshot does not match this memory history")
            if not self._ledger.verify():
                raise ValueError("memory ledger integrity check failed")
            return tuple(self._episodes[:snapshot.episode_count])

    def replay(
        self,
        *,
        topic: str | None = None,
        tag: str | None = None,
        outcome: str | None = None,
        limit: int = 100,
    ) -> tuple[MemoryEpisode, ...]:
        if (not isinstance(limit, int) or isinstance(limit, bool)
                or limit < 1 or limit > self._max_episodes):
            raise ValueError("replay limit is outside configured bounds")
        for name, value in (("topic", topic), ("tag", tag), ("outcome", outcome)):
            if value is not None and not isinstance(value, str):
                raise TypeError(f"{name} filter must be text")
        if outcome is not None and outcome not in OUTCOMES:
            raise ValueError("unsupported outcome filter")
        with self._lock:
            matches = [
                item for item in self._episodes
                if (topic is None or item.topic == topic)
                and (tag is None or tag in item.tags)
                and (outcome is None or item.outcome == outcome)
            ]
            return tuple(matches[-limit:])

    def verify(self) -> bool:
        with self._lock:
            events = self._ledger.events
            return (
                self._ledger.verify()
                and len(events) == len(self._episodes)
                and all(event.event_type == "episode_recorded" for event in events)
                and len(self._ids) == len(self._episodes)
            )

    @property
    def episode_count(self) -> int:
        with self._lock:
            return len(self._episodes)
