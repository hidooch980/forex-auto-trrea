"""Deterministic, offline provider outage and retry policy primitives.

This module does not perform I/O, sleep, schedule retries, or probe providers.
A runtime may consume these decisions only after an approved provider adapter
and operational scheduler exist. All decisions are explicit and fail closed.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum
import math


class ProviderResilienceError(ValueError):
    """Invalid retry or circuit-breaker policy input."""


class CircuitState(str, Enum):
    CLOSED = "CLOSED"
    OPEN = "OPEN"
    HALF_OPEN = "HALF_OPEN"


@dataclass(frozen=True)
class RetryPolicy:
    max_attempts: int = 4
    base_delay_seconds: float = 1.0
    max_delay_seconds: float = 30.0
    jitter_fraction: float = 0.0

    def validate(self) -> None:
        if isinstance(self.max_attempts, bool) or not isinstance(self.max_attempts, int) or not 1 <= self.max_attempts <= 20:
            raise ProviderResilienceError("max_attempts_must_be_1_to_20")
        for name in ("base_delay_seconds", "max_delay_seconds", "jitter_fraction"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
                raise ProviderResilienceError(f"{name}_must_be_finite_number")
        if self.base_delay_seconds <= 0 or self.max_delay_seconds < self.base_delay_seconds:
            raise ProviderResilienceError("retry_delay_bounds_invalid")
        if not 0 <= self.jitter_fraction <= 0.5:
            raise ProviderResilienceError("jitter_fraction_must_be_between_0_and_0_5")


@dataclass(frozen=True)
class RetryDecision:
    retry: bool
    attempt: int
    delay_seconds: float | None
    reason: str


def retry_decision(policy: RetryPolicy, *, attempt: int, jitter_sample: float = 0.5) -> RetryDecision:
    """Return a bounded retry delay; jitter_sample is injected, never randomized here."""
    policy.validate()
    if isinstance(attempt, bool) or not isinstance(attempt, int) or attempt < 1:
        raise ProviderResilienceError("attempt_must_be_positive_integer")
    if (isinstance(jitter_sample, bool) or not isinstance(jitter_sample, (int, float))
            or not math.isfinite(float(jitter_sample)) or not 0 <= jitter_sample <= 1):
        raise ProviderResilienceError("jitter_sample_must_be_between_0_and_1")
    if attempt >= policy.max_attempts:
        return RetryDecision(False, attempt, None, "retry_budget_exhausted")
    raw = min(policy.max_delay_seconds, policy.base_delay_seconds * (2 ** (attempt - 1)))
    multiplier = 1 - policy.jitter_fraction + 2 * policy.jitter_fraction * float(jitter_sample)
    delay = min(policy.max_delay_seconds, raw * multiplier)
    return RetryDecision(True, attempt, round(delay, 6), "bounded_exponential_backoff")


@dataclass(frozen=True)
class CircuitPolicy:
    failure_threshold: int = 3
    recovery_timeout_seconds: int = 30

    def validate(self) -> None:
        if isinstance(self.failure_threshold, bool) or not isinstance(self.failure_threshold, int) or not 1 <= self.failure_threshold <= 100:
            raise ProviderResilienceError("failure_threshold_must_be_1_to_100")
        if isinstance(self.recovery_timeout_seconds, bool) or not isinstance(self.recovery_timeout_seconds, int) or self.recovery_timeout_seconds < 1:
            raise ProviderResilienceError("recovery_timeout_must_be_positive_integer")


@dataclass(frozen=True)
class CircuitSnapshot:
    state: CircuitState
    consecutive_failures: int
    opened_at_utc: str | None
    probe_in_flight: bool


def _utc(value: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ProviderResilienceError("timestamp_required")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ProviderResilienceError("timestamp_invalid_iso8601") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timedelta(0):
        raise ProviderResilienceError("timestamp_must_be_utc")
    return parsed.astimezone(timezone.utc)


def circuit_permission(policy: CircuitPolicy, snapshot: CircuitSnapshot, *, now_utc: str) -> str:
    """Return ALLOW, WAIT, or ALLOW_PROBE; never mutate state or perform a probe."""
    policy.validate()
    if not isinstance(snapshot, CircuitSnapshot) or not isinstance(snapshot.state, CircuitState):
        raise ProviderResilienceError("circuit_snapshot_invalid")
    if (isinstance(snapshot.consecutive_failures, bool)
            or not isinstance(snapshot.consecutive_failures, int)
            or snapshot.consecutive_failures < 0):
        raise ProviderResilienceError("consecutive_failures_invalid")
    now = _utc(now_utc)
    if snapshot.state is CircuitState.CLOSED:
        if snapshot.consecutive_failures >= policy.failure_threshold:
            raise ProviderResilienceError("closed_circuit_failure_count_inconsistent")
        if snapshot.opened_at_utc is not None or snapshot.probe_in_flight:
            raise ProviderResilienceError("closed_circuit_metadata_inconsistent")
        return "ALLOW"
    if snapshot.opened_at_utc is None:
        raise ProviderResilienceError("open_circuit_requires_opened_timestamp")
    opened = _utc(snapshot.opened_at_utc)
    if opened > now:
        raise ProviderResilienceError("circuit_open_timestamp_in_future")
    if snapshot.state is CircuitState.OPEN:
        if snapshot.probe_in_flight:
            raise ProviderResilienceError("open_circuit_cannot_have_probe_in_flight")
        if now - opened < timedelta(seconds=policy.recovery_timeout_seconds):
            return "WAIT"
        return "TRANSITION_TO_HALF_OPEN"
    if snapshot.probe_in_flight:
        return "WAIT"
    return "ALLOW_PROBE"


@dataclass(frozen=True)
class HealthPermission:
    allowed: bool
    reason: str


def provider_health_permission(health_state: str) -> HealthPermission:
    """Fail closed: only a recent, recorded success report permits research use.

    This consumes the local source-health registry's state label. It does not
    establish live connectivity or independently verify the provider.
    """
    if not isinstance(health_state, str) or not health_state.strip():
        return HealthPermission(False, "HEALTH_STATE_MISSING")
    if health_state == "RECENT_SUCCESS_REPORTED":
        return HealthPermission(True, "RECENT_SUCCESS_REPORTED")
    known_blocked = {
        "NO_OBSERVATION", "SOURCE_UNREVIEWED", "OBSERVATION_STALE",
        "FAILURE_REPORTED", "INVALID_FUTURE_OBSERVATION", "DISABLED",
    }
    if health_state in known_blocked:
        return HealthPermission(False, health_state)
    return HealthPermission(False, "UNKNOWN_HEALTH_STATE")
