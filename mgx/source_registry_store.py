"""Persistent, replayable source registry and offline data-health observations.

All writes use the existing Phase3 append-only SQLite journal. This module
stores configuration and caller-supplied observations only: it does not fetch
providers, hold credentials, or claim continuous monitoring.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from enum import Enum
import hashlib
import json
import re
from typing import Any

from mgx.gfimac import CostClass, SourceContract, SourceStatus, _utc
from mgx.phase3_runtime import Phase3Journal


class SourceRegistryStoreError(ValueError):
    """Invalid source revision, observation, or journal state."""


class HealthState(str, Enum):
    UNKNOWN = "UNKNOWN"
    HEALTHY = "HEALTHY"
    LATE = "LATE"
    FAILED = "FAILED"
    DISABLED = "DISABLED"


@dataclass(frozen=True)
class SourceRevision:
    source_id: str
    revision: int
    contract: SourceContract
    event_sequence: int


@dataclass(frozen=True)
class HealthObservation:
    observation_id: str
    source_id: str
    observed_at_utc: str
    outcome: str
    latency_ms: int | None = None
    error_code: str | None = None

    def validate(self) -> None:
        for name in ("observation_id", "source_id"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip() or len(value) > 160:
                raise SourceRegistryStoreError(f"{name}_required")
        _utc(self.observed_at_utc, "observed_at_utc")
        if self.outcome not in ("SUCCESS", "FAILURE"):
            raise SourceRegistryStoreError("outcome_must_be_SUCCESS_or_FAILURE")
        if self.latency_ms is not None and (
            isinstance(self.latency_ms, bool) or not isinstance(self.latency_ms, int)
            or self.latency_ms < 0
        ):
            raise SourceRegistryStoreError("latency_ms_must_be_nonnegative_integer")
        if self.error_code is not None and (
            not isinstance(self.error_code, str)
            or re.fullmatch(r"[A-Z0-9_]{1,80}", self.error_code) is None
        ):
            raise SourceRegistryStoreError("error_code_must_be_a_safe_code")
        if self.outcome == "SUCCESS" and self.error_code is not None:
            raise SourceRegistryStoreError("successful_observation_cannot_have_error_code")


@dataclass(frozen=True)
class SourceHealth:
    source_id: str
    state: HealthState
    last_observed_at_utc: str | None
    last_success_at_utc: str | None
    consecutive_failures: int
    last_latency_ms: int | None
    observation_count: int
    as_of_utc: str


def _contract_payload(source: SourceContract) -> dict[str, Any]:
    source.validate()
    if not isinstance(source.source_id, str) or len(source.source_id) > 160:
        raise SourceRegistryStoreError("source_id_must_be_nonempty_up_to_160_chars")
    if source.status is SourceStatus.CONNECTED:
        raise SourceRegistryStoreError("connected_status_requires_verified_provider_adapter")
    if source.auth_method.strip().lower() not in {
        "none", "api_key", "oauth2", "mtls", "signed_request", "other", "unknown",
    }:
        raise SourceRegistryStoreError("auth_method_must_be_a_nonsecret_method_label")
    payload = asdict(source)
    payload["cost_class"] = source.cost_class.value
    payload["status"] = source.status.value
    return payload


def _contract_from_payload(payload: dict[str, Any]) -> SourceContract:
    values = dict(payload)
    values["data_categories"] = tuple(values["data_categories"])
    values["coverage"] = tuple(values["coverage"])
    values["cost_class"] = CostClass(values["cost_class"])
    values["status"] = SourceStatus(values["status"])
    values["data_categories"] = tuple(values["data_categories"])
    values["coverage"] = tuple(values["coverage"])
    source = SourceContract(**values)
    source.validate()
    return source


def _stable_event_key(namespace: str, *parts: str) -> str:
    material = json.dumps(list(parts), ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return f"{namespace}:{hashlib.sha256(material).hexdigest()}"


class PersistentSourceRegistry:
    """Append-only source catalogue backed by Phase3Journal event replay.

    A deterministic idempotency key per source/revision makes concurrent
    attempts at the same revision atomic: an identical retry returns the
    original event; a different payload conflicts. Revisions must be contiguous.
    """

    def __init__(self, journal: Phase3Journal):
        if not isinstance(journal, Phase3Journal):
            raise TypeError("journal must be a Phase3Journal")
        self.journal = journal

    def _events(self):
        if not self.journal.verify():
            raise SourceRegistryStoreError("journal_integrity_failed")
        rows = []
        cursor = 0
        while True:
            page = self.journal.list_events(after_sequence=cursor, limit=1000)
            if not page:
                break
            rows.extend(page)
            cursor = page[-1].sequence
            if len(page) < 1000:
                break
        return tuple(rows)

    def revisions(self, source_id: str) -> tuple[SourceRevision, ...]:
        if not isinstance(source_id, str) or not source_id.strip():
            raise SourceRegistryStoreError("source_id_required")
        events = [
            event for event in self._events()
            if event.event_type in ("source_registered", "source_revised")
            and event.subject_id == source_id
        ]
        result: list[SourceRevision] = []
        expected = 1
        for event in events:
            payload = event.payload
            revision = payload.get("revision")
            previous = payload.get("previous_revision")
            if revision != expected or previous != expected - 1:
                raise SourceRegistryStoreError("source_revision_history_invalid")
            contract = _contract_from_payload(payload.get("contract", {}))
            if contract.source_id != source_id:
                raise SourceRegistryStoreError("source_revision_identity_mismatch")
            result.append(SourceRevision(source_id, revision, contract, event.sequence))
            expected += 1
        return tuple(result)

    def register(self, source: SourceContract, *, actor_ref: str,
                 recorded_at_utc: str) -> SourceRevision:
        source.validate()
        if self.revisions(source.source_id):
            raise SourceRegistryStoreError("source_already_registered_use_revision")
        return self._append_revision(source, revision=1, previous_revision=0,
                                     event_type="source_registered",
                                     actor_ref=actor_ref, recorded_at_utc=recorded_at_utc)

    def revise(self, source: SourceContract, *, expected_revision: int,
               actor_ref: str, recorded_at_utc: str) -> SourceRevision:
        source.validate()
        if isinstance(expected_revision, bool) or not isinstance(expected_revision, int) or expected_revision < 1:
            raise SourceRegistryStoreError("expected_revision_must_be_positive_integer")
        history = self.revisions(source.source_id)
        current = history[-1].revision if history else 0
        if current == expected_revision + 1:
            if _contract_payload(history[-1].contract) == _contract_payload(source):
                return history[-1]
            raise SourceRegistryStoreError("source_revision_idempotency_conflict")
        if current != expected_revision:
            raise SourceRegistryStoreError("source_revision_precondition_failed")
        return self._append_revision(source, revision=current + 1,
                                     previous_revision=current,
                                     event_type="source_revised",
                                     actor_ref=actor_ref, recorded_at_utc=recorded_at_utc)

    def _append_revision(self, source: SourceContract, *, revision: int,
                         previous_revision: int, event_type: str,
                         actor_ref: str, recorded_at_utc: str) -> SourceRevision:
        revision_key = _stable_event_key("source-registry", source.source_id, str(revision))
        self.journal.append(
            event_id=revision_key,
            event_type=event_type, subject_id=source.source_id,
            actor_ref=actor_ref, recorded_at_utc=recorded_at_utc,
            idempotency_key=revision_key,
            payload={"revision": revision, "previous_revision": previous_revision,
                     "contract": _contract_payload(source)},
        )
        history = self.revisions(source.source_id)
        if not history or history[-1].revision != revision:
            raise SourceRegistryStoreError("source_revision_append_not_visible")
        return history[-1]

    def get(self, source_id: str) -> SourceRevision:
        history = self.revisions(source_id)
        if not history:
            raise SourceRegistryStoreError("source_not_registered")
        return history[-1]

    def snapshot(self) -> tuple[SourceRevision, ...]:
        source_ids = sorted({
            event.subject_id for event in self._events()
            if event.event_type in ("source_registered", "source_revised")
        })
        return tuple(self.get(source_id) for source_id in source_ids)

    def observe(self, observation: HealthObservation, *, actor_ref: str) -> HealthObservation:
        observation.validate()
        self.get(observation.source_id)
        observation_key = _stable_event_key(
            "source-health", observation.source_id, observation.observation_id,
        )
        self.journal.append(
            event_id=observation_key,
            event_type="source_health_observation",
            subject_id=observation.source_id, actor_ref=actor_ref,
            recorded_at_utc=observation.observed_at_utc,
            idempotency_key=observation_key,
            payload=asdict(observation),
        )
        return observation

    def health(self, source_id: str, *, as_of_utc: str) -> SourceHealth:
        source = self.get(source_id).contract
        now = _utc(as_of_utc, "as_of_utc")
        observations = []
        for event in self._events():
            if event.event_type != "source_health_observation" or event.subject_id != source_id:
                continue
            row = HealthObservation(**event.payload)
            row.validate()
            observed = _utc(row.observed_at_utc, "observed_at_utc")
            if observed > now:
                raise SourceRegistryStoreError("future_health_observation")
            observations.append((observed, event.sequence, row))
        observations.sort(key=lambda item: (item[0], item[1]))
        last = observations[-1][2] if observations else None
        successes = [row for _, _, row in observations if row.outcome == "SUCCESS"]
        last_success = successes[-1] if successes else None
        failures = 0
        for _, _, row in reversed(observations):
            if row.outcome != "FAILURE":
                break
            failures += 1
        if source.status is SourceStatus.DISABLED:
            state = HealthState.DISABLED
        elif last is None:
            state = HealthState.UNKNOWN
        elif last.outcome == "FAILURE":
            state = HealthState.FAILED
        elif (now - _utc(last.observed_at_utc, "observed_at_utc")).total_seconds() > source.update_cadence_seconds * 2:
            state = HealthState.LATE
        else:
            state = HealthState.HEALTHY
        return SourceHealth(
            source_id, state, last.observed_at_utc if last else None,
            last_success.observed_at_utc if last_success else None,
            failures, last.latency_ms if last else None, len(observations),
            now.isoformat().replace("+00:00", "Z"),
        )
