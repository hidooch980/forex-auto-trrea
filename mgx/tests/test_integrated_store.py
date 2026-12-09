from __future__ import annotations

import sqlite3
from dataclasses import replace
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from mgx.financial_intelligence_architecture import (
    ResearchPacket, ResearchDisposition, ResearchGateResult,
)
from mgx.gfimac import CostClass, FusionResult, SourceContract, SourceStatus
from mgx.mieds import (
    DataVerdict, Evidence, MarketKind, Opportunity, OpportunityScore,
    OpportunityScanItem, OpportunityScanReport, build_entry_map,
)
from mgx.source_health import ObservationOutcome
from mgx.strategy_validation import StrategyValidationReport, ValidationDisposition
from mgx.provider_adapter import ProviderBatch, ProviderRequest
from mgx.gfimac import DataRecord, DataStatus, FreshnessPolicy
from mgx.integrated_store import (
    IntegratedStoreError,
    MGXIntegratedStore,
    create_verified_integrated_backup,
    restore_verified_integrated_backup,
    verify_integrated_backup,
)


def source():
    return SourceContract(
        source_id="feed-a", provider_name="Example Data",
        source_type="market_data", official_url="https://example.test/data",
        data_categories=("spot_quote",), terms_reference="https://example.test/terms",
        cost_class=CostClass.FREE, rate_limit_reference="published quota",
        coverage=("EURUSD",), auth_method="none", update_cadence_seconds=60,
        status=SourceStatus.REVIEWED, reviewed_at_utc="2026-12-05T00:00:00Z",
    )


class IntegratedStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.live = self.root / "mgx-integrated.sqlite3"
        self.store = MGXIntegratedStore.create_new(self.live)
        self.store.phase3.append(
            event_id="phase3-event-1", event_type="research_artifact",
            subject_id="EURUSD:H1", actor_ref="test",
            recorded_at_utc="2026-12-05T00:00:01Z",
            idempotency_key="phase3-idem-1", payload={"offline": True},
        )
        self.store.sources.register(
            source(), event_id="source-event-1", actor_ref="test",
            recorded_at_utc="2026-12-05T00:00:02Z", idempotency_key="source-idem-1",
        )
        self.store.sources.observe(
            source_id="feed-a", outcome=ObservationOutcome.SUCCESS,
            observed_at_utc="2026-12-05T00:00:03Z", latency_ms=50,
            event_id="health-event-1", actor_ref="test",
            recorded_at_utc="2026-12-05T00:00:04Z", idempotency_key="health-idem-1",
        )

    def tearDown(self):
        self.temp.cleanup()

    def test_create_new_refuses_existing_integrated_file_without_modifying_it(self):
        self.live.write_bytes(b"preserve-existing-state")
        with self.assertRaisesRegex(IntegratedStoreError, "already_exists_refusing_reinitialize"):
            MGXIntegratedStore.create_new(self.live)
        self.assertEqual(self.live.read_bytes(), b"preserve-existing-state")

    def test_restart_after_integrated_store_loss_fails_without_recreation(self):
        self.live.unlink()
        with self.assertRaisesRegex(IntegratedStoreError, "integrated_store_missing_or_invalid"):
            MGXIntegratedStore(self.live)
        self.assertFalse(self.live.exists())

    def test_integrated_open_rejects_missing_mandatory_source_schema(self):
        conn = sqlite3.connect(self.live)
        try:
            conn.execute("DROP TABLE source_events")
            conn.commit()
        finally:
            conn.close()
        with self.assertRaisesRegex(IntegratedStoreError, "integrated_store_missing_or_invalid"):
            MGXIntegratedStore(self.live)

    def test_integrated_open_rejects_zero_byte_database_without_recreating_schema(self):
        self.live.write_bytes(b"")
        with self.assertRaisesRegex(IntegratedStoreError, "integrated_store_missing_or_invalid"):
            MGXIntegratedStore(self.live)
        self.assertEqual(self.live.stat().st_size, 0)

    def test_integrated_open_rejects_non_sqlite_corruption_without_reinitializing(self):
        corrupted = b"not-a-valid-sqlite-database"
        self.live.write_bytes(corrupted)
        with self.assertRaisesRegex(IntegratedStoreError, "integrated_store_missing_or_invalid"):
            MGXIntegratedStore(self.live)
        self.assertEqual(self.live.read_bytes(), corrupted)

    def test_account_guard_rejects_source_revision_changed_before_finalization(self):
        revised = replace(source(), update_cadence_seconds=120)
        self.store.sources.revise(
            revised, expected_revision=1, event_id="source-event-2",
            actor_ref="test", recorded_at_utc="2026-12-05T00:00:20Z",
            idempotency_key="source-idem-2",
        )
        self.store.sources.observe(
            source_id="feed-a", outcome=ObservationOutcome.SUCCESS,
            observed_at_utc="2026-12-05T00:00:21Z", latency_ms=45,
            event_id="health-event-2", actor_ref="test",
            recorded_at_utc="2026-12-05T00:00:22Z",
            idempotency_key="health-idem-2",
        )
        account = {
            "source_ids": ["feed-a"],
            "source_revisions": [["feed-a", 1]],
            "source_health_states": [["feed-a", "RECENT_SUCCESS_REPORTED"]],
            "rules_source_ids": [],
            "rules_source_revisions": [],
            "rules_source_health_states": [],
        }
        with self.assertRaisesRegex(
            IntegratedStoreError, "account_guard_account_source_revision_changed"
        ):
            self.store._validate_account_source_lineage_at(
                account, valid_at_utc="2026-12-05T00:00:30Z"
            )

    def test_account_guard_rejects_source_that_became_stale_before_finalization(self):
        account = {
            "source_ids": ["feed-a"],
            "source_revisions": [["feed-a", 1]],
            "source_health_states": [["feed-a", "RECENT_SUCCESS_REPORTED"]],
            "rules_source_ids": [],
            "rules_source_revisions": [],
            "rules_source_health_states": [],
        }
        with self.assertRaisesRegex(
            IntegratedStoreError, "account_guard_account_source_health_not_current"
        ):
            self.store._validate_account_source_lineage_at(
                account, valid_at_utc="2026-12-05T00:04:00Z"
            )

    def test_both_journals_share_one_file_and_backup_restore_together(self):
        report = create_verified_integrated_backup(
            self.store, self.root / "backups" / "mgx.sqlite3"
        )
        self.assertTrue(report.both_chains_valid)
        self.assertEqual(report.phase3_event_count, 1)
        self.assertEqual(report.source_event_count, 2)

        backup = verify_integrated_backup(report.path)
        self.assertEqual(backup.phase3_head_hash, report.phase3_head_hash)
        self.assertEqual(backup.source_head_hash, report.source_head_hash)

        restored_path = self.root / "restore" / "mgx.sqlite3"
        restored_report = restore_verified_integrated_backup(report.path, restored_path)
        restored = MGXIntegratedStore(restored_path)
        self.assertTrue(restored.verify())
        self.assertEqual(restored.phase3.count, 1)
        self.assertEqual(restored.sources.event_count, 2)
        self.assertEqual(restored_report.source_head_hash, report.source_head_hash)
        self.assertEqual(restored.sources.get("feed-a")[0], 1)
        self.assertEqual(restored.sources.observation_history("feed-a")[0].latency_ms, 50)


    def test_unified_snapshot_and_mieds_scanner_use_store_managed_health(self):
        entry = build_entry_map(
            side="BUY", entry_low=1.1, entry_high=1.101,
            ideal_entry=1.1005, trigger_price=1.101, stop_loss=1.099,
            take_profits=(1.103,), transaction_cost_price=0.0001,
            setup_expires_at_utc="2026-12-05T01:00:00Z",
        )
        evidence = Evidence(
            "e-feed-a", "price", "source-backed price evidence",
            ("feed-a",), "2026-12-05T00:00:10Z", "M5", DataVerdict.PASS,
        )
        candidate = Opportunity(
            "integrated-candidate", "EURUSD", MarketKind.SPOT_FX, "BUY",
            "strategy-v1", "BREAKOUT", "2026-12-05T00:00:10Z",
            DataVerdict.PASS, entry,
            OpportunityScore(85.0, "UNVALIDATED_BASELINE", ()),
            (evidence,), (), ("close below 1.099",), "BULLISH", "M5",
            "LOW", "GOOD", "APPROVED", "APPROVED",
        )

        registry, health = self.store.gfimac_snapshot(
            as_of_utc="2026-12-05T00:00:30Z"
        )
        self.assertEqual(registry.get("feed-a").source_id, "feed-a")
        self.assertEqual(health["feed-a"], "RECENT_SUCCESS_REPORTED")

        report = self.store.scan_opportunities(
            (candidate,), now_utc="2026-12-05T00:00:30Z",
            trigger_confirmations={"integrated-candidate": True},
        )
        self.assertEqual(report.best_opportunities, ())
        self.assertEqual(
            report.waiting_for_confirmation[0].reason,
            "surveillance_status_missing",
        )

    def test_integrated_store_blocks_candidate_without_typed_strategy_and_council_reviews(self):
        entry = build_entry_map(
            side="BUY", entry_low=1.1, entry_high=1.101,
            ideal_entry=1.1005, trigger_price=1.101, stop_loss=1.099,
            take_profits=(1.103,), transaction_cost_price=0.0001,
            setup_expires_at_utc="2026-12-05T01:00:00Z",
        )
        evidence = Evidence(
            "e-feed-a", "price", "source-backed price evidence",
            ("feed-a",), "2026-12-05T00:00:10Z", "M5", DataVerdict.PASS,
        )
        candidate = Opportunity(
            "integrated-research-candidate", "EURUSD", MarketKind.SPOT_FX, "BUY",
            "strategy-v1", "BREAKOUT", "2026-12-05T00:00:10Z",
            DataVerdict.PASS, entry,
            OpportunityScore(85.0, "UNVALIDATED_BASELINE", ()),
            (evidence,), (), ("close below 1.099",), "BULLISH", "M5",
            "LOW", "GOOD", "APPROVED", "APPROVED",
        )
        dataset_hash = "a" * 64
        packet = ResearchPacket(
            packet_id="research-packet-1", instrument_id="EURUSD",
            timeframe="M5", as_of_utc="2026-12-05T00:00:10Z",
            source_ids=("feed-a",), evidence_ids=("e-feed-a",),
            dataset_hash=dataset_hash, data_quality="PASS",
            cost_model_complete=True, strategy_validation="PASS",
            risk_disposition="PASS", independent_risk_reviewer_id="risk-reviewer",
            proposer_identity_id="researcher", adversarial_review_complete=True,
            strategy_validation_hash="b" * 64, pre_trade_council_hash="c" * 64,
        )
        fixture_scan = OpportunityScanReport(
            best_opportunities=(OpportunityScanItem(
                candidate.opportunity_id, "CANDIDATE_FOR_HUMAN_REVIEW",
                "test_prevalidated_surveillance", 85.0,
            ),),
            high_quality_setups=(), developing_setups=(),
            waiting_for_confirmation=(), rejected_opportunities=(),
            no_trade_candidates=(),
        )
        with patch.object(self.store, "scan_opportunities", return_value=fixture_scan):
            report = self.store.evaluate_research_pipeline(
                (candidate,), now_utc="2026-12-05T00:00:30Z",
                trigger_confirmations={"integrated-research-candidate": True},
            fusion_by_opportunity_id={
                "integrated-research-candidate": FusionResult(
                    ("record-1",), (), (), (), "VALID", dataset_hash,
                )
            },
            research_packets_by_opportunity_id={
                "integrated-research-candidate": packet,
            },
        )
        self.assertEqual(len(report.evaluations), 1)
        self.assertEqual(
            report.evaluations[0].gate_result.disposition,
            ResearchDisposition.INSUFFICIENT_DATA,
        )
        self.assertIn(
            "strategy_validation_report_missing",
            report.evaluations[0].gate_result.reasons,
        )
        self.assertTrue(report.human_approval_required)
        self.assertFalse(report.execution_allowed)

        self.store.phase3.append(
            event_id="ranking-run-1", event_type="analysis_run",
            subject_id="ranking-run-1", actor_ref="test-operator",
            recorded_at_utc="2026-12-05T00:00:29Z",
            idempotency_key="ranking-run-1",
            payload={
                "schema_version": "MGX_RESEARCH_OPPORTUNITY_RANKING_V1",
                "run_id": "ranking-run-1",
                "as_of_utc": "2026-12-05T00:00:30Z",
                "opportunity_count": 1,
                "opportunities": [{
                    "opportunity_id": "integrated-research-candidate",
                    "instrument_id": "EURUSD",
                    "strategy_id": "strategy-v1",
                    "as_of_utc": "2026-12-05T00:00:10Z",
                }],
                "human_review_required": True,
                "execution_allowed": False,
            },
        )
        first = self.store.persist_research_pipeline_report(
            report, actor_ref="test-operator",
            recorded_at_utc="2026-12-05T00:00:31Z",
            event_id="research-gate-run-1",
            idempotency_key="research-gate-run-1",
            ranking_event_id="ranking-run-1",
        )
        repeated = self.store.persist_research_pipeline_report(
            report, actor_ref="test-operator",
            recorded_at_utc="2026-12-05T00:00:31Z",
            event_id="research-gate-run-1",
            idempotency_key="research-gate-run-1",
            ranking_event_id="ranking-run-1",
        )
        self.assertEqual(first.payload["ranking_reference"]["event_id"], "ranking-run-1")
        self.assertEqual(
            first.payload["ranking_reference"]["event_hash"],
            self.store.phase3.get_event("ranking-run-1").event_hash,
        )
        self.assertEqual(first.event_hash, repeated.event_hash)
        self.assertEqual(first.event_type, "research_gate_decision")
        self.assertEqual(first.payload["execution_allowed"], False)
        self.assertEqual(first.payload["evaluations"][0]["research_disposition"],
                         ResearchDisposition.INSUFFICIENT_DATA.value)
        self.assertTrue(self.store.verify())

    def test_research_gate_rejects_mismatched_ranking_event_identity(self):
        from mgx.research_pipeline import ResearchPipelineReport, ResearchPipelineItem
        from mgx.financial_intelligence_architecture import ResearchGateResult

        report = ResearchPipelineReport(
            scan_report=None,
            evaluations=(ResearchPipelineItem(
                opportunity_id="candidate-a",
                scan_disposition="CANDIDATE_FOR_HUMAN_REVIEW",
                gate_result=ResearchGateResult(
                    ResearchDisposition.INSUFFICIENT_DATA,
                    ("test_blocked",),
                ),
            ),),
        )
        self.store.phase3.append(
            event_id="ranking-run-wrong", event_type="analysis_run",
            subject_id="ranking-run-wrong", actor_ref="test",
            recorded_at_utc="2026-12-05T00:00:20Z",
            idempotency_key="ranking-run-wrong",
            payload={
                "schema_version": "MGX_RESEARCH_OPPORTUNITY_RANKING_V1",
                "run_id": "ranking-run-wrong",
                "as_of_utc": "2026-12-05T00:00:20Z",
                "opportunity_count": 1,
                "opportunities": [{
                    "opportunity_id": "different-candidate",
                    "instrument_id": "EURUSD",
                    "strategy_id": "strategy-v1",
                    "as_of_utc": "2026-12-05T00:00:10Z",
                }],
                "human_review_required": True,
                "execution_allowed": False,
            },
        )
        with self.assertRaisesRegex(
            IntegratedStoreError, "research_ranking_opportunity_reference_mismatch",
        ):
            self.store.persist_research_pipeline_report(
                report, actor_ref="test",
                recorded_at_utc="2026-12-05T00:00:21Z",
                event_id="gate-run-wrong",
                idempotency_key="gate-run-wrong",
                ranking_event_id="ranking-run-wrong",
            )

    def test_technical_research_reference_requires_exact_opportunity_and_manifest(self):
        payload = {
            "schema_version": "mgx.technical_research_assembly.v1",
            "opportunity_id": "technical-candidate-1",
            "hypothesis": {
                "hypothesis_id": "technical-candidate-1",
                "instrument_id": "EURUSD",
                "direction": "BUY",
                "timeframe": "M5",
            },
            "supporting_record_ids": ["record-1"],
            "counter_evidence_record_ids": ["record-2"],
            "recorded_snapshot_as_of_utc": "2026-12-05T00:00:10Z",
            "snapshot_record_ids": ["record-1", "record-2"],
            "gfimac_evidence_hash": "a" * 64,
            "human_review_required": True,
            "execution_allowed": False,
        }
        event = self.store.phase3.append(
            event_id="technical-assembly-1", event_type="analysis_run",
            subject_id="technical-candidate-1", actor_ref="test-reviewer",
            recorded_at_utc="2026-12-05T00:00:10Z",
            idempotency_key="technical-assembly-1", payload=payload,
        )
        rows = [{
            "opportunity_id": "technical-candidate-1",
            "research_disposition": ResearchDisposition.INSUFFICIENT_DATA.value,
            "account_risk": {},
            "strategy_validation": None,
            "pre_trade_council": None,
        }]
        reference = self.store._resolve_technical_research_reference(
            event.event_id, rows,
        )
        self.assertEqual(reference["event_id"], event.event_id)
        self.assertEqual(reference["event_hash"], event.event_hash)
        self.assertEqual(reference["gfimac_evidence_hash"], "a" * 64)

        wrong_rows = [dict(rows[0], opportunity_id="different-candidate")]
        with self.assertRaisesRegex(IntegratedStoreError,
                                    "technical_research_opportunity_reference_mismatch"):
            self.store._resolve_technical_research_reference(event.event_id, wrong_rows)

    def test_technical_reference_ready_disposition_requires_account_survival_pass(self):
        payload = {
            "schema_version": "mgx.technical_research_assembly.v1",
            "opportunity_id": "technical-candidate-2",
            "hypothesis": {
                "hypothesis_id": "technical-candidate-2",
                "instrument_id": "EURUSD",
                "direction": "BUY",
                "timeframe": "M5",
            },
            "supporting_record_ids": ["record-1"],
            "counter_evidence_record_ids": [],
            "recorded_snapshot_as_of_utc": "2026-12-05T00:00:10Z",
            "snapshot_record_ids": ["record-1"],
            "gfimac_evidence_hash": "b" * 64,
            "human_review_required": True,
            "execution_allowed": False,
        }
        event = self.store.phase3.append(
            event_id="technical-assembly-2", event_type="analysis_run",
            subject_id="technical-candidate-2", actor_ref="test-reviewer",
            recorded_at_utc="2026-12-05T00:00:10Z",
            idempotency_key="technical-assembly-2", payload=payload,
        )
        rows = [{
            "opportunity_id": "technical-candidate-2",
            "research_disposition": ResearchDisposition.READY_FOR_HUMAN_REVIEW.value,
            "account_risk": {
                "guard": {"compliance_status": "BLOCKED", "blockers": ["daily_drawdown_limit_reached"]},
                "permission_decision": {"status": "BLOCKED"},
            },
            "strategy_validation": None,
            "pre_trade_council": None,
        }]
        with self.assertRaisesRegex(IntegratedStoreError,
                                    "technical_research_ready_without_account_survival_pass"):
            self.store._resolve_technical_research_reference(event.event_id, rows)

    def test_research_gate_replay_revalidates_account_guard_at_decision_time(self):
        from unittest.mock import patch

        ranking = self.store.phase3.append(
            event_id="ranking-replay-freshness",
            event_type="analysis_run",
            subject_id="ranking-replay-freshness",
            actor_ref="test",
            recorded_at_utc="2026-12-05T00:00:20Z",
            idempotency_key="ranking-replay-freshness",
            payload={"schema_version": "MGX_RESEARCH_OPPORTUNITY_RANKING_V1"},
        )
        decision = self.store.phase3.append(
            event_id="gate-replay-freshness",
            event_type="research_gate_decision",
            subject_id="gate-replay-freshness",
            actor_ref="test",
            recorded_at_utc="2026-12-05T00:00:40Z",
            idempotency_key="gate-replay-freshness",
            payload={
                "schema_version": "MGX_RESEARCH_GATE_DECISION_V1",
                "ranking_reference": {
                    "event_id": ranking.event_id,
                    "event_type": ranking.event_type,
                    "sequence": ranking.sequence,
                    "event_hash": ranking.event_hash,
                },
                "evaluations": [],
            },
        )
        expected = {
            "event_id": ranking.event_id,
            "event_type": ranking.event_type,
            "sequence": ranking.sequence,
            "event_hash": ranking.event_hash,
        }
        with patch.object(
            self.store, "_resolve_research_ranking_reference", return_value=expected
        ) as resolver:
            decisions, _, _ = self.store.list_research_gate_decisions_page()
        self.assertEqual(decisions, (decision,))
        self.assertEqual(
            resolver.call_args.kwargs["finalized_at_utc"],
            decision.recorded_at_utc,
        )

    def test_research_gate_replay_rejects_forward_ranking_reference(self):
        from mgx.research_pipeline import ResearchPipelineReport, ResearchPipelineItem
        from mgx.financial_intelligence_architecture import ResearchGateResult

        report = ResearchPipelineReport(
            scan_report=None,
            evaluations=(ResearchPipelineItem(
                opportunity_id="candidate-forward",
                scan_disposition="CANDIDATE_FOR_HUMAN_REVIEW",
                gate_result=ResearchGateResult(
                    ResearchDisposition.INSUFFICIENT_DATA,
                    ("test_blocked",),
                ),
            ),),
        )
        decision = self.store.phase3.append(
            event_id="gate-before-ranking",
            event_type="research_gate_decision",
            subject_id="gate-before-ranking",
            actor_ref="test",
            recorded_at_utc="2026-12-05T00:00:20Z",
            idempotency_key="gate-before-ranking",
            payload={
                "schema_version": "MGX_RESEARCH_GATE_DECISION_V1",
                "evaluation_count": 1,
                "human_approval_required": True,
                "execution_allowed": False,
                "ranking_reference": {
                    "event_id": "ranking-after-gate",
                    "event_type": "analysis_run",
                    "sequence": 2,
                    "event_hash": "0" * 64,
                },
                "evaluations": [{
                    "opportunity_id": "candidate-forward",
                    "scan_disposition": "CANDIDATE_FOR_HUMAN_REVIEW",
                    "research_disposition": "INSUFFICIENT_DATA",
                    "reasons": ["test_blocked"],
                    "human_approval_required": True,
                    "execution_allowed": False,
                    "strategy_validation": None,
                    "pre_trade_council": None,
                    "account_risk": None,
                }],
            },
        )
        self.store.phase3.append(
            event_id="ranking-after-gate",
            event_type="analysis_run",
            subject_id="ranking-after-gate",
            actor_ref="test",
            recorded_at_utc="2026-12-05T00:00:21Z",
            idempotency_key="ranking-after-gate",
            payload={
                "schema_version": "MGX_RESEARCH_OPPORTUNITY_RANKING_V1",
                "run_id": "ranking-after-gate",
                "as_of_utc": "2026-12-05T00:00:19Z",
                "opportunity_count": 1,
                "opportunities": [{
                    "opportunity_id": "candidate-forward",
                    "instrument_id": "EURUSD",
                    "strategy_id": "strategy-v1",
                    "as_of_utc": "2026-12-05T00:00:19Z",
                }],
                "human_review_required": True,
                "execution_allowed": False,
            },
        )
        with self.assertRaisesRegex(
            IntegratedStoreError, "research_ranking_reference_not_prior_to_decision",
        ):
            self.store.list_research_gate_decisions_page(after_sequence=0, limit=100)

    def test_ready_research_report_cannot_be_persisted_without_typed_reviews(self):
        entry = build_entry_map(
            side="BUY", entry_low=1.1, entry_high=1.101,
            ideal_entry=1.1005, trigger_price=1.101, stop_loss=1.099,
            take_profits=(1.103,), transaction_cost_price=0.0001,
            setup_expires_at_utc="2026-12-05T01:00:00Z",
        )
        evidence = Evidence(
            "e-feed-a", "price", "source-backed price evidence",
            ("feed-a",), "2026-12-05T00:00:10Z", "M5", DataVerdict.PASS,
        )
        candidate = Opportunity(
            "ready-without-reviews", "EURUSD", MarketKind.SPOT_FX, "BUY",
            "strategy-v1", "BREAKOUT", "2026-12-05T00:00:10Z",
            DataVerdict.PASS, entry,
            OpportunityScore(85.0, "UNVALIDATED_BASELINE", ()),
            (evidence,), (), ("close below 1.099",), "BULLISH", "M5",
            "LOW", "GOOD", "APPROVED", "APPROVED",
        )
        packet = ResearchPacket(
            packet_id="research-packet-2", instrument_id="EURUSD",
            timeframe="M5", as_of_utc="2026-12-05T00:00:10Z",
            source_ids=("feed-a",), evidence_ids=("e-feed-a",),
            dataset_hash="a" * 64, data_quality="PASS",
            cost_model_complete=True, strategy_validation="PASS",
            strategy_validation_hash="b" * 64, pre_trade_council_hash="c" * 64,
            risk_disposition="PASS", independent_risk_reviewer_id="risk-reviewer",
            proposer_identity_id="researcher", adversarial_review_complete=True,
        )
        fixture_scan = OpportunityScanReport(
            best_opportunities=(OpportunityScanItem(
                candidate.opportunity_id, "CANDIDATE_FOR_HUMAN_REVIEW",
                "test_prevalidated_surveillance", 85.0,
            ),),
            high_quality_setups=(), developing_setups=(),
            waiting_for_confirmation=(), rejected_opportunities=(),
            no_trade_candidates=(),
        )
        with patch.object(self.store, "scan_opportunities", return_value=fixture_scan):
            report = self.store.evaluate_research_pipeline(
                (candidate,), now_utc="2026-12-05T00:00:30Z",
                trigger_confirmations={"ready-without-reviews": True},
            fusion_by_opportunity_id={
                "ready-without-reviews": FusionResult(("record-2",), (), (), (), "VALID", "a" * 64)
            },
            research_packets_by_opportunity_id={"ready-without-reviews": packet},
        )
        item = replace(
            report.evaluations[0],
            gate_result=ResearchGateResult(ResearchDisposition.READY_FOR_HUMAN_REVIEW, ()),
        )
        forged = replace(report, evaluations=(item,))
        with self.assertRaisesRegex(
            IntegratedStoreError, "ready_research_requires_strategy_and_council_reports",
        ):
            self.store.persist_research_pipeline_report(
                forged, actor_ref="test-operator",
                recorded_at_utc="2026-12-05T00:00:31Z",
                event_id="forged-ready-run",
                idempotency_key="forged-ready-run",
            )

        failed_strategy = StrategyValidationReport(
            strategy_id="strategy-v1",
            strategy_version_hash="d" * 64,
            instrument_id="EURUSD",
            as_of_utc="2026-12-05T00:00:10Z",
            disposition=ValidationDisposition.REJECT,
            reasons=("holdout_validation_failed",),
            fold_count=1,
            out_of_sample_metrics=(),
            frozen_holdout_metrics=None,
            dataset_ids=("dataset-1",),
            source_ids=("feed-a",),
            evidence_ids=("e-feed-a",),
            dataset_manifest_hash="e" * 64,
            report_hash="f" * 64,
        )
        failed_item = replace(item, strategy_validation=failed_strategy)
        forged_failed_strategy = replace(report, evaluations=(failed_item,))
        with patch("mgx.strategy_validation.verify_strategy_validation_report", return_value=True):
            with self.assertRaisesRegex(
                IntegratedStoreError, "ready_research_strategy_validation_not_passed",
            ):
                self.store.persist_research_pipeline_report(
                    forged_failed_strategy, actor_ref="test-operator",
                    recorded_at_utc="2026-12-05T00:00:32Z",
                    event_id="forged-failed-strategy-run",
                    idempotency_key="forged-failed-strategy-run",
                )

    def test_integrated_research_pipeline_rejects_caller_health_override(self):
        with self.assertRaisesRegex(IntegratedStoreError, "store_managed"):
            self.store.evaluate_research_pipeline(
                (), now_utc="2026-12-05T00:00:30Z",
                trigger_confirmations={}, fusion_by_opportunity_id={},
                research_packets_by_opportunity_id={},
                source_health_state_by_id={},
            )

    def test_unified_mieds_adapter_rejects_caller_health_override(self):
        with self.assertRaisesRegex(IntegratedStoreError, "store_managed"):
            self.store.scan_opportunities(
                (), now_utc="2026-12-05T00:00:30Z",
                trigger_confirmations={}, source_health_state_by_id={},
            )

    def test_unified_gfimac_adapter_rejects_caller_snapshot_override(self):
        with self.assertRaisesRegex(IntegratedStoreError, "store_managed"):
            self.store.fuse_evidence(
                (), as_of_utc="2026-12-05T00:00:30Z",
                policies={}, source_health_by_id={},
            )

    def test_integrated_backup_refuses_overwrite(self):
        backup = self.root / "backup.sqlite3"
        create_verified_integrated_backup(self.store, backup)
        with self.assertRaisesRegex(IntegratedStoreError, "exists_refusing_overwrite"):
            create_verified_integrated_backup(self.store, backup)

    def test_integrated_backup_detects_tampering_in_either_chain(self):
        backup = self.root / "backup.sqlite3"
        create_verified_integrated_backup(self.store, backup)
        conn = sqlite3.connect(backup)
        try:
            conn.execute("DROP TRIGGER source_events_no_update")
            conn.execute("UPDATE source_events SET payload_json='{}' WHERE sequence=1")
            conn.commit()
        finally:
            conn.close()
        with self.assertRaises(IntegratedStoreError):
            verify_integrated_backup(backup)

    def test_restore_refuses_tampered_backup_and_preserves_no_target(self):
        backup = self.root / "backup.sqlite3"
        create_verified_integrated_backup(self.store, backup)
        conn = sqlite3.connect(backup)
        try:
            conn.execute("DROP TRIGGER mgx_events_no_update")
            conn.execute("UPDATE mgx_events SET payload_json='{}' WHERE sequence=1")
            conn.commit()
        finally:
            conn.close()
        target = self.root / "restore.sqlite3"
        with self.assertRaises(IntegratedStoreError):
            restore_verified_integrated_backup(backup, target)
        self.assertFalse(target.exists())


    def test_provider_batch_sqlite_replay_is_point_in_time_and_fails_closed(self):
        def request(request_id, as_of):
            return ProviderRequest(
                request_id=request_id, symbol="EURUSD", asset_class="FX",
                category="spot_quote", market_scope="SPOT",
                as_of_utc=as_of, max_age_seconds=60,
            )

        def record(record_id, event_time, receive_time, processing_time):
            return DataRecord(
                record_id=record_id, source_id="feed-a", source_version="rev1",
                symbol="EURUSD", asset_class="FX", category="spot_quote",
                event_time_utc=event_time, receive_time_utc=receive_time,
                processing_time_utc=processing_time, timezone_name="UTC",
                value=1.08, unit="quote", quality_status=DataStatus.VALID,
                confidence_metadata={"fixture": "offline"},
                version="1", market_scope="SPOT", rights_basis="LICENSED",
            )

        early_request = request("request-early", "2026-12-05T00:00:30Z")
        early_batch = ProviderBatch(
            request_id="request-early", source_id="feed-a", source_revision=1,
            adapter_id="fixture-adapter", adapter_version="1",
            source_version="rev1", rights_basis="LICENSED",
            received_at_utc="2026-12-05T00:00:13Z", complete=True,
            records=(record(
                "record-early", "2026-12-05T00:00:10Z",
                "2026-12-05T00:00:11Z", "2026-12-05T00:00:12Z",
            ),),
        )
        ingested = self.store.ingest_provider_batch(
            early_batch, request=early_request, actor_ref="offline-test",
            recorded_at_utc="2026-12-05T00:00:14Z",
        )
        self.assertTrue(ingested.persisted)
        self.assertTrue(ingested.validation.promotion_eligible)
        self.assertTrue(self.store.verify())

        # A later valid batch must not leak into an earlier historical replay.
        late_request = request("request-late", "2026-12-05T00:01:30Z")
        late_batch = ProviderBatch(
            request_id="request-late", source_id="feed-a", source_revision=1,
            adapter_id="fixture-adapter", adapter_version="1",
            source_version="rev1", rights_basis="LICENSED",
            received_at_utc="2026-12-05T00:01:13Z", complete=True,
            records=(record(
                "record-late", "2026-12-05T00:01:10Z",
                "2026-12-05T00:01:11Z", "2026-12-05T00:01:12Z",
            ),),
        )
        late_ingested = self.store.ingest_provider_batch(
            late_batch, request=late_request, actor_ref="offline-test",
            recorded_at_utc="2026-12-05T00:01:14Z",
        )
        self.assertTrue(late_ingested.persisted)

        # Reopen the persisted SQLite file before replay: this exercises durable
        # state recovery rather than only the original in-memory store handle.
        reopened = MGXIntegratedStore(self.live)
        replayed = reopened.load_provider_records(
            as_of_utc="2026-12-05T00:00:30Z", page_size=1,
        )
        self.assertEqual(tuple(row.record_id for row in replayed), ("record-early",))
        fused = reopened.fuse_persisted_gfimac_evidence(
            policies={"spot_quote": FreshnessPolicy("spot_quote", 60)},
            as_of_utc="2026-12-05T00:00:30Z",
        )
        self.assertEqual(fused.accepted_record_ids, ("record-early",))
        self.assertEqual(fused.rejected_record_ids, ())
        self.assertTrue(reopened.verify())

        duplicate_request = request("request-duplicate", "2026-12-05T00:00:30Z")
        duplicate = record(
            "duplicate-id", "2026-12-05T00:00:10Z",
            "2026-12-05T00:00:11Z", "2026-12-05T00:00:12Z",
        )
        duplicate_batch = ProviderBatch(
            request_id="request-duplicate", source_id="feed-a", source_revision=1,
            adapter_id="fixture-adapter", adapter_version="1",
            source_version="rev1", rights_basis="LICENSED",
            received_at_utc="2026-12-05T00:00:13Z", complete=True,
            records=(duplicate, duplicate),
        )
        before = self.store.phase3.count
        rejected = self.store.ingest_provider_batch(
            duplicate_batch, request=duplicate_request, actor_ref="offline-test",
            recorded_at_utc="2026-12-05T00:00:14Z",
        )
        self.assertFalse(rejected.persisted)
        self.assertFalse(rejected.validation.promotion_eligible)
        self.assertEqual(rejected.validation.disposition, "REJECTED")
        self.assertEqual(self.store.phase3.count, before)
        self.assertTrue(self.store.verify())


if __name__ == "__main__":
    unittest.main()
