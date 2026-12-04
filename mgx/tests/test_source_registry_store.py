from __future__ import annotations

import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

from mgx.gfimac import CostClass, SourceContract, SourceStatus
from mgx.phase3_runtime import Phase3Journal, Phase3StoreError
from mgx.source_registry_store import (
    HealthObservation, HealthState, PersistentSourceRegistry,
    SourceRegistryStoreError,
)


def source(status=SourceStatus.REVIEWED):
    return SourceContract(
        source_id="feed-a", provider_name="Example Feed", source_type="market_data",
        official_url="https://example.com/data", data_categories=("spot_quote",),
        terms_reference="https://example.com/terms", cost_class=CostClass.FREE,
        rate_limit_reference="published quota", coverage=("EURUSD",),
        auth_method="none", update_cadence_seconds=60, status=status,
        reviewed_at_utc="2026-12-05T00:00:00Z" if status is not SourceStatus.REGISTERED_UNVERIFIED else None,
    )


class PersistentSourceRegistryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "journal.sqlite3"
        self.journal = Phase3Journal(self.path)
        self.registry = PersistentSourceRegistry(self.journal)

    def tearDown(self):
        self.temp.cleanup()

    def register(self):
        return self.registry.register(source(), actor_ref="operator",
                                      recorded_at_utc="2026-12-05T00:00:00Z")

    def test_register_persists_and_replays_after_reopen(self):
        created = self.register()
        reopened = PersistentSourceRegistry(Phase3Journal(self.path))
        self.assertEqual(reopened.get("feed-a"), created)
        self.assertEqual(len(reopened.snapshot()), 1)
        self.assertTrue(self.journal.verify())

    def test_duplicate_registration_is_rejected(self):
        self.register()
        with self.assertRaisesRegex(SourceRegistryStoreError, "already_registered"):
            self.register()

    def test_revision_requires_expected_current_version_and_preserves_history(self):
        self.register()
        revised = replace(source(), update_cadence_seconds=30)
        with self.assertRaisesRegex(SourceRegistryStoreError, "precondition_failed"):
            self.registry.revise(revised, expected_revision=2, actor_ref="operator",
                                 recorded_at_utc="2026-12-05T00:01:00Z")
        second = self.registry.revise(revised, expected_revision=1, actor_ref="operator",
                                      recorded_at_utc="2026-12-05T00:01:00Z")
        self.assertEqual(second.revision, 2)
        self.assertEqual([x.revision for x in self.registry.revisions("feed-a")], [1, 2])
        self.assertEqual(self.registry.get("feed-a").contract.update_cadence_seconds, 30)

    def test_concurrent_revision_writers_have_single_winner(self):
        self.register()
        def attempt(cadence):
            try:
                return self.registry.revise(
                    replace(source(), update_cadence_seconds=cadence),
                    expected_revision=1, actor_ref="operator",
                    recorded_at_utc="2026-12-05T00:01:00Z",
                )
            except (SourceRegistryStoreError, Phase3StoreError) as exc:
                return exc
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(attempt, (30, 20)))
        winners = [item for item in outcomes if not isinstance(item, Exception)]
        failures = [item for item in outcomes if isinstance(item, Exception)]
        self.assertEqual(len(winners), 1)
        self.assertEqual(len(failures), 1)
        self.assertEqual(len(self.registry.revisions("feed-a")), 2)

    def test_connected_source_status_is_rejected_without_provider_adapter(self):
        connected = replace(
            source(), status=SourceStatus.CONNECTED,
            connected_at_utc="2026-12-05T00:00:00Z",
        )
        with self.assertRaisesRegex(SourceRegistryStoreError, "verified_provider"):
            self.registry.register(connected, actor_ref="operator",
                                   recorded_at_utc="2026-12-05T00:00:00Z")

    def test_auth_method_must_be_a_nonsecret_label(self):
        unsafe = replace(source(), auth_method="Bearer top-secret-token")
        with self.assertRaisesRegex(SourceRegistryStoreError, "nonsecret_method_label"):
            self.registry.register(unsafe, actor_ref="operator",
                                   recorded_at_utc="2026-12-05T00:00:00Z")

    def test_same_revision_retry_is_idempotent_but_different_payload_conflicts(self):
        self.register()
        revised = replace(source(), update_cadence_seconds=30)
        first = self.registry.revise(revised, expected_revision=1, actor_ref="operator",
                                     recorded_at_utc="2026-12-05T00:01:00Z")
        retry = self.registry.revise(revised, expected_revision=1, actor_ref="operator",
                                     recorded_at_utc="2026-12-05T00:01:00Z")
        self.assertEqual(first, retry)
        with self.assertRaisesRegex(SourceRegistryStoreError, "idempotency_conflict"):
            self.registry.revise(replace(source(), update_cadence_seconds=20),
                                 expected_revision=1, actor_ref="operator",
                                 recorded_at_utc="2026-12-05T00:01:00Z")

    def test_health_unknown_then_healthy_late_and_failed(self):
        self.register()
        self.assertEqual(self.registry.health("feed-a", as_of_utc="2026-12-05T00:00:00Z").state,
                         HealthState.UNKNOWN)
        self.registry.observe(HealthObservation("o1", "feed-a", "2026-12-05T00:00:10Z",
                                                "SUCCESS", latency_ms=125), actor_ref="observer")
        health = self.registry.health("feed-a", as_of_utc="2026-12-05T00:01:00Z")
        self.assertEqual(health.state, HealthState.HEALTHY)
        self.assertEqual(health.last_latency_ms, 125)
        self.assertEqual(self.registry.health("feed-a", as_of_utc="2026-12-05T00:03:00Z").state,
                         HealthState.LATE)
        self.registry.observe(HealthObservation("o2", "feed-a", "2026-12-05T00:03:10Z",
                                                "FAILURE", error_code="TIMEOUT"), actor_ref="observer")
        health = self.registry.health("feed-a", as_of_utc="2026-12-05T00:03:20Z")
        self.assertEqual(health.state, HealthState.FAILED)
        self.assertEqual(health.consecutive_failures, 1)

    def test_future_observation_is_rejected_at_evaluation(self):
        self.register()
        self.registry.observe(HealthObservation("future", "feed-a", "2026-12-05T00:10:00Z",
                                                "SUCCESS"), actor_ref="observer")
        with self.assertRaisesRegex(SourceRegistryStoreError, "future_health"):
            self.registry.health("feed-a", as_of_utc="2026-12-05T00:09:00Z")

    def test_invalid_observation_and_unknown_source_rejected(self):
        self.register()
        with self.assertRaisesRegex(SourceRegistryStoreError, "outcome"):
            self.registry.observe(HealthObservation("bad", "feed-a", "2026-12-05T00:00:01Z",
                                                    "MAYBE"), actor_ref="observer")
        with self.assertRaisesRegex(SourceRegistryStoreError, "safe_code"):
            self.registry.observe(HealthObservation("secret", "feed-a", "2026-12-05T00:00:01Z",
                                                    "FAILURE", error_code="BearerSecret123"),
                                  actor_ref="observer")
        with self.assertRaisesRegex(SourceRegistryStoreError, "not_registered"):
            self.registry.observe(HealthObservation("bad2", "missing", "2026-12-05T00:00:01Z",
                                                    "SUCCESS"), actor_ref="observer")

    def test_disabled_source_health_is_disabled(self):
        disabled = replace(source(), status=SourceStatus.DISABLED, reviewed_at_utc=None)
        self.registry.register(disabled, actor_ref="operator",
                               recorded_at_utc="2026-12-05T00:00:00Z")
        self.assertEqual(self.registry.health("feed-a", as_of_utc="2026-12-05T00:00:00Z").state,
                         HealthState.DISABLED)

    def test_tampered_journal_fails_closed(self):
        self.register()
        import sqlite3
        conn = sqlite3.connect(self.path)
        try:
            conn.execute("DROP TRIGGER mgx_events_no_update")
            conn.execute("UPDATE mgx_events SET payload_json='{}' WHERE sequence=1")
            conn.commit()
        finally:
            conn.close()
        with self.assertRaisesRegex(SourceRegistryStoreError, "integrity_failed"):
            self.registry.snapshot()


if __name__ == "__main__":
    unittest.main()
