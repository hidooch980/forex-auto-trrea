import unittest
from dataclasses import replace

from mgx.gfimac import DataStatus, FusionResult
from mgx.mieds import (
    DataVerdict, EntryMap, MarketKind, Opportunity, OpportunityScore,
    OpportunityScanReport, build_entry_map, scan_opportunities,
)
from mgx.persisted_evidence_intake import PersistedEvidenceSnapshot
from mgx.mieds_opportunity_builder import (
    OpportunityAssemblyError,
    assemble_persisted_opportunity,
    persist_opportunity_assembly,
)
from mgx.session_calendar import SessionDefinition


AS_OF = "2026-12-05T10:00:00Z"


def record(record_id="r1", category="price"):
    from mgx.gfimac import DataRecord
    return DataRecord(
        record_id=record_id, source_id="src1", source_version="rev1",
        symbol="EURUSD", asset_class="FX", category=category,
        event_time_utc="2026-12-05T09:59:00Z",
        receive_time_utc="2026-12-05T09:59:01Z",
        processing_time_utc="2026-12-05T09:59:02Z",
        timezone_name="UTC", value=1.08, unit="quote",
        quality_status=DataStatus.VALID, confidence_metadata={"timeframe": "M5"},
        version="1", market_scope="SPOT", rights_basis="LICENSED",
    )


def snapshot(rows):
    ids = tuple(sorted(row.record_id for row in rows))
    return PersistedEvidenceSnapshot(
        symbol="EURUSD", asset_class="FX", market_scope="SPOT",
        as_of_utc=AS_OF, requested_categories=("price",),
        record_ids=ids, records=tuple(rows), source_ids=("src1",),
        source_revisions=(("src1", 1),),
        source_health_states=(("src1", "RECENT_SUCCESS_REPORTED"),),
        fusion=FusionResult(ids, (), (), (), "VALID", "a" * 64),
        disposition="READY_FOR_ANALYST_ASSEMBLY", reasons=(),
    )


def draft(*, risk_gate="APPROVED", evidence=()):
    entry = build_entry_map(
        side="BUY", entry_low=1.079, entry_high=1.081, ideal_entry=1.08,
        trigger_price=1.081, stop_loss=1.075, take_profits=(1.09,),
        transaction_cost_price=0.0001,
        setup_expires_at_utc="2026-12-05T11:00:00Z",
    )
    return Opportunity(
        opportunity_id="opp-1", instrument_id="EURUSD",
        market_kind=MarketKind.SPOT_FX, direction="BUY",
        strategy_id="manual-hypothesis-v1", setup_type="BREAKOUT_RETEST",
        as_of_utc=AS_OF, data_verdict=DataVerdict.PASS, entry_map=entry,
        score=OpportunityScore(90.0, "UNVALIDATED_BASELINE", ()),
        supporting_evidence=tuple(evidence), contradictory_evidence=(),
        invalidation_conditions=("close_below_structure",),
        higher_timeframe_bias="BULLISH", entry_timeframe="M5",
        news_risk="UNVERIFIED", execution_quality="UNVERIFIED",
        risk_gate=risk_gate, prop_gate="NOT_APPLICABLE",
    )


class Store:
    def __init__(self):
        self.phase3 = RecordingJournal()

    def scan_opportunities(self, opportunities, **kwargs):
        rows = tuple(opportunities)
        kwargs.setdefault("surveillance_state_by_opportunity", {
            row.opportunity_id: "RESEARCH_CONTINUE_NO_PATTERN_FLAGGED" for row in rows
        })
        return scan_opportunities(
            rows,
            source_health_state_by_id={"src1": "RECENT_SUCCESS_REPORTED"},
            require_source_health=True,
            **kwargs,
        )


def open_sessions():
    return (SessionDefinition(
        session_id="test-session", timezone_name="UTC",
        weekdays=(0, 1, 2, 3, 4, 5, 6),
        open_local="00:00", close_local="23:59", version="test-v1",
    ),)


class RecordingJournal:
    def __init__(self):
        self.calls = []

    def append(self, **kwargs):
        self.calls.append(kwargs)
        return kwargs


class MIEDSOpportunityBuilderTests(unittest.TestCase):
    def build(self, *, session_defs=None, trigger=True, risk_gate="APPROVED", counter=()):
        rows = (record(), record("r2"))
        return assemble_persisted_opportunity(
            Store(), snapshot(rows), draft(risk_gate=risk_gate),
            supporting_record_ids=("r1",), counter_record_ids=counter,
            session_definitions=open_sessions() if session_defs is None else session_defs,
            now_utc=AS_OF, trigger_confirmed=trigger,
        )

    def test_binds_only_snapshot_records_and_preserves_counter_case(self):
        result = self.build(counter=("r2",))
        self.assertEqual(result.opportunity.supporting_evidence[0].evidence_id, "r1")
        self.assertEqual(result.opportunity.contradictory_evidence[0].evidence_id, "r2")
        self.assertTrue(result.opportunity.contradictory_evidence[0].is_counter_evidence)
        self.assertEqual(result.scan_report.best_opportunities[0].disposition, "CANDIDATE_FOR_HUMAN_REVIEW")
        self.assertFalse(result.execution_allowed)
        self.assertTrue(result.human_review_required)

    def test_record_not_in_snapshot_is_rejected(self):
        with self.assertRaises(OpportunityAssemblyError):
            assemble_persisted_opportunity(
                Store(), snapshot((record(),)), draft(),
                supporting_record_ids=("not-persisted",), session_definitions=open_sessions(),
                now_utc=AS_OF, trigger_confirmed=True,
            )

    def test_caller_authored_evidence_is_rejected(self):
        from mgx.mieds import Evidence
        forged = Evidence("fake", "price", "caller claim", ("src1",), AS_OF, "M5", DataVerdict.PASS)
        with self.assertRaises(OpportunityAssemblyError):
            assemble_persisted_opportunity(
                Store(), snapshot((record(),)), draft(evidence=(forged,)),
                supporting_record_ids=("r1",), session_definitions=open_sessions(),
                now_utc=AS_OF, trigger_confirmed=True,
            )

    def test_closed_session_waits(self):
        closed = (SessionDefinition(
            session_id="weekday-only", timezone_name="UTC", weekdays=(0,),
            open_local="00:00", close_local="23:59", version="test-v1",
        ),)
        result = self.build(session_defs=closed)
        self.assertEqual(result.scan_report.waiting_for_confirmation[0].reason,
                         "outside_configured_trading_session")

    def test_unconfirmed_trigger_waits(self):
        result = self.build(trigger=False)
        self.assertEqual(result.scan_report.waiting_for_confirmation[0].reason,
                         "entry_trigger_not_confirmed")

    def test_risk_veto_rejects(self):
        result = self.build(risk_gate="BLOCKED")
        self.assertEqual(result.scan_report.rejected_opportunities[0].reason,
                         "risk_or_prop_veto")

    def test_empty_session_calendar_rejected(self):
        with self.assertRaises(OpportunityAssemblyError):
            self.build(session_defs=())

    def test_snapshot_must_be_ready(self):
        not_ready = replace(snapshot((record(),)), disposition="WAIT_REVIEW_REQUIRED")
        with self.assertRaises(OpportunityAssemblyError):
            assemble_persisted_opportunity(
                Store(), not_ready, draft(), supporting_record_ids=("r1",),
                session_definitions=open_sessions(), now_utc=AS_OF, trigger_confirmed=True,
            )


    def test_assembly_lifecycle_is_append_only_and_idempotent(self):
        store = Store()
        result = assemble_persisted_opportunity(
            store, snapshot((record(),)), draft(),
            supporting_record_ids=("r1",), session_definitions=open_sessions(),
            now_utc=AS_OF, trigger_confirmed=True,
        )
        first = persist_opportunity_assembly(store, result, actor_ref="operator:review")
        second = persist_opportunity_assembly(store, result, actor_ref="operator:review")
        self.assertEqual(len(store.phase3.calls), 2)
        self.assertEqual(first["event_id"], second["event_id"])
        self.assertEqual(first["idempotency_key"], second["idempotency_key"])
        self.assertEqual(first["event_type"], "analysis_run")
        self.assertFalse(first["payload"]["execution_allowed"])


if __name__ == "__main__":
    unittest.main()
