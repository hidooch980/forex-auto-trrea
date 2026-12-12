import unittest
import dataclasses
from types import SimpleNamespace
from unittest.mock import patch

from mgx.gfimac import DataRecord, DataStatus, FreshnessPolicy, FusionResult, SourceStatus
from mgx.mieds import (
    DataVerdict, EntryMap, MarketKind, Opportunity, OpportunityScore,
    OpportunityScanItem, OpportunityScanReport, build_entry_map,
)
from mgx.session_calendar import SessionDefinition
from mgx.dq_decision_gate import DQEvidenceContext
from mgx.data_quality_evidence import (
    CalendarSnapshotEnvelope, CompletenessReview, CoverageManifest,
    CurrencyCodeType, CurrencyDefinition, CurrencyRegistry, MaintenanceStatus, MaintenanceWindow,
)
from mgx.economic_calendar import import_economic_calendar_csv
from mgx.instrument_registry import InstrumentContract, InstrumentRegistry, InstrumentStatus
from mgx.technical_hypothesis_generator import StructureHypothesis
from mgx.technical_research_pipeline import (
    TechnicalResearchPipelineError,
    assemble_structure_hypothesis_for_mieds,
    build_mieds_research_context,
    discover_persisted_structure_hypotheses,
    persist_technical_research_assembly,
)


AS_OF = "2026-12-05T10:40:00Z"
TIMES = tuple(f"2026-12-05T10:{minute:02d}:00Z" for minute in range(0, 35, 5))
OHLC = (
    (9.5, 10.0, 9.0, 9.5),
    (10.0, 11.0, 9.5, 10.5),
    (11.0, 12.0, 10.0, 11.5),
    (10.5, 11.0, 9.8, 10.0),
    (10.0, 10.8, 9.5, 10.5),
    (10.5, 11.5, 10.0, 11.0),
    (11.5, 13.0, 11.0, 12.8),
)


def records():
    result = []
    for i, (opened, high, low, close) in enumerate(OHLC):
        result.append(DataRecord(
            record_id=f"ohlc-{i}", source_id="src-ohlc", source_version="rev-1",
            symbol="EURUSD", asset_class="FX", category="ohlc_candles",
            event_time_utc=TIMES[i], receive_time_utc="2026-12-05T10:36:00Z",
            processing_time_utc="2026-12-05T10:37:00Z", timezone_name="UTC",
            value={"open": opened, "high": high, "low": low, "close": close},
            unit="OHLC", quality_status=DataStatus.VALID,
            confidence_metadata={"timeframe": "M5"}, version="1",
            market_scope="SPOT", rights_basis="LICENSED",
        ))
    return tuple(result)


class PersistedStore:
    def __init__(self, rows=None, health="RECENT_SUCCESS_REPORTED"):
        self.rows = tuple(records() if rows is None else rows)
        self.health = health
        self.fused = None
        self.phase3 = SimpleNamespace(append=self._append)
        self.events = []

    def gfimac_snapshot_details(self, *, as_of_utc):
        registry = SimpleNamespace(
            get=lambda source_id: SimpleNamespace(status=SourceStatus.REVIEWED)
        )
        return registry, {"src-ohlc": self.health}, {"src-ohlc": 1}

    def load_provider_records(self, *, as_of_utc, after_sequence=0, page_size=500):
        return self.rows

    def fuse_evidence(self, rows, *, policies, as_of_utc, conflict_tolerance=None,
                      time_tolerance_seconds=None):
        self.fused = tuple(rows)
        return FusionResult(
            accepted_record_ids=tuple(row.record_id for row in rows),
            warning_record_ids=(), rejected_record_ids=(), conflicts=(),
            status="VALID", evidence_hash="a" * 64,
        )

    def scan_opportunities(self, opportunities, **kwargs):
        from mgx.mieds import scan_opportunities
        return scan_opportunities(
            opportunities, source_health_state_by_id={"src-ohlc": self.health},
            require_source_health=True, **kwargs,
        )

    def _append(self, **kwargs):
        self.events.append(kwargs)
        return kwargs


def session_defs():
    return (SessionDefinition(
        session_id="all-day", timezone_name="UTC", weekdays=(0, 1, 2, 3, 4, 5, 6),
        open_local="00:00", close_local="23:59", version="test-v1",
    ),)


def analyst_draft(hypothesis, *, direction=None, opportunity_id=None, timeframe=None):
    side = direction or hypothesis.direction
    entry = build_entry_map(
        side=side, entry_low=11.4, entry_high=11.6, ideal_entry=11.5,
        trigger_price=11.6 if side == "BUY" else 11.4,
        stop_loss=11.0 if side == "BUY" else 12.0,
        take_profits=(12.5,) if side == "BUY" else (10.5,),
        transaction_cost_price=0.01,
        setup_expires_at_utc="2026-12-05T11:00:00Z",
    )
    return Opportunity(
        opportunity_id=opportunity_id or hypothesis.hypothesis_id,
        instrument_id="EURUSD", market_kind=MarketKind.SPOT_FX, direction=side,
        strategy_id="analyst-confirmed-swing-break-v1",
        setup_type=hypothesis.setup_type, as_of_utc=AS_OF,
        data_verdict=DataVerdict.PASS, entry_map=entry,
        score=OpportunityScore(None, "UNSCORED", ("counter_case", "costs", "risk")),
        supporting_evidence=(), contradictory_evidence=(),
        invalidation_conditions=(hypothesis.invalidation_condition,),
        higher_timeframe_bias="UNVERIFIED", entry_timeframe=timeframe or hypothesis.timeframe,
        news_risk="UNVERIFIED", execution_quality="UNVERIFIED",
        risk_gate="WAIT", prop_gate="RULE_UNVERIFIED",
    )


def dq_context():
    source_url = "https://example.test/economic-calendar"
    csv_text = (
        "event_id,source_id,source_name,source_url,country,currency,event_name,impact,release_at_utc,status,observed_at_utc\n"
        f"event-1,OFFICIAL_A,Publisher,{source_url},US,USD,CPI,HIGH,2026-12-06T13:30:00Z,SCHEDULED,2026-12-05T10:39:40Z\n"
    )
    calendar = import_economic_calendar_csv(csv_text, imported_at_utc="2026-12-05T10:39:50Z")
    coverage = CoverageManifest(
        manifest_id="technical-coverage-1", broker_server_id="Example Broker",
        symbol="EURUSD.a", timeframe="M5",
        effective_from_utc="2026-01-01T00:00:00Z",
        effective_until_utc="2027-01-01T00:00:00Z",
        timezone_name="Europe/London", session_definition_version="fixture-v1",
        session_windows=(SessionDefinition(
            "all-days", "Europe/London", (0, 1, 2, 3, 4, 5, 6),
            "00:00", "23:59", "fixture-v1",
        ),),
        holiday_dates=(), holiday_evidence_refs=("local:holiday-calendar-reviewed",),
        maintenance_status=MaintenanceStatus.KNOWN,
        maintenance_windows=(MaintenanceWindow("2026-12-06T00:00:00Z", "2026-12-06T01:00:00Z"),),
        expected_bar_cadence_seconds=300, coverage_owner="test-operator",
        declared_at_utc="2026-01-01T00:00:00Z",
        broker_schedule_evidence_refs=("local:broker-schedule",),
        review_status="REVIEWED", reviewed_by="test-reviewer",
        reviewed_at_utc="2026-12-05T10:39:55Z",
    )
    snapshot = CalendarSnapshotEnvelope(
        snapshot_id="technical-calendar-snapshot", source_id="OFFICIAL_A",
        publisher_name="Publisher", publisher_snapshot_version="fixture-v1",
        publisher_published_at_utc="2026-12-05T10:39:30Z",
        captured_at_utc="2026-12-05T10:39:45Z",
        source_url=source_url, raw_sha256=calendar.raw_sha256,
        reported_period_start_utc="2026-12-05T00:00:00Z",
        reported_period_end_utc="2026-12-31T23:59:59Z",
        expected_event_count=1, imported_event_count=1,
        pagination_or_page_count="1", revision_reference="NONE",
        capture_method="MANUAL_DOWNLOAD", operator_id="test-operator",
        completeness_review=CompletenessReview.MATCHED_TO_PUBLISHER,
        review_evidence_ref="local:publisher-review", reviewed_by="reviewer:1",
        reviewed_at_utc="2026-12-05T10:39:55Z",
    )
    currencies = CurrencyRegistry("iso-fixture-v1", (
        CurrencyDefinition("EUR", CurrencyCodeType.ISO4217_CURRENCY, "Euro",
                           "https://www.iso.org/iso-4217-currency-codes.html", "REVIEWED"),
        CurrencyDefinition("USD", CurrencyCodeType.ISO4217_CURRENCY, "US Dollar",
                           "https://www.iso.org/iso-4217-currency-codes.html", "REVIEWED"),
    ))
    contract = InstrumentContract(
        instrument_id="EURUSD", asset_class="FX", instrument_type="SPOT",
        venue_id="Example Broker", market_scope="SPOT_FX", broker_symbol="EURUSD.a",
        base_currency="EUR", quote_currency="USD", price_increment="0.00001",
        pip_size="0.0001", contract_size="100000", lot_minimum="0.01",
        lot_maximum="100", lot_step="0.01", quote_unit="USD per EUR",
        venue_timezone="Europe/London", session_calendar_id="FX_FIXTURE_V1",
        contract_version="1", status=InstrumentStatus.ACTIVE,
    )
    return DQEvidenceContext(
        coverage_manifest=coverage, calendar_snapshot=snapshot,
        calendar=calendar, instrument_registry=InstrumentRegistry((contract,)),
        currency_registry=currencies, venue_id="Example Broker",
        market_scope="SPOT_FX", exact_broker_symbol="EURUSD.a",
    )


class TechnicalResearchPipelineTests(unittest.TestCase):
    def setUp(self):
        self.store = PersistedStore()
        self.intake = discover_persisted_structure_hypotheses(
            self.store, symbol="EURUSD", asset_class="FX", market_scope="SPOT",
            policies={"ohlc_candles": FreshnessPolicy("ohlc_candles", 3600)},
            as_of_utc=AS_OF,
        )

    def test_discovery_reads_persisted_store_and_fuses_before_hypothesis_generation(self):
        self.assertIsNotNone(self.store.fused)
        self.assertEqual(len(self.store.fused), 7)
        self.assertEqual(self.intake.generation.status, "HYPOTHESES_FOR_HUMAN_REVIEW")
        self.assertEqual(len(self.intake.generation.hypotheses), 1)
        self.assertIsNotNone(self.intake.structural_generation)
        self.assertEqual(self.intake.structural_generation.instrument_id, "EURUSD")
        self.assertEqual(self.intake.structural_generation.asset_class, "FX")
        self.assertEqual(self.intake.structural_generation.market_scope, "SPOT")
        self.assertFalse(self.intake.structural_generation.execution_allowed)
        self.assertFalse(self.intake.execution_allowed)

    def test_unhealthy_source_blocks_discovery(self):
        store = PersistedStore(health="OBSERVATION_STALE")
        intake = discover_persisted_structure_hypotheses(
            store, symbol="EURUSD", asset_class="FX", market_scope="SPOT",
            policies={"ohlc_candles": FreshnessPolicy("ohlc_candles", 3600)},
            as_of_utc=AS_OF,
        )
        self.assertEqual(intake.generation.status, "BLOCKED")
        self.assertEqual(intake.generation.hypotheses, ())
        self.assertIsNone(intake.structural_generation)
        self.assertIsNone(store.fused)

    def test_assembly_requires_generated_support_and_counter_review(self):
        hypothesis = self.intake.generation.hypotheses[0]
        with self.assertRaises(TechnicalResearchPipelineError):
            assemble_structure_hypothesis_for_mieds(
                self.store, self.intake, hypothesis, analyst_draft(hypothesis),
                supporting_record_ids=("ohlc-6",), counter_record_ids=(),
                counter_evidence_reviewed=False, reviewer_ref="reviewer:1",
                session_definitions=session_defs(), now_utc=AS_OF, trigger_confirmed=True,
            )

    def test_identity_direction_and_timeframe_must_match_hypothesis(self):
        hypothesis = self.intake.generation.hypotheses[0]
        with self.assertRaises(TechnicalResearchPipelineError):
            assemble_structure_hypothesis_for_mieds(
                self.store, self.intake, hypothesis,
                analyst_draft(hypothesis, direction="SELL"),
                supporting_record_ids=hypothesis.supporting_record_ids, counter_record_ids=(),
                counter_evidence_reviewed=True, reviewer_ref="reviewer:1",
                session_definitions=session_defs(), now_utc=AS_OF, trigger_confirmed=True,
            )
        with self.assertRaises(TechnicalResearchPipelineError):
            assemble_structure_hypothesis_for_mieds(
                self.store, self.intake, hypothesis,
                analyst_draft(hypothesis, timeframe="H1"),
                supporting_record_ids=hypothesis.supporting_record_ids, counter_record_ids=(),
                counter_evidence_reviewed=True, reviewer_ref="reviewer:1",
                session_definitions=session_defs(), now_utc=AS_OF, trigger_confirmed=True,
            )

    def test_hypothesis_is_bound_to_persisted_mieds_evidence_and_scanned(self):
        hypothesis = self.intake.generation.hypotheses[0]
        result = assemble_structure_hypothesis_for_mieds(
            self.store, self.intake, hypothesis, analyst_draft(hypothesis),
            supporting_record_ids=hypothesis.supporting_record_ids,
            counter_record_ids=("ohlc-3",), counter_evidence_reviewed=True,
            reviewer_ref="analyst:review-17", session_definitions=session_defs(),
            now_utc=AS_OF, trigger_confirmed=True,
        )
        self.assertEqual(
            tuple(e.evidence_id for e in result.assembly.opportunity.supporting_evidence),
            hypothesis.supporting_record_ids,
        )
        self.assertEqual(
            tuple(e.evidence_id for e in result.assembly.opportunity.contradictory_evidence),
            ("ohlc-3",),
        )
        self.assertTrue(result.assembly.opportunity.contradictory_evidence[0].is_counter_evidence)
        self.assertTrue(result.counter_evidence_reviewed)
        self.assertFalse(result.execution_allowed)
        self.assertTrue(result.human_review_required)


    def test_gfimac_assembly_builds_immutable_mieds_context_without_persistence(self):
        hypothesis = self.intake.generation.hypotheses[0]
        result = assemble_structure_hypothesis_for_mieds(
            self.store, self.intake, hypothesis, analyst_draft(hypothesis),
            supporting_record_ids=hypothesis.supporting_record_ids,
            counter_record_ids=("ohlc-3",), counter_evidence_reviewed=True,
            reviewer_ref="analyst:review-17", session_definitions=session_defs(),
            now_utc=AS_OF, trigger_confirmed=True,
        )
        events_before = tuple(self.store.events)
        context = build_mieds_research_context(
            result,
            surveillance_state_by_opportunity={
                result.assembly.opportunity.opportunity_id:
                    "RESEARCH_CONTINUE_NO_PATTERN_FLAGGED"
            },
        )
        self.assertEqual(context.opportunities, (result.assembly.opportunity,))
        self.assertEqual(context.gfimac_evidence_hash, result.evidence_hash)
        self.assertEqual(context.dataset_id, result.evidence_hash)
        self.assertEqual(context.snapshot_record_ids, result.snapshot_record_ids)
        self.assertEqual(context.source_revisions, (("src-ohlc", 1),))
        self.assertEqual(context.source_health_states,
                         (("src-ohlc", "RECENT_SUCCESS_REPORTED"),))
        self.assertEqual(context.trigger_confirmations,
                         ((result.assembly.opportunity.opportunity_id, True),))
        self.assertEqual(context.counter_evidence_reviewed, True)
        self.assertEqual(context.reviewer_ref, "analyst:review-17")
        self.assertFalse(context.execution_allowed)
        self.assertEqual(tuple(self.store.events), events_before)


    def test_gfimac_snapshot_context_is_consumed_by_the_single_mgx_core(self):
        from mgx.orchestrator import MGXCore, ResearchRequest

        hypothesis = self.intake.generation.hypotheses[0]
        result = assemble_structure_hypothesis_for_mieds(
            self.store, self.intake, hypothesis, analyst_draft(hypothesis),
            supporting_record_ids=hypothesis.supporting_record_ids,
            counter_record_ids=("ohlc-3",), counter_evidence_reviewed=True,
            reviewer_ref="analyst:review-17", session_definitions=session_defs(),
            now_utc=AS_OF, trigger_confirmed=True,
        )
        context = build_mieds_research_context(
            result,
            surveillance_state_by_opportunity={
                result.assembly.opportunity.opportunity_id:
                    "RESEARCH_CONTINUE_NO_PATTERN_FLAGGED"
            },
        )
        core_result = MGXCore().run_research(ResearchRequest(
            request_id="gfimac-mieds-core-integration",
            instrument_id="EURUSD",
            hall_id="FOREX",
            as_of_utc=AS_OF,
            mieds_context=context,
            require_mieds_context=True,
        ))
        self.assertIsNotNone(core_result.mieds_result)
        self.assertEqual(core_result.mieds_result.context_digest,
                         __import__("hashlib").sha256(repr(context).encode("utf-8")).hexdigest())
        self.assertFalse(core_result.execution_allowed)
        self.assertIsNone(core_result.command)
        self.assertFalse(core_result.mieds_result.execution_allowed)
        self.assertIsNone(core_result.mieds_result.command)

    def test_gfimac_to_mieds_adapter_requires_explicit_surveillance_state(self):
        hypothesis = self.intake.generation.hypotheses[0]
        result = assemble_structure_hypothesis_for_mieds(
            self.store, self.intake, hypothesis, analyst_draft(hypothesis),
            supporting_record_ids=hypothesis.supporting_record_ids,
            counter_record_ids=("ohlc-3",), counter_evidence_reviewed=True,
            reviewer_ref="analyst:review-17", session_definitions=session_defs(),
            now_utc=AS_OF, trigger_confirmed=True,
        )
        with self.assertRaisesRegex(
            TechnicalResearchPipelineError, "explicit_mieds_surveillance_state_required"
        ):
            build_mieds_research_context(result, surveillance_state_by_opportunity={})

    def test_gfimac_to_mieds_adapter_rejects_tampered_snapshot_hash(self):
        hypothesis = self.intake.generation.hypotheses[0]
        result = assemble_structure_hypothesis_for_mieds(
            self.store, self.intake, hypothesis, analyst_draft(hypothesis),
            supporting_record_ids=hypothesis.supporting_record_ids,
            counter_record_ids=("ohlc-3",), counter_evidence_reviewed=True,
            reviewer_ref="analyst:review-17", session_definitions=session_defs(),
            now_utc=AS_OF, trigger_confirmed=True,
        )
        forged = dataclasses.replace(result, evidence_hash="b" * 64)
        with self.assertRaisesRegex(
            TechnicalResearchPipelineError, "mieds_context_gfimac_snapshot_not_valid"
        ):
            build_mieds_research_context(
                forged,
                surveillance_state_by_opportunity={
                    result.assembly.opportunity.opportunity_id:
                        "RESEARCH_CONTINUE_NO_PATTERN_FLAGGED"
                },
            )

    def test_persistence_records_discovered_event_without_granting_authority(self):
        hypothesis = self.intake.generation.hypotheses[0]
        result = assemble_structure_hypothesis_for_mieds(
            self.store, self.intake, hypothesis, analyst_draft(hypothesis),
            supporting_record_ids=hypothesis.supporting_record_ids,
            counter_record_ids=("ohlc-3",), counter_evidence_reviewed=True,
            reviewer_ref="analyst:review-17", session_definitions=session_defs(),
            now_utc=AS_OF, trigger_confirmed=True,
        )
        event = persist_technical_research_assembly(self.store, result)
        replay = persist_technical_research_assembly(self.store, result)
        self.assertEqual(event["event_type"], "analysis_run")
        self.assertEqual(event["actor_ref"], "analyst:review-17")
        self.assertTrue(event["payload"]["counter_evidence_reviewed"])
        self.assertEqual(event["payload"]["counter_evidence_record_ids"], ["ohlc-3"])
        self.assertEqual(event["payload"]["gfimac_evidence_hash"], result.evidence_hash)
        self.assertEqual(event["payload"]["snapshot_record_ids"], list(result.snapshot_record_ids))
        self.assertEqual(event["payload"]["asset_class"], result.snapshot.asset_class)
        self.assertEqual(event["payload"]["market_scope"], result.snapshot.market_scope)
        self.assertTrue(event["payload"]["trigger_confirmed"])
        self.assertEqual(event["payload"]["related_structural_hypothesis_ids"], list(result.related_structural_hypothesis_ids))
        self.assertEqual(event["event_id"], replay["event_id"])
        self.assertEqual(event["idempotency_key"], replay["idempotency_key"])
        self.assertFalse(event["payload"]["execution_allowed"])
        forged_authority = dataclasses.replace(result, execution_allowed=True)
        with self.assertRaises(TechnicalResearchPipelineError):
            persist_technical_research_assembly(self.store, forged_authority)

    def test_forged_intake_report_cannot_bypass_snapshot_replay(self):
        hypothesis = self.intake.generation.hypotheses[0]
        forged = dataclasses.replace(
            hypothesis, hypothesis_id="forged-but-injected",
            supporting_record_ids=("fabricated-record",),
        )
        forged_generation = dataclasses.replace(self.intake.generation, hypotheses=(forged,))
        forged_intake = dataclasses.replace(self.intake, generation=forged_generation)
        with self.assertRaises(TechnicalResearchPipelineError):
            assemble_structure_hypothesis_for_mieds(
                self.store, forged_intake, forged, analyst_draft(forged),
                supporting_record_ids=("fabricated-record",), counter_record_ids=(),
                counter_evidence_reviewed=True, reviewer_ref="reviewer:forged",
                session_definitions=session_defs(), now_utc=AS_OF, trigger_confirmed=True,
            )

    def test_duplicate_evidence_identifiers_rejected_before_assembly(self):
        hypothesis = self.intake.generation.hypotheses[0]
        duplicate_ids = hypothesis.supporting_record_ids + (hypothesis.supporting_record_ids[0],)
        with self.assertRaises(TechnicalResearchPipelineError):
            assemble_structure_hypothesis_for_mieds(
                self.store, self.intake, hypothesis, analyst_draft(hypothesis),
                supporting_record_ids=duplicate_ids, counter_record_ids=(),
                counter_evidence_reviewed=True, reviewer_ref="reviewer:1",
                session_definitions=session_defs(), now_utc=AS_OF, trigger_confirmed=True,
            )

    def test_persistence_reloads_snapshot_from_journal_and_rejects_tampered_ohlc(self):
        hypothesis = self.intake.generation.hypotheses[0]
        result = assemble_structure_hypothesis_for_mieds(
            self.store, self.intake, hypothesis, analyst_draft(hypothesis),
            supporting_record_ids=hypothesis.supporting_record_ids,
            counter_record_ids=("ohlc-3",), counter_evidence_reviewed=True,
            reviewer_ref="analyst:review-18", session_definitions=session_defs(),
            now_utc=AS_OF, trigger_confirmed=True,
        )
        records = list(result.snapshot.records)
        first = records[0]
        changed_value = dict(first.value)
        changed_value["close"] = float(changed_value["close"]) + 0.01
        records[0] = dataclasses.replace(first, value=changed_value)
        tampered_snapshot = dataclasses.replace(result.snapshot, records=tuple(records))
        forged = dataclasses.replace(result, snapshot=tampered_snapshot)
        with self.assertRaisesRegex(TechnicalResearchPipelineError,
                                    "persisted_snapshot_store_replay_mismatch"):
            persist_technical_research_assembly(self.store, forged)

    def test_persistence_rejects_tampered_snapshot_manifest(self):
        hypothesis = self.intake.generation.hypotheses[0]
        result = assemble_structure_hypothesis_for_mieds(
            self.store, self.intake, hypothesis, analyst_draft(hypothesis),
            supporting_record_ids=hypothesis.supporting_record_ids,
            counter_record_ids=("ohlc-3",), counter_evidence_reviewed=True,
            reviewer_ref="analyst:review-17", session_definitions=session_defs(),
            now_utc=AS_OF, trigger_confirmed=True,
        )
        tampered_snapshot = dataclasses.replace(
            result.snapshot, record_ids=("tampered-record",),
        )
        forged = dataclasses.replace(result, snapshot=tampered_snapshot)
        with self.assertRaisesRegex(TechnicalResearchPipelineError,
                                    "assembly_audit_manifest_invalid"):
            persist_technical_research_assembly(self.store, forged)

    def test_hypothesis_not_from_report_rejected(self):
        forged = StructureHypothesis(
            hypothesis_id="forged", instrument_id="EURUSD", asset_class="FX",
            market_scope="SPOT", timeframe="M5", direction="BUY",
            setup_type="CONFIRMED_SWING_BREAK", as_of_utc=AS_OF,
            break_time_utc=AS_OF, broken_swing_price=1.0, pivot_time_utc=AS_OF,
            pivot_price=1.0, supporting_record_ids=("fake",),
            counter_evidence_record_ids=(), invalidation_condition="close_back_below",
        )
        with self.assertRaises(TechnicalResearchPipelineError):
            assemble_structure_hypothesis_for_mieds(
                self.store, self.intake, forged, analyst_draft(forged),
                supporting_record_ids=("fake",), counter_record_ids=(),
                counter_evidence_reviewed=True, reviewer_ref="reviewer:1",
                session_definitions=session_defs(), now_utc=AS_OF, trigger_confirmed=True,
            )


    def test_technical_assembly_routes_through_account_survival_and_links_final_gate(self):
        from dataclasses import replace
        from types import SimpleNamespace

        from mgx.account_survival import (
            AccountProfile, AccountSnapshot, AccountType, AccountLimitPolicy,
            DrawdownMode, LimitKind, MeasurementBasis, PositionSizeRequest,
            TradeProposal as AccountTradeProposal,
        )
        from mgx.financial_intelligence_architecture import (
            ResearchDisposition, ResearchGateResult, ResearchPacket,
        )
        from mgx.pre_trade_council import (
            CouncilResult, CouncilStatus, PreTradeCouncilEnvelope,
            TradeProposal as CouncilTradeProposal, TradeSide,
        )
        from mgx.research_pipeline import (
            AccountRiskContext, AccountTradeRequest, AccountRiskEvaluation,
            ResearchPipelineItem, ResearchPipelineReport,
        )
        from mgx.strategy_validation import (
            StrategyValidationReport, ValidationDisposition,
        )
        from mgx.technical_research_pipeline import (
            evaluate_and_persist_technical_account_research,
        )
        from mgx.research_opportunity_ranker import REQUIRED_COST_COMPONENTS, ResearchRankingContext

        hypothesis = self.intake.generation.hypotheses[0]
        draft = replace(
            analyst_draft(hypothesis),
            score=OpportunityScore(90.0, "UNVALIDATED_BASELINE", ()),
        )
        result = assemble_structure_hypothesis_for_mieds(
            self.store, self.intake, hypothesis, draft,
            supporting_record_ids=hypothesis.supporting_record_ids,
            counter_record_ids=("ohlc-3",), counter_evidence_reviewed=True,
            reviewer_ref="analyst:bridge-test", session_definitions=session_defs(),
            now_utc=AS_OF, trigger_confirmed=True,
        )
        opportunity = result.assembly.opportunity
        evidence_rows = opportunity.supporting_evidence + opportunity.contradictory_evidence
        evidence_ids = tuple(sorted(row.evidence_id for row in evidence_rows))
        source_ids = tuple(sorted({source_id for row in evidence_rows for source_id in row.source_ids}))

        profile = AccountProfile(
            "real-account-1", AccountType.REAL, "Example Broker", "USD",
            "UTC", "00:00", 10000, 100, 50, "real-rules-v1",
        )
        rules = AccountLimitPolicy(
            "real-rules-v1", "Example Broker", "v1",
            "https://broker.example/rules", "2026-12-05T10:30:00Z",
            "2026-12-05T10:00:00Z", "UTC", "00:00",
            LimitKind.AMOUNT, 200, MeasurementBasis.EQUITY,
            LimitKind.AMOUNT, 500, MeasurementBasis.EQUITY,
            DrawdownMode.STATIC, "reviewer-record-1",
        )
        account_snapshot = AccountSnapshot(
            "real-account-1", "2026-12-05T10:39:00Z", 10000, 10000,
            10000, 10000, "2026-12-05T00:00:00Z", 10000, 10000,
            1000, 0, 0, 0,
        )
        proposal = AccountTradeProposal(
            opportunity.opportunity_id, "real-account-1", opportunity.instrument_id,
            opportunity.direction, 0.1, 0.001, 1000, 0, 1000, "FX_MAJOR",
            True, True,
        )
        sizing = PositionSizeRequest(
            500, 0.001, 1000, 0, 1000,
            volume_step=0.01, minimum_volume=0.01, maximum_volume=10,
        )
        account_context = AccountRiskContext(
            profile, account_snapshot, rules, (), AS_OF,
            ("account-feed",), ("account-record-1",), "b" * 64,
            trade_request=AccountTradeRequest(proposal, sizing, 2, 500),
        )
        packet = ResearchPacket(
            "bridge-packet", opportunity.instrument_id, opportunity.entry_timeframe,
            opportunity.as_of_utc, source_ids, evidence_ids, result.evidence_hash,
            "PASS", True, "PASS", "PASS", "risk-reviewer", "analyst",
            adversarial_review_complete=True,
            strategy_validation_hash="d" * 64,
            pre_trade_council_hash="c" * 64,
        )
        strategy = StrategyValidationReport(
            opportunity.strategy_id, "d" * 64, opportunity.instrument_id,
            opportunity.as_of_utc, ValidationDisposition.PASS_FOR_HUMAN_REVIEW,
            (), 1, (), None, ("strategy-dataset",), source_ids, evidence_ids,
            "d" * 64, "e" * 64,
        )
        council_proposal = CouncilTradeProposal(
            opportunity.opportunity_id, opportunity.instrument_id, "H01",
            TradeSide.BUY if opportunity.direction == "BUY" else TradeSide.SELL,
            opportunity.entry_timeframe, opportunity.as_of_utc,
            "2026-12-05T10:50:00Z", "market-dataset", source_ids, evidence_ids,
            "PASS", "analyst", 0.1, 0.2, result.evidence_hash,
        )
        council_result = CouncilResult(
            opportunity.opportunity_id, CouncilStatus.READY_FOR_HUMAN_REVIEW,
            "READY_FOR_HUMAN_REVIEW", 1, 1, 0, 0, 1.0, 0.9, (), evidence_ids,
        )
        council = PreTradeCouncilEnvelope(
            council_proposal, (), None, AS_OF, council_result, "c" * 64,
        )

        class JournalEvent(dict):
            @property
            def event_id(self):
                return self["event_id"]

        self.store.phase3.append = lambda **kwargs: JournalEvent(kwargs)
        risk_evaluation = AccountRiskEvaluation(
            opportunity.opportunity_id, profile.account_id, None, None,
            account_context.source_ids, account_context.evidence_ids,
            account_context.dataset_hash,
        )
        report = ResearchPipelineReport(
            None,
            (ResearchPipelineItem(
                opportunity.opportunity_id, "CANDIDATE_FOR_HUMAN_REVIEW",
                ResearchGateResult(ResearchDisposition.INSUFFICIENT_DATA, ("bridge_test_block",)),
                risk_evaluation, strategy, council,
            ),),
        )
        captured = {}
        def fake_evaluate(opportunities, **kwargs):
            captured["opportunities"] = opportunities
            captured["evaluate_kwargs"] = kwargs
            return report
        def fake_persist(report_arg, **kwargs):
            captured["persist_kwargs"] = kwargs
            return SimpleNamespace(event_id=kwargs["event_id"])
        self.store.evaluate_account_research_pipeline = fake_evaluate
        self.store.persist_research_pipeline_report = fake_persist
        self.store.persist_account_research_report = lambda *args, **kwargs: SimpleNamespace(
            event_id=kwargs["event_id"]
        )
        self.store.rank_and_persist_research_opportunities = lambda *args, **kwargs: self.fail(
            "ranking must not run when Account Survival does not pass"
        )

        linked = evaluate_and_persist_technical_account_research(
            self.store, result, account_context, packet, strategy, council,
            now_utc=AS_OF, research_gate_event_id="bridge-gate-event",
            idempotency_key="bridge-gate-idempotency",
            ranking_context=ResearchRankingContext(
                mtf_status="VALIDATED", news_status="ASSESSED",
                costs={name: 0.1 for name in REQUIRED_COST_COMPONENTS},
                cost_currency="USD", cost_basis="per_standard_lot",
                evidence_observed_at_utc={row.evidence_id: row.observed_at_utc
                    for row in opportunity.supporting_evidence + opportunity.contradictory_evidence},
            ),
            account_guard_event_id="bridge-account-guard-event",
            account_guard_idempotency_key="bridge-account-guard-idempotency",
            ranking_event_id="bridge-ranking-event",
            ranking_idempotency_key="bridge-ranking-idempotency",
            ranking_max_age_seconds=3600,
            dq_evidence_by_opportunity={opportunity.opportunity_id: dq_context()},
        )
        self.assertEqual(len(captured["opportunities"]), 1)
        self.assertIs(captured["evaluate_kwargs"]["fusion_by_opportunity_id"][opportunity.opportunity_id],
                      result.snapshot.fusion)
        self.assertIs(captured["evaluate_kwargs"]["account_risk_contexts"][opportunity.opportunity_id],
                      account_context)
        self.assertEqual(
            captured["persist_kwargs"]["technical_research_event_id"],
            linked.technical_event.event_id,
        )
        self.assertFalse(linked.execution_allowed)
        self.assertTrue(linked.human_review_required)
        self.assertEqual(linked.account_guard_event.event_id, "bridge-account-guard-event")
        self.assertIsNone(linked.ranking_event)
        self.assertEqual(
            linked.research_report.evaluations[0].gate_result.disposition,
            ResearchDisposition.INSUFFICIENT_DATA,
        )


    def test_real_sqlite_end_to_end_ranking_technical_account_gate_and_replay(self):
        import tempfile
        from pathlib import Path
        from dataclasses import replace

        from mgx.account_survival import (
            AccountProfile, AccountSnapshot, AccountType, AccountLimitPolicy,
            DrawdownMode, LimitKind, MeasurementBasis, PositionSizeRequest,
            TradeProposal as AccountTradeProposal,
        )
        from mgx.financial_intelligence_architecture import ResearchDisposition, ResearchPacket
        from mgx.gfimac import CostClass, SourceContract
        from mgx.integrated_store import MGXIntegratedStore
        from mgx.phase3_runtime import IdempotencyConflict
        from mgx.pre_trade_council import (
            COUNCIL_ROLES, IndependentRiskReview, MemberOpinion, RiskDecision,
            Stance, TradeProposal as CouncilTradeProposal, TradeSide,
            evaluate_pre_trade_council_envelope,
        )
        from mgx.provider_adapter import ProviderBatch, ProviderRequest
        from mgx.research_opportunity_ranker import (
            REQUIRED_COST_COMPONENTS, ResearchRankingContext,
        )
        from mgx.research_pipeline import AccountRiskContext, AccountTradeRequest
        from mgx.source_health import ObservationOutcome
        from mgx.strategy_validation import (
            StrategyTradeResult, ValidationPolicy, WalkForwardFold, validate_strategy,
        )
        from mgx.technical_research_pipeline import evaluate_and_persist_technical_account_research

        with tempfile.TemporaryDirectory() as tmp:
            store = MGXIntegratedStore.create_new(Path(tmp) / "mgx-e2e.sqlite3")

            market_source = SourceContract(
                "src-ohlc", "Reviewed local OHLC fixture", "LOCAL_TEST_FEED",
                "https://example.invalid/ohlc", ("ohlc_candles",),
                "test fixture terms", CostClass.FREE, "fixture only",
                ("EURUSD",), "none", 60, SourceStatus.REVIEWED,
                "2026-12-05T09:50:00Z",
            )
            account_source = SourceContract(
                "account-feed", "Read-only account fixture", "LOCAL_ACCOUNT_FIXTURE",
                "https://example.invalid/account", ("account_snapshot",),
                "test fixture terms", CostClass.FREE, "fixture only",
                ("real-account-1",), "none", 60, SourceStatus.REVIEWED,
                "2026-12-05T09:50:00Z",
            )
            for source, event_id in (
                (market_source, "e2e-market-source-register"),
                (account_source, "e2e-account-source-register"),
            ):
                store.sources.register(
                    source, event_id=event_id, actor_ref="test-fixture",
                    recorded_at_utc="2026-12-05T09:51:00Z",
                    idempotency_key=event_id,
                )

            request = ProviderRequest(
                "e2e-ohlc-request", "EURUSD", "FX", "ohlc_candles",
                "SPOT", AS_OF, 3600,
            )
            received_at = "2026-12-05T10:36:00Z"
            records = tuple(
                DataRecord(
                    record_id=f"ohlc-{i}", source_id="src-ohlc",
                    source_version="1", symbol="EURUSD", asset_class="FX",
                    category="ohlc_candles", event_time_utc=TIMES[i],
                    receive_time_utc=received_at,
                    processing_time_utc="2026-12-05T10:37:00Z",
                    timezone_name="UTC",
                    value={"open": row[0], "high": row[1], "low": row[2], "close": row[3]},
                    unit="OHLC", quality_status=DataStatus.VALID,
                    confidence_metadata={"timeframe": "M5"}, version="1",
                    market_scope="SPOT", rights_basis="LICENSED",
                )
                for i, row in enumerate(OHLC)
            )
            batch = ProviderBatch(
                request.request_id, "src-ohlc", 1, "fixture-adapter", "1",
                "1", "LICENSED", received_at, True, records,
            )
            ingested = store.ingest_provider_batch(
                batch, request=request, actor_ref="test-fixture",
                recorded_at_utc="2026-12-05T10:38:00Z",
            )
            self.assertTrue(ingested.persisted)
            self.assertEqual(ingested.validation.accepted_record_ids, tuple(
                f"ohlc-{i}" for i in range(len(OHLC))
            ))

            for source_id, event_id in (
                ("src-ohlc", "e2e-market-health"),
                ("account-feed", "e2e-account-health"),
            ):
                store.sources.observe(
                    source_id=source_id, outcome=ObservationOutcome.SUCCESS,
                    observed_at_utc="2026-12-05T10:39:30Z", latency_ms=20,
                    event_id=event_id, actor_ref="test-fixture",
                    recorded_at_utc="2026-12-05T10:39:30Z",
                    idempotency_key=event_id,
                )

            policies = {"ohlc_candles": FreshnessPolicy("ohlc_candles", 3600)}
            intake = discover_persisted_structure_hypotheses(
                store, symbol="EURUSD", asset_class="FX", market_scope="SPOT",
                policies=policies, as_of_utc=AS_OF,
            )
            self.assertEqual(intake.generation.status, "HYPOTHESES_FOR_HUMAN_REVIEW")
            hypothesis = intake.generation.hypotheses[0]
            draft = dataclasses.replace(
                analyst_draft(hypothesis),
                score=OpportunityScore(90.0, "UNVALIDATED_BASELINE", ()),
                risk_gate="WAIT",
                prop_gate="RULE_UNVERIFIED",
            )
            assembly = assemble_structure_hypothesis_for_mieds(
                store, intake, hypothesis, draft,
                supporting_record_ids=hypothesis.supporting_record_ids,
                counter_record_ids=("ohlc-3",),
                counter_evidence_reviewed=True,
                reviewer_ref="analyst:e2e-fixture",
                session_definitions=session_defs(), now_utc=AS_OF,
                trigger_confirmed=True,
            )
            opportunity = assembly.assembly.opportunity
            evidence_rows = opportunity.supporting_evidence + opportunity.contradictory_evidence
            evidence_ids = tuple(sorted(row.evidence_id for row in evidence_rows))
            source_ids = tuple(sorted({
                source_id for row in evidence_rows for source_id in row.source_ids
            }))
            observed_at = {
                row.evidence_id: row.observed_at_utc for row in evidence_rows
            }

            ranking_context = ResearchRankingContext(
                mtf_status="VALIDATED", news_status="ASSESSED",
                costs={name: 0.1 for name in REQUIRED_COST_COMPONENTS},
                cost_currency="USD", cost_basis="per_standard_lot",
                evidence_observed_at_utc=observed_at,
            )

            profile = AccountProfile(
                "real-account-1", AccountType.REAL, "Example Broker", "USD",
                "UTC", "00:00", 10000, 100, 50, "real-rules-v1",
            )
            rules = AccountLimitPolicy(
                "real-rules-v1", "Example Broker", "v1",
                "https://broker.example/rules", "2026-12-05T10:30:00Z",
                "2026-12-05T10:00:00Z", "UTC", "00:00",
                LimitKind.AMOUNT, 200, MeasurementBasis.EQUITY,
                LimitKind.AMOUNT, 500, MeasurementBasis.EQUITY,
                DrawdownMode.STATIC, "reviewer-record-1",
            )
            account_snapshot = AccountSnapshot(
                "real-account-1", "2026-12-05T10:39:00Z", 10000, 10000,
                10000, 10000, "2026-12-05T00:00:00Z", 10000, 10000,
                1000, 0, 0, 0,
            )
            account_proposal = AccountTradeProposal(
                opportunity.opportunity_id, profile.account_id,
                opportunity.instrument_id, opportunity.direction,
                0.1, 0.001, 1000, 0, 1000, "FX_MAJOR", True, True,
            )
            sizing = PositionSizeRequest(
                500, 0.001, 1000, 0, 1000,
                volume_step=0.01, minimum_volume=0.01, maximum_volume=10,
            )
            account_context = AccountRiskContext(
                profile, account_snapshot, rules, (), AS_OF,
                ("account-feed",), ("account-record-1",), "b" * 64,
                max_snapshot_age_seconds=90,
                trade_request=AccountTradeRequest(account_proposal, sizing, 2, 500),
            )

            def historical_trade(trade_id, day):
                return StrategyTradeResult(
                    trade_id, opportunity.strategy_id, opportunity.instrument_id,
                    opportunity.direction,
                    f"2026-01-{day:02d}T10:00:00Z",
                    f"2026-01-{day:02d}T11:00:00Z",
                    f"2026-01-{day:02d}T09:59:00Z", "USD",
                    20.0, 0.5, 0.5, 0.2, 0.2, 0.4, 0.2,
                    "strategy-history-v1", "e" * 64,
                    ("history-feed",), (f"history-{trade_id}",),
                )

            strategy = validate_strategy(
                strategy_id=opportunity.strategy_id,
                strategy_version_hash="d" * 64,
                instrument_id=opportunity.instrument_id, as_of_utc=AS_OF,
                folds=(WalkForwardFold(
                    "e2e-fold",
                    (historical_trade("train-1", 1), historical_trade("train-2", 2)),
                    (historical_trade("validation-1", 3),),
                    (historical_trade("oos-1", 4), historical_trade("oos-2", 5)),
                ),),
                frozen_holdout=(
                    historical_trade("holdout-1", 6),
                    historical_trade("holdout-2", 7),
                ),
                holdout_frozen=True,
                policy=ValidationPolicy(1, 2, 1, 2, 2, "USD", 10000, 10, 1, 0),
            )

            council_proposal = CouncilTradeProposal(
                opportunity.opportunity_id, opportunity.instrument_id, "H01",
                TradeSide.BUY if opportunity.direction == "BUY" else TradeSide.SELL,
                opportunity.entry_timeframe, opportunity.as_of_utc,
                "2026-12-05T10:50:00Z", "e2e-market-dataset",
                source_ids, evidence_ids, "PASS", "analyst:e2e",
                0.1, 0.2, assembly.evidence_hash,
            )
            opinions = tuple(
                MemberOpinion(
                    f"e2e-member-{index:02d}", role,
                    f"e2e-identity-{index:02d}",
                    Stance.BULLISH if index < 12 else Stance.BEARISH,
                    0.8, f"Independent evidence review for {role}",
                    (evidence_ids[0],), (), "2026-12-05T10:39:00Z",
                    True, 0.8,
                )
                for index, role in enumerate(COUNCIL_ROLES)
            )
            risk_review = IndependentRiskReview(
                "e2e-independent-risk", RiskDecision.PASS, AS_OF,
                0.1, 0.2, (), (evidence_ids[0],),
            )
            council = evaluate_pre_trade_council_envelope(
                council_proposal, opinions, risk_review, now_utc=AS_OF,
            )
            packet = ResearchPacket(
                "e2e-research-packet", opportunity.instrument_id,
                opportunity.entry_timeframe, opportunity.as_of_utc,
                source_ids, evidence_ids, assembly.evidence_hash,
                "PASS", True, "PASS", "PASS", "e2e-risk-reviewer",
                "e2e-analyst", adversarial_review_complete=True,
                strategy_validation_hash=strategy.report_hash,
                pre_trade_council_hash=council.report_hash,
            )

            def evaluate_and_persist():
                with (
                    patch.object(store, "_scan_account_gate_opportunities", return_value=fixture_scan),
                    patch("mgx.research_opportunity_ranker.rank_research_opportunities",
                          side_effect=rank_with_prevalidated_test_surveillance),
                ):
                    return evaluate_and_persist_technical_account_research(
                        store, assembly, account_context, packet, strategy, council,
                        now_utc=AS_OF, research_gate_event_id="e2e-final-gate",
                        idempotency_key="e2e-final-gate-idempotency",
                        ranking_context=ranking_context,
                        account_guard_event_id="e2e-account-guard",
                        account_guard_idempotency_key="e2e-account-guard-idempotency",
                        ranking_event_id="e2e-ranking-run",
                        ranking_idempotency_key="e2e-ranking-idempotency",
                        ranking_max_age_seconds=3600,
            dq_evidence_by_opportunity={opportunity.opportunity_id: dq_context()},
                    )

            # This end-to-end account/ranking test injects an explicit, deterministic
            # prevalidated surveillance result. The ordinary store path is tested
            # separately to remain WAIT when no trusted surveillance evidence exists.
            fixture_scan = OpportunityScanReport(
                best_opportunities=(OpportunityScanItem(
                    opportunity.opportunity_id, "CANDIDATE_FOR_HUMAN_REVIEW",
                    "test_prevalidated_surveillance", 90.0,
                ),),
                high_quality_setups=(), developing_setups=(),
                waiting_for_confirmation=(), rejected_opportunities=(),
                no_trade_candidates=(),
            )
            from mgx.research_opportunity_ranker import rank_research_opportunities as real_rank

            def rank_with_prevalidated_test_surveillance(*args, **kwargs):
                rows = tuple(args[0])
                kwargs["surveillance_state_by_opportunity"] = {
                    row.opportunity_id: "RESEARCH_CONTINUE_NO_PATTERN_FLAGGED" for row in rows
                }
                return real_rank(rows, *args[1:], **kwargs)

            linked = evaluate_and_persist()
            self.assertEqual(
                linked.research_report.evaluations[0].gate_result.disposition,
                ResearchDisposition.READY_FOR_HUMAN_REVIEW,
            )
            self.assertTrue(linked.human_review_required)
            self.assertFalse(linked.execution_allowed)
            self.assertFalse(linked.research_gate_event.payload["execution_allowed"])
            self.assertIsNotNone(linked.ranking_event)
            self.assertEqual(linked.ranking_event.event_type, "analysis_run")
            self.assertEqual(
                store.phase3.get_event(linked.ranking_event.event_id).payload["report"]["scan"]["best_opportunities"][0]["disposition"],
                "CANDIDATE_FOR_HUMAN_REVIEW",
            )

            ranking_event = store.phase3.get_event(linked.ranking_event.event_id)
            account_guard_event = store.phase3.get_event(linked.account_guard_event.event_id)
            technical_event = store.phase3.get_event(linked.technical_event.event_id)
            final_event = store.phase3.get_event(linked.research_gate_event.event_id)
            self.assertLess(technical_event.sequence, account_guard_event.sequence)
            self.assertLess(account_guard_event.sequence, ranking_event.sequence)
            self.assertLess(ranking_event.sequence, final_event.sequence)
            self.assertEqual(
                ranking_event.payload["account_guard_references"][opportunity.opportunity_id]["event_hash"],
                account_guard_event.event_hash,
            )
            original_item = linked.research_report.evaluations[0]
            cross_account_risk = dataclasses.replace(
                original_item.account_risk, account_id="different-account",
            )
            cross_account_item = dataclasses.replace(
                original_item, account_risk=cross_account_risk,
            )
            cross_account_report = dataclasses.replace(
                linked.research_report, evaluations=(cross_account_item,),
            )
            with self.assertRaisesRegex(
                ValueError, "research_account_guard_identity_mismatch",
            ):
                store.persist_research_pipeline_report(
                    cross_account_report, actor_ref="reviewer:e2e",
                    recorded_at_utc=AS_OF, event_id="cross-account-final-gate",
                    idempotency_key="cross-account-final-gate-idempotency",
                    ranking_event_id=ranking_event.event_id,
                    technical_research_event_id=technical_event.event_id,
                )
            with self.assertRaisesRegex(
                ValueError, "account_guard_proof_not_fresh_for_ranking_cutoff",
            ):
                store._resolve_account_guard_reference(
                    account_guard_event.event_id, opportunity.opportunity_id,
                    expected_recorded_at_utc="2026-12-05T10:41:00Z",
                )
            with self.assertRaisesRegex(
                ValueError, "account_guard_proof_expired_before_finalization",
            ):
                store._resolve_account_guard_reference(
                    account_guard_event.event_id, opportunity.opportunity_id,
                    expected_recorded_at_utc=AS_OF,
                    valid_at_utc="2026-12-05T10:41:00Z",
                )
            with self.assertRaisesRegex(
                ValueError, "account_guard_finalization_precedes_decision",
            ):
                store._resolve_account_guard_reference(
                    account_guard_event.event_id, opportunity.opportunity_id,
                    expected_recorded_at_utc=AS_OF,
                    valid_at_utc="2026-12-05T10:39:30Z",
                )
            self.assertEqual(
                final_event.payload["ranking_reference"]["event_hash"],
                ranking_event.event_hash,
            )
            self.assertEqual(
                final_event.payload["technical_research_reference"]["event_hash"],
                technical_event.event_hash,
            )
            self.assertEqual(
                store._resolve_research_ranking_reference(
                    ranking_event.event_id, final_event.payload["evaluations"],
                ),
                final_event.payload["ranking_reference"],
            )
            self.assertEqual(
                store._resolve_technical_research_reference(
                    technical_event.event_id, final_event.payload["evaluations"],
                ),
                final_event.payload["technical_research_reference"],
            )
            page, cursor, has_more = store.list_research_gate_decisions_page(
                after_sequence=0, limit=100,
            )
            self.assertEqual([row.event_id for row in page], [final_event.event_id])
            self.assertEqual(cursor, final_event.sequence)
            self.assertFalse(has_more)
            self.assertTrue(store.verify())

            count_before_retry = store.phase3.count
            linked_retry = evaluate_and_persist()
            self.assertEqual(linked_retry.ranking_event.event_id, ranking_event.event_id)
            self.assertEqual(linked_retry.account_guard_event.event_id, account_guard_event.event_id)
            self.assertEqual(linked_retry.technical_event.event_id, technical_event.event_id)
            self.assertEqual(linked_retry.research_gate_event.event_id, final_event.event_id)
            self.assertEqual(store.phase3.count, count_before_retry)
            self.assertTrue(store.verify())

            changed_item = replace(
                linked.research_report.evaluations[0],
                scan_disposition="ALTERED_FOR_IDEMPOTENCY_TEST",
            )
            changed_report = replace(
                linked.research_report, evaluations=(changed_item,),
            )
            with self.assertRaises(IdempotencyConflict):
                store.persist_research_pipeline_report(
                    changed_report, actor_ref="analyst:e2e-fixture",
                    recorded_at_utc=AS_OF, event_id="e2e-final-gate",
                    idempotency_key="e2e-final-gate-idempotency",
                    ranking_event_id=ranking_event.event_id,
                    technical_research_event_id=technical_event.event_id,
                )
            self.assertTrue(store.verify())


if __name__ == "__main__":
    unittest.main()
