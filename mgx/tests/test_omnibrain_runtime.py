import tempfile
import unittest
from pathlib import Path

from mgx.omnibrain_runtime import (
    EvidenceEnvelope, OmniBrainCoordinator, OmniBrainValidationError, review_run,
)
from mgx.omnibrain import ReviewDisposition
from mgx.phase3_runtime import Phase3Journal


class OmniBrainRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.journal = Phase3Journal.create_new(Path(self.temp.name) / "omnibrain.sqlite3")
        self.coordinator = OmniBrainCoordinator(self.journal)
        self.envelope = EvidenceEnvelope.from_mapping({
            "subject_id": "EURUSD:H1",
            "asset_class": "forex",
            "venue": "offline-fixture",
            "timeframe": "H1",
            "as_of_utc": "2026-12-04T10:00:00Z",
            "source_ids": ["source-a", "source-b"],
            "evidence_ids": ["evidence-a", "evidence-b"],
            "dataset_hash": "a" * 64,
            "quality_status": "PASS",
            "license_basis": "offline synthetic test fixture",
            "fact_interpretation_separated": True,
        })

    def tearDown(self):
        self.temp.cleanup()

    def test_evidence_envelope_rejects_non_utc_and_missing_provenance(self):
        payload = self.envelope.to_dict()
        payload["as_of_utc"] = "2026-12-04T10:00:00+02:00"
        with self.assertRaises(OmniBrainValidationError):
            EvidenceEnvelope.from_mapping(payload)
        payload = self.envelope.to_dict()
        payload["source_ids"] = []
        with self.assertRaises(OmniBrainValidationError):
            EvidenceEnvelope.from_mapping(payload)

    def test_evidence_envelope_rejects_invalid_dataset_hash_and_license(self):
        payload = self.envelope.to_dict()
        payload["dataset_hash"] = "not-a-hash"
        with self.assertRaises(OmniBrainValidationError):
            EvidenceEnvelope.from_mapping(payload)
        payload = self.envelope.to_dict()
        payload["license_basis"] = ""
        with self.assertRaises(OmniBrainValidationError):
            EvidenceEnvelope.from_mapping(payload)

    def test_forex_plan_routes_relevant_desks_and_mandatory_controls(self):
        result = self.coordinator.plan_research(
            run_id="run-forex-1", actor_ref="local-test", recorded_at_utc="2026-12-04T10:01:00Z",
            envelope=self.envelope,
        )
        plan = result["plan"]
        ids = {x["desk_id"] for x in plan["desk_assignments"]}
        self.assertIn("C03", ids)
        self.assertIn("C18", ids)
        self.assertIn("C23", ids)
        self.assertTrue(plan["execution_allowed"] is False)
        self.assertTrue(self.journal.verify())

    def test_plan_is_idempotent(self):
        args = dict(run_id="run-idem-1", actor_ref="local-test",
                    recorded_at_utc="2026-12-04T10:01:00Z", envelope=self.envelope)
        first = self.coordinator.plan_research(**args)
        second = self.coordinator.plan_research(**args)
        self.assertEqual(first["sequence"], second["sequence"])
        self.assertEqual(self.journal.count, 1)

    def test_explicit_desk_subset_adds_mandatory_control_desks(self):
        result = self.coordinator.plan_research(
            run_id="run-subset-1", actor_ref="local-test", recorded_at_utc="2026-12-04T10:01:00Z",
            envelope=self.envelope, requested_desk_ids=("C03",),
        )
        ids = {x["desk_id"] for x in result["plan"]["desk_assignments"]}
        self.assertEqual(ids, {"C03", "C11", "C18", "C23"})

    def test_unknown_or_duplicate_desk_ids_are_rejected(self):
        for ids in (("C99",), ("C03", "C03")):
            with self.assertRaises(OmniBrainValidationError):
                self.coordinator.plan_research(
                    run_id="run-invalid-" + str(len(ids)), actor_ref="local-test",
                    recorded_at_utc="2026-12-04T10:01:00Z",
                    envelope=self.envelope, requested_desk_ids=ids,
                )

    def test_failed_data_quality_is_flagged_and_cannot_clear_review(self):
        payload = self.envelope.to_dict()
        payload["quality_status"] = "QUARANTINED"
        envelope = EvidenceEnvelope.from_mapping(payload)
        result = self.coordinator.plan_research(
            run_id="run-quarantine", actor_ref="local-test",
            recorded_at_utc="2026-12-04T10:01:00Z", envelope=envelope,
        )
        self.assertIn("data_quality_not_passed", result["plan"]["quality_flags"])
        disposition, _ = review_run(envelope=envelope, independent_review_complete=True)
        self.assertEqual(disposition, ReviewDisposition.INSUFFICIENT_EVIDENCE)

    def test_desk_output_requires_persisted_run_assignment(self):
        self.coordinator.plan_research(
            run_id="run-assignment-guard", actor_ref="local-test",
            recorded_at_utc="2026-12-04T10:01:00Z", envelope=self.envelope,
            requested_desk_ids=("C03",),
        )
        with self.assertRaisesRegex(OmniBrainValidationError,"desk_not_assigned_to_research_run"):
            self.coordinator.record_desk_output(
                run_id="run-assignment-guard", desk_id="C04", actor_ref="local-test",
                recorded_at_utc="2026-12-04T10:02:00Z", output_id="unassigned-output",
                evidence_ids=["evidence-a"], result={"finding":"must not persist"},
                limitations=["unassigned desk"],
            )
        assigned=self.coordinator.record_desk_output(
            run_id="run-assignment-guard", desk_id="C03", actor_ref="local-test",
            recorded_at_utc="2026-12-04T10:03:00Z", output_id="assigned-output",
            evidence_ids=["evidence-a"], result={"finding":"assigned"},
            limitations=["offline test fixture"],
        )
        self.assertEqual(assigned.payload["desk_id"],"C03")

    def test_desk_output_requires_evidence_and_limitations(self):
        self.coordinator.plan_research(
            run_id="run-1", actor_ref="local-test",
            recorded_at_utc="2026-12-04T10:01:00Z", envelope=self.envelope,
            requested_desk_ids=("C03",),
        )
        with self.assertRaises(OmniBrainValidationError):
            self.coordinator.record_desk_output(
                run_id="run-1", desk_id="C03", actor_ref="local-test",
                recorded_at_utc="2026-12-04T10:02:00Z", output_id="out-1",
                evidence_ids=[], result={"summary": "fixture"}, limitations=["offline"],
            )
        event = self.coordinator.record_desk_output(
            run_id="run-1", desk_id="C03", actor_ref="local-test",
            recorded_at_utc="2026-12-04T10:02:00Z", output_id="out-2",
            evidence_ids=["evidence-a"], result={"summary": "fixture"}, limitations=["offline only"],
        )
        self.assertEqual(event.event_type, "omnibrain_desk_output")

    def test_desk_output_rejects_evidence_outside_research_run(self):
        self.coordinator.plan_research(
            run_id="run-evidence-binding", actor_ref="local-test",
            recorded_at_utc="2026-12-04T10:01:00Z", envelope=self.envelope,
            requested_desk_ids=("C03",),
        )
        with self.assertRaisesRegex(
            OmniBrainValidationError, "desk_output_evidence_not_in_research_run"
        ):
            self.coordinator.record_desk_output(
                run_id="run-evidence-binding", desk_id="C03", actor_ref="local-test",
                recorded_at_utc="2026-12-04T10:02:00Z", output_id="foreign-evidence-output",
                evidence_ids=["evidence-from-another-run"],
                result={"finding": "must not persist"},
                limitations=["evidence is not bound to this run"],
            )
        with self.assertRaisesRegex(
            OmniBrainValidationError, "desk_output_evidence_ids_must_be_unique"
        ):
            self.coordinator.record_desk_output(
                run_id="run-evidence-binding", desk_id="C03", actor_ref="local-test",
                recorded_at_utc="2026-12-04T10:02:00Z", output_id="duplicate-evidence-output",
                evidence_ids=["evidence-a", "evidence-a"],
                result={"finding": "must not persist"},
                limitations=["duplicate evidence identifiers"],
            )
        self.assertEqual(self.journal.count, 1)
        self.assertTrue(self.journal.verify())

    def test_forecast_requires_source_and_probability_bounds(self):
        with self.assertRaises(OmniBrainValidationError):
            self.coordinator.record_forecast(
                forecast_id="f-1", subject_id="EURUSD", actor_ref="local-test",
                recorded_at_utc="2026-12-04T10:03:00Z", horizon="24h",
                event_definition="test event", probability=1.5, source_ids=["s1"],
                dataset_hash="a" * 64, baseline_probability=0.5,
            )
        with self.assertRaises(OmniBrainValidationError):
            self.coordinator.record_forecast(
                forecast_id="f-2", subject_id="EURUSD", actor_ref="local-test",
                recorded_at_utc="2026-12-04T10:03:00Z", horizon="24h",
                event_definition="test event", probability=0.5, source_ids=[],
                dataset_hash="a" * 64, baseline_probability=0.5,
            )

    def test_forecast_resolution_is_append_only_and_duplicate_blocked(self):
        self.coordinator.record_forecast(
            forecast_id="f-1", subject_id="EURUSD", actor_ref="local-test",
            recorded_at_utc="2026-12-04T10:03:00Z", horizon="24h",
            event_definition="fixture crosses threshold", probability=0.7,
            source_ids=["source-a"], dataset_hash="a" * 64, baseline_probability=0.5,
        )
        event = self.coordinator.resolve_forecast(
            forecast_id="f-1", outcome=1, actor_ref="local-reviewer",
            recorded_at_utc="2026-12-05T10:03:00Z", resolution_source_ids=["resolution-source"],
        )
        self.assertEqual(event.event_type, "omnibrain_forecast_resolution")
        with self.assertRaises(OmniBrainValidationError):
            self.coordinator.resolve_forecast(
                forecast_id="f-1", outcome=1, actor_ref="local-reviewer",
                recorded_at_utc="2026-12-05T10:04:00Z", resolution_source_ids=["resolution-source"],
            )
        self.assertTrue(self.journal.verify())

    def test_forecast_resolution_requires_later_time_and_independent_sources(self):
        self.coordinator.record_forecast(
            forecast_id="f-provenance", subject_id="EURUSD", actor_ref="local-test",
            recorded_at_utc="2026-12-04T10:03:00Z", horizon="24h",
            event_definition="provenance fixture", probability=0.6,
            source_ids=["forecast-source"], dataset_hash="a" * 64, baseline_probability=0.5,
        )
        with self.assertRaises(OmniBrainValidationError):
            self.coordinator.resolve_forecast(
                forecast_id="f-provenance", outcome=1, actor_ref="reviewer",
                recorded_at_utc="2026-12-04T10:02:00Z",
                resolution_source_ids=["independent-resolution-source"],
            )
        with self.assertRaises(OmniBrainValidationError):
            self.coordinator.resolve_forecast(
                forecast_id="f-provenance", outcome=1, actor_ref="reviewer",
                recorded_at_utc="2026-12-05T10:03:00Z",
                resolution_source_ids=["forecast-source"],
            )
        with self.assertRaises(OmniBrainValidationError):
            self.coordinator.record_forecast(
                forecast_id="f-duplicate-sources", subject_id="EURUSD", actor_ref="local-test",
                recorded_at_utc="2026-12-04T10:03:00Z", horizon="24h",
                event_definition="duplicate source fixture", probability=0.6,
                source_ids=["same-source", "same-source"],
                dataset_hash="a" * 64, baseline_probability=0.5,
            )

    def test_forecast_metrics_use_resolved_events_and_baseline(self):
        for index in range(30):
            forecast_id = f"forecast-{index}"
            probability = 0.8 if index % 2 == 0 else 0.2
            outcome = 1 if index % 2 == 0 else 0
            self.coordinator.record_forecast(
                forecast_id=forecast_id, subject_id="EURUSD", actor_ref="local-test",
                recorded_at_utc="2026-12-04T10:03:00Z", horizon="24h",
                event_definition="deterministic test event", probability=probability,
                source_ids=["source-a"], dataset_hash="a" * 64, baseline_probability=0.5,
            )
            self.coordinator.resolve_forecast(
                forecast_id=forecast_id, outcome=outcome, actor_ref="local-reviewer",
                recorded_at_utc="2026-12-05T10:03:00Z", resolution_source_ids=["resolution-source"],
            )
        metrics = self.coordinator.forecast_metrics()
        self.assertEqual(metrics["resolved_count"], 30)
        self.assertAlmostEqual(metrics["brier"], 0.04)
        self.assertAlmostEqual(metrics["benchmark_brier"], 0.25)
        self.assertTrue(metrics["sample_sufficient"])
        self.assertEqual(metrics["flags"], [])

    def test_forecast_metrics_do_not_claim_skill_on_small_sample(self):
        self.coordinator.record_forecast(
            forecast_id="small", subject_id="EURUSD", actor_ref="local-test",
            recorded_at_utc="2026-12-04T10:03:00Z", horizon="24h",
            event_definition="fixture", probability=0.6, source_ids=["s1"],
            dataset_hash="a" * 64, baseline_probability=0.5,
        )
        self.coordinator.resolve_forecast(
            forecast_id="small", outcome=1, actor_ref="reviewer",
            recorded_at_utc="2026-12-05T10:03:00Z", resolution_source_ids=["s2"],
        )
        metrics = self.coordinator.forecast_metrics()
        self.assertFalse(metrics["sample_sufficient"])
        self.assertIn("calibration_sample_below_30", metrics["flags"])

    def test_review_always_blocks_on_independent_veto(self):
        disposition, flags = review_run(
            envelope=self.envelope, independent_review_complete=True, risk_veto=True,
        )
        self.assertEqual(disposition, ReviewDisposition.BLOCKED_BY_RISK_OR_AUDIT)
        self.assertIn("independent_risk_veto", flags)

    def test_dashboard_summary_reports_real_counts_and_safe_capabilities(self):
        self.coordinator.plan_research(
            run_id="dashboard-run", actor_ref="local-test",
            recorded_at_utc="2026-12-04T10:01:00Z", envelope=self.envelope,
        )
        summary = self.coordinator.dashboard_summary()
        self.assertEqual(summary["registry"]["desk_count"], 24)
        self.assertEqual(summary["run_count"], 1)
        self.assertFalse(summary["agents_deployed"])
        self.assertFalse(summary["execution_allowed"])
        self.assertTrue(summary["journal_chain_valid"])


    def test_desk_task_status_lifecycle_is_append_only_and_requires_output(self):
        self.coordinator.plan_research(
            run_id="status-run", actor_ref="local-test",
            recorded_at_utc="2026-12-04T10:01:00Z", envelope=self.envelope,
            requested_desk_ids=("C03",),
        )
        with self.assertRaises(OmniBrainValidationError):
            self.coordinator.update_desk_status(
                run_id="status-run", desk_id="C03", status="COMPLETED",
                transition_id="status-too-early", actor_ref="local-test",
                recorded_at_utc="2026-12-04T10:02:00Z", note="premature",
            )
        started = self.coordinator.update_desk_status(
            run_id="status-run", desk_id="C03", status="IN_PROGRESS",
            transition_id="status-start", actor_ref="local-test",
            recorded_at_utc="2026-12-04T10:02:00Z", note="assigned to analyst",
        )
        retried = self.coordinator.update_desk_status(
            run_id="status-run", desk_id="C03", status="IN_PROGRESS",
            transition_id="status-start", actor_ref="local-test",
            recorded_at_utc="2026-12-04T10:02:00Z", note="assigned to analyst",
        )
        self.assertEqual(started, retried)
        self.coordinator.record_desk_output(
            run_id="status-run", desk_id="C03", actor_ref="local-test",
            recorded_at_utc="2026-12-04T10:03:00Z", output_id="status-output",
            evidence_ids=["evidence-a"], result={"finding": "fixture"},
            limitations=["offline test"],
        )
        completed = self.coordinator.update_desk_status(
            run_id="status-run", desk_id="C03", status="COMPLETED",
            transition_id="status-complete", actor_ref="local-reviewer",
            recorded_at_utc="2026-12-04T10:04:00Z", note="output reviewed",
        )
        self.assertEqual(completed.payload["status"], "COMPLETED")
        self.assertEqual(self.coordinator.dashboard_summary()["task_counts"]["COMPLETED"], 1)
        with self.assertRaises(OmniBrainValidationError):
            self.coordinator.update_desk_status(
                run_id="status-run", desk_id="C03", status="IN_PROGRESS",
                transition_id="status-reopen", actor_ref="local-test",
                recorded_at_utc="2026-12-04T10:05:00Z", note="must remain closed",
            )
        self.assertTrue(self.journal.verify())


    def test_dashboard_and_forecast_metrics_read_beyond_first_journal_page(self):
        for index in range(1001):
            self.journal.append(
                event_id=f"padding-run-{index}",
                event_type="omnibrain_run",
                subject_id="fixture",
                actor_ref="local-test",
                recorded_at_utc="2026-12-04T10:00:00Z",
                idempotency_key=f"padding-run-{index}",
                payload={"run_id": f"padding-run-{index}", "desk_assignments": []},
            )
        self.coordinator.record_forecast(
            forecast_id="after-page-one", subject_id="EURUSD", actor_ref="local-test",
            recorded_at_utc="2026-12-04T10:03:00Z", horizon="24h",
            event_definition="pagination regression fixture", probability=0.6,
            source_ids=["source-a"], dataset_hash="a" * 64, baseline_probability=0.5,
        )
        metrics = self.coordinator.forecast_metrics()
        dashboard = self.coordinator.dashboard_summary()
        self.assertEqual(metrics["forecast_count"], 1)
        self.assertEqual(metrics["resolved_count"], 0)
        self.assertEqual(dashboard["run_count"], 1001)
        self.assertEqual(dashboard["registry"]["desk_count"], 24)


if __name__ == "__main__":
    unittest.main()

