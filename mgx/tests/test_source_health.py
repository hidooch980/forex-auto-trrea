from __future__ import annotations

import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

from mgx.gfimac import CostClass, SourceContract, SourceStatus
from mgx.source_health import (
    ObservationOutcome, PersistentSourceRegistry, SourceHealthError,
)


def source(source_id="feed-a", *, cadence=10, status=SourceStatus.REVIEWED):
    return SourceContract(
        source_id=source_id, provider_name="Example Data",
        source_type="market_data", official_url="https://example.test/data",
        data_categories=("spot_quote",), terms_reference="https://example.test/terms",
        cost_class=CostClass.FREE, rate_limit_reference="published quota",
        coverage=("EURUSD",), auth_method="none",
        update_cadence_seconds=cadence, status=status,
        reviewed_at_utc="2026-12-05T00:00:00Z" if status is SourceStatus.REVIEWED else None,
    )


class PersistentSourceRegistryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "sources.sqlite3"
        self.store = PersistentSourceRegistry.create_new(self.path)

    def tearDown(self):
        self.temp.cleanup()

    def register(self, src=None, **kwargs):
        return self.store.register(
            src or source(), event_id=kwargs.get("event_id", "register-1"),
            actor_ref="local-operator", recorded_at_utc="2026-12-05T00:00:00Z",
            idempotency_key=kwargs.get("idempotency_key", "register-idem"),
        )

    def observe(self, *, outcome=ObservationOutcome.SUCCESS, **kwargs):
        return self.store.observe(
            source_id="feed-a", outcome=outcome,
            observed_at_utc=kwargs.get("observed_at_utc", "2026-12-05T00:00:01Z"),
            latency_ms=kwargs.get("latency_ms", 125),
            error_code=kwargs.get("error_code"),
            event_id=kwargs.get("event_id", "health-1"), actor_ref="local-operator",
            recorded_at_utc=kwargs.get("recorded_at_utc", "2026-12-05T00:00:02Z"),
            idempotency_key=kwargs.get("idempotency_key", "health-idem"),
        )

    def test_verified_gfimac_snapshot_returns_contract_and_health_together(self):
        self.register()
        registry, states = self.store.gfimac_snapshot(
            as_of_utc="2026-12-05T00:00:10Z",
        )
        self.assertEqual(registry.get("feed-a"), source())
        self.assertEqual(states, {"feed-a": "NO_OBSERVATION"})

    def test_historical_snapshot_excludes_later_recorded_observations(self):
        self.register()
        self.store.observe(
            source_id="feed-a", outcome=ObservationOutcome.SUCCESS,
            observed_at_utc="2026-12-05T00:00:02Z", latency_ms=80,
            event_id="future-recorded-health", actor_ref="operator",
            recorded_at_utc="2026-12-05T00:00:10Z",
            idempotency_key="future-recorded-health",
        )
        historical_health = self.store.health(
            "feed-a", as_of_utc="2026-12-05T00:00:05Z",
        )
        registry, states = self.store.gfimac_snapshot(
            as_of_utc="2026-12-05T00:00:05Z",
        )
        self.assertEqual(historical_health.state, "NO_OBSERVATION")
        self.assertEqual(states, {"feed-a": "NO_OBSERVATION"})
        self.assertEqual(registry.get("feed-a"), source())

    def test_historical_snapshot_uses_revision_known_at_replay_time(self):
        self.register()
        self.observe()
        self.store.revise(
            replace(source(), provider_name="Future Revision"),
            expected_revision=1, event_id="future-revision",
            actor_ref="operator", recorded_at_utc="2026-12-05T00:00:10Z",
            idempotency_key="future-revision",
        )
        old_registry, old_states = self.store.gfimac_snapshot(
            as_of_utc="2026-12-05T00:00:05Z",
        )
        new_registry, new_states = self.store.gfimac_snapshot(
            as_of_utc="2026-12-05T00:00:15Z",
        )
        self.assertEqual(old_registry.get("feed-a").provider_name, "Example Data")
        self.assertEqual(old_states, {"feed-a": "RECENT_SUCCESS_REPORTED"})
        self.assertEqual(new_registry.get("feed-a").provider_name, "Future Revision")
        self.assertEqual(new_states, {"feed-a": "NO_OBSERVATION"})

    def test_revision_persists_across_reopen(self):
        self.assertEqual(self.register(), 1)
        reopened = PersistentSourceRegistry(self.path)
        revision, restored = reopened.get("feed-a")
        self.assertEqual(revision, 1)
        self.assertEqual(restored, source())
        self.assertTrue(reopened.verify())

    def test_create_new_refuses_existing_file_without_modifying_it(self):
        self.path.write_bytes(b"preserve-existing-state")
        with self.assertRaisesRegex(SourceHealthError, "source_registry_already_exists"):
            PersistentSourceRegistry.create_new(self.path)
        self.assertEqual(self.path.read_bytes(), b"preserve-existing-state")

    def test_new_process_open_after_registry_loss_fails_without_recreation(self):
        self.register()
        self.path.unlink()
        with self.assertRaisesRegex(SourceHealthError, "source_registry_missing_or_invalid_schema"):
            PersistentSourceRegistry(self.path)
        self.assertFalse(self.path.exists())

    def test_empty_database_is_rejected_without_schema_bootstrap(self):
        self.path.write_bytes(b"")
        with self.assertRaisesRegex(SourceHealthError, "source_registry_missing_or_invalid_schema"):
            PersistentSourceRegistry(self.path)
        self.assertEqual(self.path.stat().st_size, 0)

    def test_revision_compare_and_swap_rejects_stale_writer(self):
        self.register()
        with self.assertRaisesRegex(SourceHealthError, "revision_conflict"):
            self.store.revise(
                replace(source(), provider_name="Changed"), expected_revision=0,
                event_id="rev-2", actor_ref="operator",
                recorded_at_utc="2026-12-05T00:01:00Z", idempotency_key="rev-idem",
            )

    def test_revision_retry_is_idempotent(self):
        self.assertEqual(self.register(), 1)
        self.assertEqual(self.register(), 1)
        self.assertEqual(self.store.get("feed-a")[0], 1)

    def test_concurrent_revision_writers_have_single_winner(self):
        self.register()
        def attempt(index):
            try:
                return self.store.revise(
                    replace(source(), provider_name=f"Writer {index}"),
                    expected_revision=1, event_id=f"rev-{index}", actor_ref="operator",
                    recorded_at_utc="2026-12-05T00:02:00Z",
                    idempotency_key=f"rev-idem-{index}",
                )
            except SourceHealthError:
                return "conflict"
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(attempt, (1, 2)))
        self.assertEqual(sorted(map(str, outcomes)), ["2", "conflict"])
        self.assertEqual(self.store.get("feed-a")[0], 2)

    def test_connected_status_is_rejected_without_real_adapter(self):
        connected = replace(
            source(status=SourceStatus.REVIEWED),
            status=SourceStatus.CONNECTED, connected_at_utc="2026-12-05T00:00:00Z",
        )
        with self.assertRaisesRegex(SourceHealthError, "cannot_be_asserted"):
            self.register(connected)

    def test_revision_history_is_exposed_without_overwriting_prior_versions(self):
        self.register()
        self.store.revise(
            replace(source(), provider_name="Updated Provider"), expected_revision=1,
            event_id="rev-2", actor_ref="operator",
            recorded_at_utc="2026-12-05T00:01:00Z", idempotency_key="rev-idem",
        )
        history = self.store.history("feed-a")
        self.assertEqual([revision for revision, _ in history], [1, 2])
        self.assertEqual(history[0][1].provider_name, "Example Data")
        self.assertEqual(history[1][1].provider_name, "Updated Provider")

    def test_snapshot_is_sorted_and_returns_latest_revisions(self):
        self.register()
        self.store.register(
            source("feed-b"), event_id="register-b", actor_ref="operator",
            recorded_at_utc="2026-12-05T00:00:00Z", idempotency_key="idem-b",
        )
        self.assertEqual([item[1].source_id for item in self.store.snapshot()], ["feed-a", "feed-b"])

    def test_health_without_observation_is_not_healthy(self):
        self.register()
        status = self.store.health("feed-a", as_of_utc="2026-12-05T00:00:10Z")
        self.assertEqual(status.state, "NO_OBSERVATION")
        self.assertEqual(status.observation_count, 0)

    def test_unreviewed_source_never_becomes_health_eligible(self):
        self.register(source(status=SourceStatus.REGISTERED_UNVERIFIED))
        self.observe()
        status = self.store.health("feed-a", as_of_utc="2026-12-05T00:00:05Z")
        self.assertEqual(status.state, "SOURCE_UNREVIEWED")

    def test_health_states_provide_one_snapshot_for_mieds(self):
        self.register()
        self.observe()
        states = self.store.health_status_map(as_of_utc="2026-12-05T00:00:05Z")
        self.assertEqual(states, {"feed-a": "RECENT_SUCCESS_REPORTED"})

    def test_recent_success_is_reported_not_claimed_live(self):
        self.register()
        self.observe()
        status = self.store.health("feed-a", as_of_utc="2026-12-05T00:00:05Z")
        self.assertEqual(status.state, "RECENT_SUCCESS_REPORTED")
        self.assertEqual(status.latency_ms, 125)
        self.assertEqual(status.observation_count, 1)

    def test_source_revision_invalidates_previous_health_observations(self):
        self.register()
        self.observe()
        self.assertEqual(
            self.store.health("feed-a", as_of_utc="2026-12-05T00:00:05Z").state,
            "RECENT_SUCCESS_REPORTED",
        )
        self.store.revise(
            replace(source(), provider_name="Updated Provider"),
            expected_revision=1, event_id="rev-after-health",
            actor_ref="operator", recorded_at_utc="2026-12-05T00:00:06Z",
            idempotency_key="rev-after-health",
        )
        status = self.store.health("feed-a", as_of_utc="2026-12-05T00:00:07Z")
        self.assertEqual(status.source_revision, 2)
        self.assertEqual(status.state, "NO_OBSERVATION")
        self.store.observe(
            source_id="feed-a", outcome=ObservationOutcome.SUCCESS,
            observed_at_utc="2026-12-05T00:00:08Z", latency_ms=60,
            event_id="health-rev-2", actor_ref="operator",
            recorded_at_utc="2026-12-05T00:00:09Z",
            idempotency_key="health-rev-2",
        )
        status = self.store.health("feed-a", as_of_utc="2026-12-05T00:00:10Z")
        self.assertEqual(status.state, "RECENT_SUCCESS_REPORTED")
        self.assertEqual(status.observation_count, 1)
        self.assertEqual(
            [item.source_revision for item in self.store.observation_history("feed-a")],
            [1, 2],
        )

    def test_latest_recorded_failure_supersedes_delayed_older_success(self):
        self.register()
        self.observe(
            event_id="success-first", idempotency_key="success-first",
            observed_at_utc="2026-12-05T00:00:02Z",
            recorded_at_utc="2026-12-05T00:00:03Z",
        )
        self.observe(
            outcome=ObservationOutcome.FAILURE, latency_ms=None,
            error_code="HTTP_503", event_id="failure-later",
            idempotency_key="failure-later",
            observed_at_utc="2026-12-05T00:00:01Z",
            recorded_at_utc="2026-12-05T00:00:04Z",
        )
        status = self.store.health("feed-a", as_of_utc="2026-12-05T00:00:05Z")
        self.assertEqual(status.state, "FAILURE_REPORTED")
        self.assertEqual(status.latest_outcome, "FAILURE")
        self.assertEqual(status.failure_count, 1)

    def test_failure_is_visible_and_counted(self):
        self.register()
        self.observe(outcome=ObservationOutcome.FAILURE, latency_ms=None, error_code="HTTP_503")
        status = self.store.health("feed-a", as_of_utc="2026-12-05T00:00:05Z")
        self.assertEqual(status.state, "FAILURE_REPORTED")
        self.assertEqual(status.failure_count, 1)

    def test_stale_and_future_observations_fail_closed(self):
        self.register()
        self.observe()
        stale = self.store.health("feed-a", as_of_utc="2026-12-05T00:01:00Z")
        # At this historical instant the source is registered, but the
        # observation has not yet been recorded and must not leak backward.
        before_observation = self.store.health(
            "feed-a", as_of_utc="2026-12-05T00:00:00.500000Z",
        )
        self.assertEqual(stale.state, "OBSERVATION_STALE")
        self.assertEqual(before_observation.state, "NO_OBSERVATION")

    def test_observation_history_preserves_reported_evidence(self):
        self.register()
        self.observe()
        history = self.store.observation_history("feed-a")
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0].event_id, "health-1")
        self.assertEqual(history[0].latency_ms, 125)
        self.assertEqual(history[0].outcome, "SUCCESS")

    def test_error_code_rejects_freeform_values_that_might_contain_secrets(self):
        self.register()
        with self.assertRaisesRegex(SourceHealthError, "machine_readable"):
            self.observe(outcome=ObservationOutcome.FAILURE, latency_ms=None, error_code="Bearer token secret")

    def test_auth_method_rejects_freeform_credential_values(self):
        with self.assertRaisesRegex(SourceHealthError, "nonsecret_method_label"):
            self.register(replace(source(), auth_method="Bearer abc.def.ghi"))

    def test_observation_retry_is_idempotent(self):
        self.register()
        self.observe()
        self.observe()
        status = self.store.health("feed-a", as_of_utc="2026-12-05T00:00:05Z")
        self.assertEqual(status.observation_count, 1)

    def test_observation_requires_registered_source_and_valid_latency(self):
        with self.assertRaisesRegex(SourceHealthError, "not_registered"):
            self.observe()
        self.register()
        with self.assertRaisesRegex(SourceHealthError, "nonnegative_integer"):
            self.store.observe(
                source_id="feed-a", outcome=ObservationOutcome.SUCCESS,
                observed_at_utc="2026-12-05T00:00:01Z", latency_ms=True,
                event_id="bad", actor_ref="operator",
                recorded_at_utc="2026-12-05T00:00:02Z", idempotency_key="bad-idem",
            )

    def test_observation_cannot_be_future_dated_or_success_without_latency(self):
        self.register()
        with self.assertRaisesRegex(SourceHealthError, "after_record_time"):
            self.observe(observed_at_utc="2026-12-05T00:00:03Z")
        with self.assertRaisesRegex(SourceHealthError, "requires_latency"):
            self.store.observe(
                source_id="feed-a", outcome=ObservationOutcome.SUCCESS,
                observed_at_utc="2026-12-05T00:00:01Z", latency_ms=None,
                event_id="no-latency", actor_ref="operator",
                recorded_at_utc="2026-12-05T00:00:02Z", idempotency_key="no-latency-idem",
            )

    def test_update_delete_blocked_and_chain_verifies(self):
        self.register()
        conn = sqlite3.connect(self.path)
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute("UPDATE source_events SET subject_id='tampered' WHERE sequence=1")
        conn.rollback()
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute("DELETE FROM source_events WHERE sequence=1")
        conn.rollback()
        conn.close()
        self.assertTrue(self.store.verify())

    def test_hash_chain_detects_privileged_tampering_and_reads_fail_closed(self):
        self.register()
        conn = sqlite3.connect(self.path)
        conn.execute("DROP TRIGGER source_events_no_update")
        conn.execute("UPDATE source_events SET payload_json='{}' WHERE sequence=1")
        conn.commit()
        conn.close()
        self.assertFalse(self.store.verify())
        with self.assertRaisesRegex(SourceHealthError, "journal_integrity_failed"):
            self.store.get("feed-a")

    def test_disabled_source_never_reports_healthy(self):
        disabled = replace(source(), status=SourceStatus.DISABLED, reviewed_at_utc=None)
        self.register(disabled, event_id="disabled-register", idempotency_key="disabled-idem")
        status = self.store.health("feed-a", as_of_utc="2026-12-05T00:00:10Z")
        self.assertEqual(status.state, "DISABLED")

    def test_timeout_rejects_nonfinite_and_nonpositive_values(self):
        for value in (True, 0, -1, float("nan"), float("inf"), "10", 10**10000):
            with self.subTest(value=value):
                with self.assertRaisesRegex(SourceHealthError, "positive_finite_number"):
                    PersistentSourceRegistry(self.path, timeout_seconds=value)

    def test_source_id_inputs_are_validated_before_database_access(self):
        for value in ("", "   ", None, 123):
            with self.subTest(value=value):
                with self.assertRaisesRegex(SourceHealthError, "source_id_must_be_nonempty"):
                    self.store.get(value)

    def test_memory_database_is_rejected(self):
        with self.assertRaisesRegex(SourceHealthError, "file_backed"):
            PersistentSourceRegistry(":memory:")


if __name__ == "__main__":
    unittest.main()
