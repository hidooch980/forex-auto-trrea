import unittest
import dataclasses
from types import SimpleNamespace

from mgx.gfimac import DataRecord, DataStatus, FreshnessPolicy, FusionResult, SourceStatus
from mgx.mieds import (
    DataVerdict, EntryMap, MarketKind, Opportunity, OpportunityScore,
    build_entry_map,
)
from mgx.session_calendar import SessionDefinition
from mgx.technical_hypothesis_generator import StructureHypothesis
from mgx.technical_research_pipeline import (
    TechnicalResearchPipelineError,
    assemble_structure_hypothesis_for_mieds,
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


if __name__ == "__main__":
    unittest.main()
