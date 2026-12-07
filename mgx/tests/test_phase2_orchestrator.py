import tempfile
import unittest
from pathlib import Path

from mgx.phase2_orchestrator import (JournalContext, Phase2JournaledOrchestrator, Phase2PersistenceError)
from mgx.phase2_services import (
    AssetLifecycleRecord, AssetLifecycleRegistry, AssetStatus, Exposure,
    LiquidityCostInput, ModelCard, ModelRiskRegistry, ModelStatus,
    PortfolioExposureSummary, ResearchLibrary, ScenarioShock,
)
from mgx.phase3_runtime import Phase3Journal


class Phase2OrchestratorIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.journal = Phase3Journal.create_new(Path(self.temp.name) / "integrated.sqlite3")
        self.orchestrator = Phase2JournaledOrchestrator(self.journal)
        self.index = 0

    def tearDown(self):
        self.temp.cleanup()

    def context(self, subject="EURUSD:H1"):
        self.index += 1
        suffix = str(self.index)
        return JournalContext(
            event_id=f"orchestrated-{suffix}",
            subject_id=subject,
            actor_ref="local-test-attribution",
            recorded_at_utc="2026-12-04T10:00:00Z",
            idempotency_key=f"orchestrated-idem-{suffix}",
        )

    def test_six_real_phase2_producers_are_journaled(self):
        asset_registry = AssetLifecycleRegistry()
        asset_registry.propose(AssetLifecycleRecord(
            "EURUSD", "EURUSD", "forex", "research-feed",
            ("source-registry",), "2026-12-04T09:00:00Z", AssetStatus.DRAFT,
        ))
        asset_event = self.orchestrator.asset_transition(
            asset_registry, context=self.context("EURUSD"),
            asset_id="EURUSD", event_id="asset-transition-1",
            target=AssetStatus.UNDER_REVIEW,
            occurred_at_utc="2026-12-04T09:30:00Z", reason="evidence review",
        )

        exposure_event = self.orchestrator.portfolio_exposure(
            [Exposure("EURUSD", "forex", "long", 1000.0, 25.0)],
            context=self.context("EURUSD"),
        )
        stress_event = self.orchestrator.stress_test(
            [Exposure("EURUSD", "forex", "long", 1000.0, 25.0)],
            ScenarioShock("shock-1", {"forex": -2.0},
                          "2026-12-04T09:00:00Z", "deterministic test shock"),
            equity=10000.0, context=self.context("EURUSD"),
        )
        cost_event = self.orchestrator.execution_cost(
            LiquidityCostInput(100.0, 10000.0, 1.0, 0.5, 0.2, 0.1),
            context=self.context("EURUSD"),
        )

        model_registry = ModelRiskRegistry()
        model_event = self.orchestrator.model_risk(
            model_registry, action="register", context=self.context("model-a"),
            card=ModelCard(
                "model-a", "1.0", "a" * 64, ("dataset-a",),
                100, True, True, True, False, 0.05, 10.0, ModelStatus.RESEARCH,
            ),
        )
        research_event = self.orchestrator.research_publish(
            ResearchLibrary(), context=self.context("research:EURUSD"),
            artifact_id="research-a", topic="EURUSD structure",
            as_of_utc="2026-12-04T09:00:00Z", source_ids=("source-a",),
            claims=("observed structure",), limitations=("offline fixture",),
        )

        events = (asset_event, exposure_event, stress_event,
                  cost_event, model_event, research_event)
        self.assertEqual(
            [event.event_type for event in events],
            ["asset_transition", "portfolio_snapshot", "stress_test",
             "execution_cost_estimate", "model_risk_transition",
             "research_artifact"],
        )
        self.assertEqual(self.journal.count, 6)
        self.assertTrue(self.journal.verify())
        self.assertTrue(all(event.payload["service_result"] for event in events))

    def test_idempotent_retry_of_pure_producer_keeps_one_journal_event(self):
        context = self.context()
        exposures = [Exposure("EURUSD", "forex", "long", 1000.0, 20.0)]
        first = self.orchestrator.portfolio_exposure(exposures, context=context)
        second = self.orchestrator.portfolio_exposure(exposures, context=context)
        self.assertEqual(first, second)
        self.assertEqual(self.journal.count, 1)

    def test_invalid_producer_input_is_not_journaled(self):
        with self.assertRaises(ValueError):
            self.orchestrator.portfolio_exposure(
                [], context=self.context(),
            )
        self.assertEqual(self.journal.count, 0)


    def test_failed_journal_write_preserves_result_for_retry_without_recompute(self):
        class UnavailableJournal(Phase3Journal):
            def record_service_output(self, **kwargs):
                raise OSError('simulated local disk outage')

        broken = UnavailableJournal.create_new(Path(self.temp.name) / 'unavailable.sqlite3')
        failed_orchestrator = Phase2JournaledOrchestrator(broken)
        context = self.context('EURUSD')
        exposures = [Exposure('EURUSD', 'forex', 'long', 1000.0, 20.0)]

        with self.assertRaises(Phase2PersistenceError) as raised:
            failed_orchestrator.portfolio_exposure(exposures, context=context)

        error = raised.exception
        self.assertEqual(error.service, 'portfolio_exposure')
        self.assertEqual(error.context, context)
        self.assertIsInstance(error.result, PortfolioExposureSummary)
        recovered = self.orchestrator.persist_result(error.service, error.context, error.result)
        self.assertEqual(recovered.event_type, 'portfolio_snapshot')
        self.assertEqual(self.journal.count, 1)
        self.assertTrue(self.journal.verify())


if __name__ == "__main__":
    unittest.main()
