from __future__ import annotations

import unittest

from mgx.provider_resilience import (
    CircuitPolicy, CircuitSnapshot, CircuitState, ProviderResilienceError,
    RetryPolicy, circuit_permission, retry_decision,
)


class RetryPolicyTests(unittest.TestCase):
    def test_exponential_backoff_is_bounded(self):
        policy = RetryPolicy(max_attempts=5, base_delay_seconds=2, max_delay_seconds=5)
        self.assertEqual([retry_decision(policy, attempt=n).delay_seconds for n in range(1, 5)], [2, 4, 5, 5])

    def test_retry_budget_exhaustion_stops(self):
        result = retry_decision(RetryPolicy(max_attempts=3), attempt=3)
        self.assertFalse(result.retry)
        self.assertIsNone(result.delay_seconds)
        self.assertEqual(result.reason, "retry_budget_exhausted")

    def test_injected_jitter_is_deterministic_and_bounded(self):
        policy = RetryPolicy(base_delay_seconds=10, max_delay_seconds=20, jitter_fraction=0.2)
        low = retry_decision(policy, attempt=1, jitter_sample=0)
        high = retry_decision(policy, attempt=1, jitter_sample=1)
        self.assertEqual(low.delay_seconds, 8)
        self.assertEqual(high.delay_seconds, 12)

    def test_large_attempt_never_overflows_exponential(self):
        result = retry_decision(RetryPolicy(max_attempts=20), attempt=19)
        self.assertLessEqual(result.delay_seconds, 30)

    def test_boolean_attempt_is_rejected(self):
        with self.assertRaisesRegex(ProviderResilienceError, "attempt_must_be_positive"):
            retry_decision(RetryPolicy(), attempt=True)

    def test_nonfinite_jitter_is_rejected(self):
        with self.assertRaisesRegex(ProviderResilienceError, "jitter_sample"):
            retry_decision(RetryPolicy(), attempt=1, jitter_sample=float("nan"))

    def test_invalid_policy_bounds_are_rejected(self):
        for policy in (
            RetryPolicy(max_attempts=0),
            RetryPolicy(base_delay_seconds=0),
            RetryPolicy(base_delay_seconds=5, max_delay_seconds=2),
            RetryPolicy(jitter_fraction=0.6),
            RetryPolicy(base_delay_seconds=float("inf")),
        ):
            with self.subTest(policy=policy):
                with self.assertRaises(ProviderResilienceError):
                    policy.validate()


class CircuitPermissionTests(unittest.TestCase):
    def test_closed_circuit_allows_normal_request(self):
        state = CircuitSnapshot(CircuitState.CLOSED, 0, None, False)
        self.assertEqual(circuit_permission(CircuitPolicy(), state, now_utc="2026-12-07T12:00:00Z"), "ALLOW")

    def test_open_circuit_waits_before_recovery_timeout(self):
        state = CircuitSnapshot(CircuitState.OPEN, 3, "2026-12-07T12:00:00Z", False)
        self.assertEqual(circuit_permission(CircuitPolicy(), state, now_utc="2026-12-07T12:00:29Z"), "WAIT")

    def test_open_circuit_requires_explicit_half_open_transition(self):
        state = CircuitSnapshot(CircuitState.OPEN, 3, "2026-12-07T12:00:00Z", False)
        self.assertEqual(circuit_permission(CircuitPolicy(), state, now_utc="2026-12-07T12:00:30Z"), "TRANSITION_TO_HALF_OPEN")

    def test_half_open_allows_one_probe_when_no_probe_in_flight(self):
        state = CircuitSnapshot(CircuitState.HALF_OPEN, 3, "2026-12-07T12:00:00Z", False)
        self.assertEqual(circuit_permission(CircuitPolicy(), state, now_utc="2026-12-07T12:00:30Z"), "ALLOW_PROBE")

    def test_half_open_blocks_concurrent_probe(self):
        state = CircuitSnapshot(CircuitState.HALF_OPEN, 3, "2026-12-07T12:00:00Z", True)
        self.assertEqual(circuit_permission(CircuitPolicy(), state, now_utc="2026-12-07T12:00:30Z"), "WAIT")

    def test_future_open_timestamp_is_rejected(self):
        state = CircuitSnapshot(CircuitState.OPEN, 3, "2026-12-07T12:00:31Z", False)
        with self.assertRaisesRegex(ProviderResilienceError, "in_future"):
            circuit_permission(CircuitPolicy(), state, now_utc="2026-12-07T12:00:30Z")

    def test_open_circuit_requires_timestamp(self):
        state = CircuitSnapshot(CircuitState.OPEN, 3, None, False)
        with self.assertRaisesRegex(ProviderResilienceError, "requires_opened_timestamp"):
            circuit_permission(CircuitPolicy(), state, now_utc="2026-12-07T12:00:30Z")

    def test_closed_state_cannot_claim_open_metadata(self):
        state = CircuitSnapshot(CircuitState.CLOSED, 0, "2026-12-07T12:00:00Z", False)
        with self.assertRaisesRegex(ProviderResilienceError, "metadata_inconsistent"):
            circuit_permission(CircuitPolicy(), state, now_utc="2026-12-07T12:00:30Z")

    def test_invalid_policy_and_failure_count_rejected(self):
        with self.assertRaises(ProviderResilienceError):
            CircuitPolicy(failure_threshold=0).validate()
        state = CircuitSnapshot(CircuitState.CLOSED, True, None, False)
        with self.assertRaisesRegex(ProviderResilienceError, "failures_invalid"):
            circuit_permission(CircuitPolicy(), state, now_utc="2026-12-07T12:00:00Z")

    def test_naive_timestamp_is_rejected(self):
        state = CircuitSnapshot(CircuitState.OPEN, 3, "2026-12-07T12:00:00", False)
        with self.assertRaisesRegex(ProviderResilienceError, "must_be_utc"):
            circuit_permission(CircuitPolicy(), state, now_utc="2026-12-07T12:00:30Z")


class ProviderHealthGateTests(unittest.TestCase):
    def test_only_recent_success_report_is_allowed(self):
        from mgx.provider_resilience import provider_health_permission
        result = provider_health_permission("RECENT_SUCCESS_REPORTED")
        self.assertTrue(result.allowed)
        self.assertEqual(result.reason, "RECENT_SUCCESS_REPORTED")

    def test_all_known_unhealthy_states_fail_closed(self):
        from mgx.provider_resilience import provider_health_permission
        for state in ("NO_OBSERVATION", "SOURCE_UNREVIEWED", "OBSERVATION_STALE",
                      "FAILURE_REPORTED", "INVALID_FUTURE_OBSERVATION", "DISABLED"):
            with self.subTest(state=state):
                result = provider_health_permission(state)
                self.assertFalse(result.allowed)
                self.assertEqual(result.reason, state)

    def test_unknown_or_missing_state_fails_closed(self):
        from mgx.provider_resilience import provider_health_permission
        for state in ("", None, "HEALTHY", "LIVE_CONNECTED", 0, [], {}):
            with self.subTest(state=state):
                result = provider_health_permission(state)
                self.assertFalse(result.allowed)
                self.assertEqual(
                    result.reason,
                    "HEALTH_STATE_MISSING" if state in ("", None) else "UNKNOWN_HEALTH_STATE",
                )


if __name__ == "__main__":
    unittest.main()
