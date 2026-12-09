from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from mgx.gfimac import CostClass, SourceContract, SourceStatus
from mgx.integrated_store import IntegratedStoreError, MGXIntegratedStore
from mgx.financial_intelligence_architecture import ResearchDisposition, ResearchGateResult
from mgx.research_pipeline import ResearchPipelineItem, ResearchPipelineReport
from mgx.mieds import (
    DataVerdict, Evidence, MarketKind, Opportunity, OpportunityScore,
    build_entry_map,
)
from mgx.phase3_runtime import IdempotencyConflict
from mgx.research_opportunity_ranker import (
    REQUIRED_COST_COMPONENTS, ResearchRankingContext,
)
from mgx.source_health import ObservationOutcome
from mgx.dq_decision_gate import DQEvidenceContext
from mgx.data_quality_evidence import (
    CalendarSnapshotEnvelope, CompletenessReview, CoverageManifest,
    CurrencyCodeType, CurrencyDefinition, CurrencyRegistry, MaintenanceStatus, MaintenanceWindow,
)
from mgx.economic_calendar import import_economic_calendar_csv
from mgx.instrument_registry import InstrumentContract, InstrumentRegistry, InstrumentStatus
from mgx.session_calendar import SessionDefinition


NOW = "2026-12-05T12:00:00Z"
OBSERVED = "2026-12-05T11:59:50Z"


def make_source(*, coverage=("EURUSD",), status=SourceStatus.REVIEWED):
    return SourceContract(
        source_id="feed-a",
        provider_name="Reviewed local fixture",
        source_type="market_data",
        official_url="https://example.test/market-data",
        data_categories=("spot_quote",),
        terms_reference="https://example.test/terms",
        cost_class=CostClass.FREE,
        rate_limit_reference="fixture-only",
        coverage=coverage,
        auth_method="none",
        update_cadence_seconds=60,
        status=status,
        reviewed_at_utc="2026-12-05T11:59:00Z",
    )


def make_opportunity(*, source_id="feed-a", risk="APPROVED"):
    entry = build_entry_map(
        side="BUY", entry_low=1.1, entry_high=1.101,
        ideal_entry=1.1005, trigger_price=1.101, stop_loss=1.099,
        take_profits=(1.103,), transaction_cost_price=0.0001,
        setup_expires_at_utc="2026-12-05T13:00:00Z",
    )
    evidence = Evidence(
        "evidence-1", "price", "persisted source-backed observation",
        (source_id,), OBSERVED, "M5", DataVerdict.PASS,
    )
    return Opportunity(
        "opp-1", "EURUSD", MarketKind.SPOT_FX, "BUY", "strategy-v1",
        "BREAKOUT", OBSERVED, DataVerdict.PASS, entry,
        OpportunityScore(86.0, "UNVALIDATED_BASELINE", ()),
        (evidence,), (), ("close below invalidation",), "BULLISH", "M5",
        "LOW", "GOOD", risk, "APPROVED",
    )


def make_context(*, spread=0.1):
    costs = {name: 0.1 for name in REQUIRED_COST_COMPONENTS}
    costs["spread"] = spread
    return ResearchRankingContext(
        mtf_status="VALIDATED",
        news_status="ASSESSED",
        costs=costs,
        cost_currency="USD",
        cost_basis="per_standard_lot",
        evidence_observed_at_utc={"evidence-1": OBSERVED},
    )


def make_dq_evidence_context(*, holiday_dates=(), completeness=CompletenessReview.MATCHED_TO_PUBLISHER,
                             symbol="EURUSD.a", coverage_review_status="REVIEWED"):
    source_url = "https://example.test/economic-calendar"
    csv_text = (
        "event_id,source_id,source_name,source_url,country,currency,event_name,impact,release_at_utc,status,observed_at_utc\n"
        f"event-1,OFFICIAL_A,Publisher,{source_url},US,USD,CPI,HIGH,2026-12-06T13:30:00Z,SCHEDULED,2026-12-05T11:59:40Z\n"
    )
    calendar = import_economic_calendar_csv(
        csv_text, imported_at_utc="2026-12-05T11:59:50Z",
    )
    session = SessionDefinition(
        "fixture-all-days", "Europe/London", (0, 1, 2, 3, 4, 5, 6),
        "00:00", "23:59", "fixture-v1",
    )
    coverage = CoverageManifest(
        manifest_id="coverage-fixture-1", broker_server_id="Broker-Demo",
        symbol=symbol, timeframe="M5",
        effective_from_utc="2026-01-01T00:00:00Z",
        effective_until_utc="2027-01-01T00:00:00Z",
        timezone_name="Europe/London", session_definition_version="fixture-v1",
        session_windows=(session,), holiday_dates=tuple(holiday_dates),
        holiday_evidence_refs=("local:holiday-calendar-reviewed",),
        maintenance_status=MaintenanceStatus.KNOWN,
        maintenance_windows=(MaintenanceWindow("2026-12-06T00:00:00Z", "2026-12-06T01:00:00Z"),),
        expected_bar_cadence_seconds=300, coverage_owner="test-operator",
        declared_at_utc="2026-01-01T00:00:00Z",
        broker_schedule_evidence_refs=("local:broker-schedule-review",),
        review_status=coverage_review_status,
        reviewed_by="test-reviewer" if coverage_review_status == "REVIEWED" else None,
        reviewed_at_utc="2026-12-05T11:59:55Z" if coverage_review_status == "REVIEWED" else None,
    )
    snapshot = CalendarSnapshotEnvelope(
        snapshot_id="calendar-snapshot-1", source_id="OFFICIAL_A",
        publisher_name="Publisher", publisher_snapshot_version="fixture-v1",
        publisher_published_at_utc="2026-12-05T11:59:30Z",
        captured_at_utc="2026-12-05T11:59:45Z",
        source_url=source_url, raw_sha256=calendar.raw_sha256,
        reported_period_start_utc="2026-12-05T00:00:00Z",
        reported_period_end_utc="2026-12-31T23:59:59Z",
        expected_event_count=1, imported_event_count=1,
        pagination_or_page_count="1", revision_reference="NONE",
        capture_method="MANUAL_DOWNLOAD", operator_id="test-operator",
        completeness_review=completeness,
        review_evidence_ref="local:publisher-comparison" if completeness == CompletenessReview.MATCHED_TO_PUBLISHER else None,
        reviewed_by="test-reviewer" if completeness == CompletenessReview.MATCHED_TO_PUBLISHER else None,
        reviewed_at_utc="2026-12-05T11:59:55Z" if completeness == CompletenessReview.MATCHED_TO_PUBLISHER else None,
    )
    currencies = CurrencyRegistry("iso-fixture-v1", (
        CurrencyDefinition("EUR", CurrencyCodeType.ISO4217_CURRENCY, "Euro",
                           "https://www.iso.org/iso-4217-currency-codes.html", "REVIEWED"),
        CurrencyDefinition("USD", CurrencyCodeType.ISO4217_CURRENCY, "US Dollar",
                           "https://www.iso.org/iso-4217-currency-codes.html", "REVIEWED"),
    ))
    contract = InstrumentContract(
        instrument_id="EURUSD", asset_class="FX", instrument_type="SPOT",
        venue_id="Broker-Demo", market_scope="SPOT_FX", broker_symbol=symbol,
        base_currency="EUR", quote_currency="USD", price_increment="0.00001",
        pip_size="0.0001", contract_size="100000", lot_minimum="0.01",
        lot_maximum="100", lot_step="0.01", quote_unit="USD per EUR",
        venue_timezone="Europe/London", session_calendar_id="FX_FIXTURE_V1",
        contract_version="1", status=InstrumentStatus.ACTIVE,
    )
    return DQEvidenceContext(
        coverage_manifest=coverage, calendar_snapshot=snapshot,
        calendar=calendar, instrument_registry=InstrumentRegistry((contract,)),
        currency_registry=currencies, venue_id="Broker-Demo",
        market_scope="SPOT_FX", exact_broker_symbol=symbol,
    )


class PersistedResearchRankingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = MGXIntegratedStore.create_new(Path(self.temp.name) / "mgx.sqlite3")
        self.store.sources.register(
            make_source(),
            event_id="source-revision-1",
            actor_ref="fixture",
            recorded_at_utc="2026-12-05T11:59:00Z",
            idempotency_key="source-register-1",
        )
        self.store.sources.observe(
            source_id="feed-a",
            outcome=ObservationOutcome.SUCCESS,
            observed_at_utc=OBSERVED,
            latency_ms=20,
            event_id="source-health-1",
            actor_ref="fixture",
            recorded_at_utc=OBSERVED,
            idempotency_key="source-health-idem-1",
        )

    def tearDown(self):
        self.temp.cleanup()

    def evaluate(self, *, context=None, opportunity=None, dq_context=None, **options):
        from mgx.research_opportunity_ranker import rank_research_opportunities as real_rank

        def rank_with_prevalidated_test_surveillance(*args, **kwargs):
            rows = tuple(args[0])
            kwargs["surveillance_state_by_opportunity"] = {
                row.opportunity_id: "RESEARCH_CONTINUE_NO_PATTERN_FLAGGED" for row in rows
            }
            return real_rank(rows, *args[1:], **kwargs)

        with patch(
            "mgx.research_opportunity_ranker.rank_research_opportunities",
            side_effect=rank_with_prevalidated_test_surveillance,
        ):
            return self.store.rank_and_persist_research_opportunities(
                (opportunity or make_opportunity(),),
                contexts_by_opportunity={"opp-1": context or make_context()},
                dq_evidence_by_opportunity={"opp-1": dq_context or make_dq_evidence_context()},
                now_utc=NOW,
                trigger_confirmations={"opp-1": True},
                actor_ref="local-reviewer-reference",
                event_id="ranking-run-1",
                idempotency_key="ranking-run-idem-1",
                **options,
            )

    def test_store_ranking_fails_closed_without_surveillance_clearance(self):
        result = self.store.rank_and_persist_research_opportunities(
            (make_opportunity(),),
            contexts_by_opportunity={"opp-1": make_context()},
            dq_evidence_by_opportunity={"opp-1": make_dq_evidence_context()},
            now_utc=NOW,
            trigger_confirmations={"opp-1": True},
            actor_ref="local-reviewer-reference",
            event_id="ranking-wait-run",
            idempotency_key="ranking-wait-run-idem",
        )
        self.assertEqual(result.report.scan.best_opportunities, ())
        self.assertEqual(
            result.report.scan.waiting_for_confirmation[0].reason,
            "surveillance_status_missing",
        )

    def test_store_owned_snapshot_ranks_and_persists_one_audit_event(self):
        result = self.evaluate()
        self.assertEqual(
            result.report.scan.best_opportunities[0].disposition,
            "CANDIDATE_FOR_HUMAN_REVIEW",
        )
        self.assertEqual(result.source_revisions, (("feed-a", 1),))
        self.assertEqual(
            result.source_health_states,
            (("feed-a", "RECENT_SUCCESS_REPORTED"),),
        )
        self.assertEqual(result.event.event_type, "analysis_run")
        self.assertEqual(
            result.event.payload["schema_version"],
            "MGX_RESEARCH_OPPORTUNITY_RANKING_V1",
        )
        self.assertEqual(result.event.payload["evidence_ids"], ["evidence-1"])
        self.assertEqual(
            result.event.payload["dq_evidence_status_by_opportunity"]["opp-1"]["dq03"],
            "COVERED",
        )
        self.assertEqual(
            result.event.payload["dq_evidence_inputs_by_opportunity"]["opp-1"]["calendar_import"]["raw_sha256"],
            result.event.payload["dq_evidence_status_by_opportunity"]["opp-1"]["calendar_raw_sha256"],
        )
        self.assertEqual(
            result.event.payload["dq_evidence_inputs_by_opportunity"]["opp-1"]["coverage_manifest"]["review_status"],
            "REVIEWED",
        )
        self.assertTrue(result.event.payload["human_review_required"])
        self.assertFalse(result.event.payload["execution_allowed"])
        self.assertFalse(result.event.payload["actor_ref_is_authenticated"])
        self.assertTrue(self.store.verify())


    def test_unreviewed_broker_schedule_is_insufficient_data_not_market_closed(self):
        context = make_dq_evidence_context(coverage_review_status="UNVERIFIED")
        result = self.evaluate(dq_context=context)
        self.assertEqual(result.report.scan.best_opportunities, ())
        self.assertEqual(
            result.report.scan.waiting_for_confirmation[0].reason,
            "DQ03:coverage_schedule_or_holidays_unreviewed",
        )
        self.assertEqual(
            result.event.payload["dq_evidence_status_by_opportunity"]["opp-1"]["dq03"],
            "COVERAGE_UNKNOWN",
        )

    def test_unreviewed_calendar_completeness_is_waited_and_persisted(self):
        context = make_dq_evidence_context(completeness=CompletenessReview.NOT_REVIEWED)
        result = self.evaluate(dq_context=context)
        self.assertEqual(result.report.scan.best_opportunities, ())
        self.assertEqual(
            result.report.scan.waiting_for_confirmation[0].reason,
            "DQ04:publisher_completeness_not_manually_verified",
        )
        self.assertEqual(
            result.event.payload["dq_evidence_status_by_opportunity"]["opp-1"]["dq04"],
            "CALENDAR_COMPLETENESS_UNKNOWN",
        )

    def test_declared_holiday_for_exact_broker_symbol_is_no_trade(self):
        context = make_dq_evidence_context(holiday_dates=("2026-12-05",))
        result = self.evaluate(dq_context=context)
        self.assertEqual(result.report.scan.best_opportunities, ())
        self.assertEqual(result.report.scan.no_trade_candidates[0].disposition, "NO_TRADE")
        self.assertEqual(
            result.event.payload["dq_evidence_status_by_opportunity"]["opp-1"]["dq03"],
            "NOT_COVERED",
        )

    def test_unreviewed_currency_or_instrument_identity_never_reaches_ranker(self):
        context = make_dq_evidence_context()
        context.currency_registry._entries["USD"] = CurrencyDefinition(
            "USD", CurrencyCodeType.ISO4217_CURRENCY, "US Dollar",
            "https://www.iso.org/iso-4217-currency-codes.html", "UNVERIFIED",
        )
        result = self.evaluate(dq_context=context)
        self.assertEqual(result.report.scan.best_opportunities, ())
        self.assertTrue(result.report.scan.waiting_for_confirmation)
        self.assertEqual(
            result.event.payload["dq_evidence_status_by_opportunity"]["opp-1"]["dq06"],
            "INSTRUMENT_MAPPING_UNKNOWN",
        )

    def test_end_to_end_ranked_opportunity_links_to_final_gate_audit(self):
        ranking = self.evaluate()
        self.assertEqual(ranking.event.event_type, "analysis_run")
        blocked_report = ResearchPipelineReport(
            scan_report=ranking.report.scan,
            evaluations=(ResearchPipelineItem(
                opportunity_id="opp-1",
                scan_disposition="CANDIDATE_FOR_HUMAN_REVIEW",
                gate_result=ResearchGateResult(
                    ResearchDisposition.INSUFFICIENT_DATA,
                    ("typed_strategy_review_not_supplied",),
                ),
            ),),
        )
        decision = self.store.persist_research_pipeline_report(
            blocked_report,
            actor_ref="local-reviewer-reference",
            recorded_at_utc=NOW,
            event_id="gate-run-1",
            idempotency_key="gate-run-idem-1",
            ranking_event_id=ranking.event.event_id,
        )
        reference = decision.payload["ranking_reference"]
        self.assertEqual(reference["event_id"], ranking.event.event_id)
        self.assertEqual(reference["event_type"], "analysis_run")
        self.assertEqual(reference["sequence"], ranking.event.sequence)
        self.assertEqual(reference["event_hash"], ranking.event.event_hash)
        page, cursor, has_more = self.store.list_research_gate_decisions_page(
            after_sequence=0, limit=100,
        )
        self.assertEqual(len(page), 1)
        self.assertEqual(page[0].event_hash, decision.event_hash)
        self.assertEqual(cursor, decision.sequence)
        self.assertFalse(has_more)
        self.assertTrue(self.store.verify())

    def test_ready_final_gate_cannot_link_waiting_ranking_result(self):
        waiting = self.evaluate(opportunity=make_opportunity(risk="WAIT"))
        self.assertEqual(waiting.report.scan.best_opportunities, ())
        self.assertTrue(waiting.report.scan.waiting_for_confirmation)
        with self.assertRaisesRegex(
            IntegratedStoreError,
            "ready_research_opportunity_not_ranked_for_human_review",
        ):
            self.store._resolve_research_ranking_reference(
                waiting.event.event_id,
                [{
                    "opportunity_id": "opp-1",
                    "research_disposition": "READY_FOR_HUMAN_REVIEW",
                    "strategy_validation": None,
                    "pre_trade_council": None,
                }],
            )

    def test_ready_final_gate_requires_persisted_account_guard_reference(self):
        ranking = self.evaluate()
        with self.assertRaisesRegex(
            IntegratedStoreError,
            "ready_research_account_guard_reference_required",
        ):
            self.store._resolve_research_ranking_reference(
                ranking.event.event_id,
                [{
                    "opportunity_id": "opp-1",
                    "research_disposition": "READY_FOR_HUMAN_REVIEW",
                    "strategy_validation": None,
                    "pre_trade_council": None,
                }],
            )

    def test_identical_retry_is_idempotent_and_does_not_duplicate_audit(self):
        first = self.evaluate()
        count = self.store.phase3.count
        second = self.evaluate()
        self.assertEqual(second.event.sequence, first.event.sequence)
        self.assertEqual(self.store.phase3.count, count)
        self.assertTrue(self.store.verify())

    def test_same_idempotency_key_with_changed_context_is_rejected(self):
        self.evaluate()
        with self.assertRaises(IdempotencyConflict):
            self.evaluate(context=make_context(spread=0.2))

    def test_caller_cannot_override_store_managed_source_health(self):
        with self.assertRaisesRegex(
            IntegratedStoreError, "source_health_and_surveillance_are_store_managed"
        ):
            self.evaluate(source_health_state_by_id={"feed-a": "RECENT_SUCCESS_REPORTED"})

    def test_unregistered_evidence_source_never_reaches_ranked_queue(self):
        result = self.evaluate(opportunity=make_opportunity(source_id="unknown-feed"))
        self.assertEqual(result.report.scan.best_opportunities, ())
        self.assertEqual(
            result.report.scan.waiting_for_confirmation[0].reason,
            "source_health_not_eligible",
        )
        self.assertEqual(
            result.source_health_states,
            (("unknown-feed", "SOURCE_NOT_REGISTERED"),),
        )

    def test_source_scope_mismatch_never_reaches_ranked_queue(self):
        self.store.sources.register(
            make_source(coverage=("XAUUSD",)),
            event_id="source-revision-2",
            actor_ref="fixture",
            recorded_at_utc="2026-12-05T11:59:55Z",
            idempotency_key="source-register-2",
            expected_revision=1,
        )
        result = self.evaluate()
        self.assertEqual(result.report.scan.best_opportunities, ())
        self.assertEqual(
            result.report.scan.waiting_for_confirmation[0].reason,
            "source_health_not_eligible",
        )
        self.assertEqual(
            result.source_health_states,
            (("feed-a", "SOURCE_SCOPE_MISMATCH"),),
        )

    def test_risk_veto_survives_persisted_ranking_integration(self):
        result = self.evaluate(opportunity=make_opportunity(risk="VETO"))
        self.assertEqual(result.report.scan.best_opportunities, ())
        self.assertEqual(
            result.report.scan.rejected_opportunities[0].reason,
            "risk_or_prop_veto",
        )

    def test_extra_context_for_unknown_opportunity_is_rejected(self):
        with self.assertRaisesRegex(
            IntegratedStoreError, "context_manifest_mismatch"
        ):
            self.store.rank_and_persist_research_opportunities(
                (make_opportunity(),),
                contexts_by_opportunity={
                    "opp-1": make_context(),
                    "not-in-run": make_context(),
                },
                dq_evidence_by_opportunity={"opp-1": make_dq_evidence_context()},
                now_utc=NOW,
                trigger_confirmations={"opp-1": True},
                actor_ref="reviewer",
                event_id="ranking-run-extra",
                idempotency_key="ranking-run-extra-idem",
            )

    def test_caller_attribution_does_not_claim_authenticated_identity(self):
        result = self.evaluate()
        self.assertEqual(result.event.actor_ref, "local-reviewer-reference")
        self.assertFalse(result.event.payload["actor_ref_is_authenticated"])


if __name__ == "__main__":
    unittest.main()
