import csv
from dataclasses import replace
import tempfile
import unittest
from pathlib import Path

from mgx.mieds import (
    DataVerdict, FinalDecision, MarketKind, MarketFeedContract, Opportunity, OpportunityScore, PairReturn, TimeframeObservation, Evidence,
    QuoteObservation, SourceStamp, SetupState, MIEDSError, build_entry_map,
    assess_multi_timeframe, calculate_currency_strength, compare_quotes, final_decision, load_quotes_from_phase3_journal, scan_opportunities, score_opportunity,
    transition_setup, validate_quote, persist_lifecycle_event,
)
from mgx.phase3_runtime import Phase3Journal
from mgx.market_data_ingest import ingest_mt5_csv
from mgx.gfimac import CostClass, SourceContract, SourceStatus
from mgx.source_health import ObservationOutcome, PersistentSourceRegistry


def quote(source, bid, ask, *, market=MarketKind.SPOT_FX, contract="EURUSD.SPOT"):
    stamp=SourceStamp(source, "v1", "2026-12-04T10:00:00Z",
                      "2026-12-04T10:00:01Z", "licensed_or_user_supplied",
                      market)
    return QuoteObservation("EURUSD", market, contract, stamp, bid, ask,
                            DataVerdict.PASS, True)




def scan_with_healthy_fixture_sources(*args, **kwargs):
    kwargs.setdefault("source_health_state_by_id", {"feed-a": "RECENT_SUCCESS_REPORTED"})
    if args and "surveillance_state_by_opportunity" not in kwargs:
        rows = tuple(args[0])
        args = (rows, *args[1:])
        kwargs["surveillance_state_by_opportunity"] = {
            row.opportunity_id: "RESEARCH_CONTINUE_NO_PATTERN_FLAGGED" for row in rows
        }
    return scan_opportunities(*args, **kwargs)


class MIEDSDataTests(unittest.TestCase):
    def test_end_to_end_local_mt5_csv_to_mieds_journal_bridge(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            csv_path=root/"quotes.csv"
            fields=["schema_version","source","broker_server","symbol","calc_mode",
                "source_time_msc","server_utc_offset_seconds","received_utc","bid","ask","last","volume",
                "volume_real","flags","digits","point","tick_size","quality","capture_mode"]
            row={"schema_version":"2","source":"MT5_TERMINAL","broker_server":"Demo-Server",
                "symbol":"EURUSD","calc_mode":"0","source_time_msc":"1796385600000",
                "server_utc_offset_seconds":"0","received_utc":"2026-12-04T12:00:01Z","bid":"1.10000","ask":"1.10010",
                "last":"0","volume":"0","volume_real":"0","flags":"6","digits":"5",
                "point":"0.00001","tick_size":"0.00001","quality":"VALID","capture_mode":"ON_TICK"}
            with csv_path.open("w",newline="",encoding="utf-8") as stream:
                writer=csv.DictWriter(stream,fieldnames=fields)
                writer.writeheader()
                writer.writerow(row)
            journal=Phase3Journal.create_new(root/"mieds.sqlite")
            ingest=ingest_mt5_csv(csv_path,journal)
            self.assertEqual(ingest.quotes_accepted,1)
            mapped=load_quotes_from_phase3_journal(journal,now_utc="2026-12-04T12:00:02Z",max_age_seconds=5,feed_contracts={
                "Demo-Server:EURUSD":MarketFeedContract("FX:EURUSD",MarketKind.SPOT_FX,
                    "DEMO-EURUSD-SPOT","mt5-csv-v1","owner-approved-local-terminal")})
            self.assertEqual(len(mapped.quotes),1)
            verdict,reasons=validate_quote(mapped.quotes[0],
                now_utc="2026-12-04T12:00:02Z",max_age_seconds=5)
            self.assertEqual(verdict,DataVerdict.PASS)
            self.assertEqual(reasons,())

    def test_phase3_mt5_quote_adapter_requires_explicit_contract_mapping(self):
        with tempfile.TemporaryDirectory() as tmp:
            journal=Phase3Journal.create_new(Path(tmp)/"mieds.sqlite")
            journal.append(event_id="q1",event_type="market_data_quote",
                subject_id="Demo-Server:EURUSD",actor_ref="test",
                recorded_at_utc="2026-12-04T10:00:01Z",idempotency_key="q1",
                payload={"quality":"VALID","broker_server":"Demo-Server","symbol":"EURUSD",
                    "source":"MT5_TERMINAL","source_time_utc":"2026-12-04T10:00:00Z",
                    "received_utc":"2026-12-04T10:00:01Z","bid":1.1,"ask":1.1002})
            result=load_quotes_from_phase3_journal(journal,now_utc="2026-12-04T10:00:02Z",max_age_seconds=5,feed_contracts={
                "Demo-Server:EURUSD":MarketFeedContract("FX:EURUSD",MarketKind.SPOT_FX,
                    "DEMO-EURUSD-SPOT","mt5-csv-v1","owner-approved-local-terminal")})
            self.assertEqual(len(result.quotes),1)
            verdict,reasons=validate_quote(result.quotes[0],
                now_utc="2026-12-04T10:00:02Z",max_age_seconds=5)
            self.assertEqual(verdict,DataVerdict.PASS)
            self.assertEqual(reasons,())

    def test_phase3_mt5_quote_adapter_rejects_stale_quotes_before_returning_them(self):
        with tempfile.TemporaryDirectory() as tmp:
            journal=Phase3Journal.create_new(Path(tmp)/"mieds.sqlite")
            journal.append(event_id="stale-q",event_type="market_data_quote",
                subject_id="Demo-Server:EURUSD",actor_ref="test",
                recorded_at_utc="2026-12-04T10:00:01Z",idempotency_key="stale-q",
                payload={"quality":"VALID","broker_server":"Demo-Server","symbol":"EURUSD",
                    "source":"MT5_TERMINAL","source_time_utc":"2026-12-04T10:00:00Z",
                    "received_utc":"2026-12-04T10:00:01Z","bid":1.1,"ask":1.1002})
            result=load_quotes_from_phase3_journal(journal,
                now_utc="2026-12-04T10:01:00Z",max_age_seconds=5,
                feed_contracts={"Demo-Server:EURUSD":MarketFeedContract("FX:EURUSD",MarketKind.SPOT_FX,
                    "DEMO-EURUSD-SPOT","mt5-csv-v1","owner-approved-local-terminal")})
            self.assertEqual(result.quotes,())
            self.assertEqual(result.rows_skipped,1)
            self.assertIn("quote_stale",result.skip_reasons[0])

    def test_phase3_adapter_fails_closed_when_journal_integrity_is_unverified(self):
        class CorruptJournal:
            def verify(self):
                return False
        contract=MarketFeedContract("FX:EURUSD",MarketKind.SPOT_FX,
            "EURUSD-SPOT","v1","owner-approved-local-terminal")
        with self.assertRaisesRegex(MIEDSError,"phase3_journal_integrity_check_failed"):
            load_quotes_from_phase3_journal(CorruptJournal(),now_utc="2026-12-04T10:00:02Z",
                max_age_seconds=5,feed_contracts={"Demo-Server:EURUSD":contract})

    def test_phase3_mt5_quote_adapter_skips_unmapped_feed(self):
        with tempfile.TemporaryDirectory() as tmp:
            journal=Phase3Journal.create_new(Path(tmp)/"mieds.sqlite")
            journal.append(event_id="q1",event_type="market_data_quote",
                subject_id="Demo-Server:EURUSD",actor_ref="test",
                recorded_at_utc="2026-12-04T10:00:01Z",idempotency_key="q1",
                payload={"quality":"VALID","broker_server":"Demo-Server","symbol":"EURUSD",
                    "source":"MT5_TERMINAL","source_time_utc":"2026-12-04T10:00:00Z",
                    "received_utc":"2026-12-04T10:00:01Z","bid":1.1,"ask":1.1002})
            result=load_quotes_from_phase3_journal(journal,now_utc="2026-12-04T10:00:02Z",
                max_age_seconds=5,feed_contracts={
                "Demo-Server:GBPUSD":MarketFeedContract("FX:GBPUSD",MarketKind.SPOT_FX,
                    "DEMO-GBPUSD-SPOT","mt5-csv-v1","owner-approved-local-terminal")})
            self.assertEqual(result.quotes,())
            self.assertEqual(result.rows_skipped,1)
            self.assertIn("feed_contract_mapping_missing",result.skip_reasons[0])

    def test_quote_passes_with_provenance_and_freshness(self):
        verdict,reasons=validate_quote(quote("feed-a",1.1,1.1002),
                                       now_utc="2026-12-04T10:00:02Z",
                                       max_age_seconds=5)
        self.assertEqual(verdict,DataVerdict.PASS)
        self.assertEqual(reasons,())

    def test_old_source_generation_is_rejected_even_if_recently_received(self):
        stamp=SourceStamp("feed-old","v1","2026-12-04T10:00:00Z",
            "2026-12-04T10:00:20Z","licensed_or_user_supplied",MarketKind.SPOT_FX)
        q=QuoteObservation("EURUSD",MarketKind.SPOT_FX,"EURUSD.SPOT",stamp,
            1.1,1.1002,DataVerdict.PASS,True)
        verdict,reasons=validate_quote(q,now_utc="2026-12-04T10:00:21Z",max_age_seconds=5)
        self.assertEqual(verdict,DataVerdict.REJECT)
        self.assertIn("quote_stale",reasons)

    def test_quote_with_future_receive_timestamp_is_rejected(self):
        stamp=SourceStamp("feed-future","v1","2026-12-04T10:00:00Z",
            "2026-12-04T10:00:03Z","licensed_or_user_supplied",MarketKind.SPOT_FX)
        q=QuoteObservation("EURUSD",MarketKind.SPOT_FX,"EURUSD.SPOT",stamp,
            1.1,1.1002,DataVerdict.PASS,True)
        verdict,reasons=validate_quote(q,now_utc="2026-12-04T10:00:02Z",max_age_seconds=5)
        self.assertEqual(verdict,DataVerdict.REJECT)
        self.assertIn("receive_timestamp_in_future",reasons)

    def test_quote_generated_after_receive_timestamp_is_rejected(self):
        stamp=SourceStamp("feed-clock-skew","v1","2026-12-04T10:00:03Z",
            "2026-12-04T10:00:02Z","licensed_or_user_supplied",MarketKind.SPOT_FX)
        q=QuoteObservation("EURUSD",MarketKind.SPOT_FX,"EURUSD.SPOT",stamp,
            1.1,1.1002,DataVerdict.PASS,True)
        verdict,reasons=validate_quote(q,now_utc="2026-12-04T10:00:04Z",max_age_seconds=5)
        self.assertEqual(verdict,DataVerdict.REJECT)
        self.assertIn("receive_time_precedes_generation",reasons)

    def test_quote_freshness_limit_rejects_boolean_and_negative_values(self):
        q=quote("feed-a",1.1,1.1002)
        for max_age in (True,-1):
            with self.subTest(max_age=max_age):
                with self.assertRaisesRegex(MIEDSError,"max_age_seconds_must_be_nonnegative_integer"):
                    validate_quote(q,now_utc="2026-12-04T10:00:02Z",max_age_seconds=max_age)

    def test_multi_timeframe_missing_required_coverage_is_insufficient(self):
        result=assess_multi_timeframe((),instrument_id="EURUSD",
            evaluation_time_utc="2026-12-04T10:01:00Z",required_timeframes=("D1","H1"))
        self.assertEqual(result.status,"INSUFFICIENT_DATA")
        self.assertEqual(result.missing_timeframes,("D1","H1"))

    def test_stale_quote_rejected(self):
        verdict,reasons=validate_quote(quote("feed-a",1.1,1.1002),
                                       now_utc="2026-12-04T10:01:00Z",
                                       max_age_seconds=5)
        self.assertEqual(verdict,DataVerdict.REJECT)
        self.assertIn("quote_stale",reasons)

    def test_market_kind_or_contract_mismatch_not_compared(self):
        result=compare_quotes(
            (quote("a",1.1,1.1002),quote("b",1.1,1.1002,market=MarketKind.CFD,contract="EURUSD.CFD")),
            reference_source_id="a",now_utc="2026-12-04T10:00:02Z",
            max_age_seconds=5,max_deviation_bps=2)
        self.assertFalse(result.comparable)
        self.assertEqual(result.verdict,DataVerdict.REJECT)

    def test_divergence_detected(self):
        result=compare_quotes((quote("a",1.1,1.1002),quote("b",1.101,1.1012)),
                              reference_source_id="a",now_utc="2026-12-04T10:00:02Z",
                              max_age_seconds=5,max_deviation_bps=2)
        self.assertEqual(result.verdict,DataVerdict.REJECT)
        self.assertIn("cross_source_price_divergence",result.reasons)

    def test_currency_strength_uses_only_validated_pairs(self):
        rows=(
            PairReturn("EURUSD","EUR","USD",0.01,("a",),"2026-12-04T10:00:00Z",DataVerdict.PASS),
            PairReturn("GBPUSD","GBP","USD",0.02,("b",),"2026-12-04T10:00:00Z",DataVerdict.PASS),
            PairReturn("USDJPY","USD","JPY",0.01,("c",),"2026-12-04T10:00:00Z",DataVerdict.REJECT),
        )
        scores=calculate_currency_strength(rows)
        self.assertAlmostEqual(scores["EUR"],0.01)
        self.assertAlmostEqual(scores["USD"],-0.015)
        self.assertNotIn("JPY",scores)

    def test_multi_timeframe_keeps_conflicts_visible(self):
        rows=(
            TimeframeObservation("EURUSD","D1","BULLISH","2026-12-04T00:00:00Z","D1-E",("D1-S",),True),
            TimeframeObservation("EURUSD","H1","BEARISH","2026-12-04T10:00:00Z","H1-E",("H1-S",),True),
            TimeframeObservation("EURUSD","M15","BULLISH","2026-12-04T10:00:00Z","M15-E",("M15-S",),True),
        )
        result=assess_multi_timeframe(rows,instrument_id="EURUSD",
                    evaluation_time_utc="2026-12-04T10:01:00Z",
                    required_timeframes=("D1","H1","M15"),reference_bias="BULLISH")
        self.assertEqual(result.status,"CONFLICTED")
        self.assertEqual(result.conflicting_timeframes,("H1",))
        self.assertIn("D1",result.aligned_timeframes)

    def test_multi_timeframe_rejects_future_observation(self):
        row=TimeframeObservation("EURUSD","M5","BULLISH","2026-12-04T10:02:00Z","E",("S",),True)
        with self.assertRaises(MIEDSError):
            assess_multi_timeframe((row,),instrument_id="EURUSD",
                    evaluation_time_utc="2026-12-04T10:01:00Z",
                    required_timeframes=("M5",))

    def test_multi_timeframe_rejects_incomplete_candle(self):
        row=TimeframeObservation("EURUSD","M5","BULLISH","2026-12-04T10:00:00Z","E",("S",),False)
        with self.assertRaises(MIEDSError):
            assess_multi_timeframe((row,),instrument_id="EURUSD",
                    evaluation_time_utc="2026-12-04T10:01:00Z",
                    required_timeframes=("M5",))

    def test_invalid_pair_does_not_pollute_valid_currency_horizon(self):
        rows=(
            PairReturn("EURUSD","EUR","USD",0.01,("a",),"2026-12-04T10:00:00Z",DataVerdict.PASS),
            PairReturn("GBPUSD","GBP","USD",0.02,("b",),"2026-12-04T11:00:00Z",DataVerdict.REJECT),
        )
        scores=calculate_currency_strength(rows)
        self.assertEqual(scores,{"EUR":0.01,"USD":-0.01})

    def test_multi_timeframe_rejects_unknown_required_timeframe(self):
        with self.assertRaises(MIEDSError):
            assess_multi_timeframe((),instrument_id="EURUSD",
                evaluation_time_utc="2026-12-04T10:01:00Z",required_timeframes=("H2",))

    def test_multi_timeframe_rejects_duplicate_source_ids(self):
        row=TimeframeObservation("EURUSD","M5","BULLISH","2026-12-04T10:00:00Z","E",("S","S"),True)
        with self.assertRaises(MIEDSError):
            assess_multi_timeframe((row,),instrument_id="EURUSD",
                evaluation_time_utc="2026-12-04T10:01:00Z",required_timeframes=("M5",))

    def test_quote_comparison_rejects_duplicate_source(self):
        q=quote("feed-a",1.1,1.1002)
        with self.assertRaises(MIEDSError):
            compare_quotes((q,q),reference_source_id="feed-a",
                now_utc="2026-12-04T10:00:02Z",max_age_seconds=5,max_deviation_bps=2)

    def test_invalid_or_unvalidated_score_fails_closed(self):
        for score in (OpportunityScore(None,"UNVALIDATED_BASELINE",()),
                      OpportunityScore(101,"UNVALIDATED_BASELINE",()),
                      OpportunityScore(99,"CALIBRATED",())):
            result=final_decision(data_verdict=DataVerdict.PASS,score=score,
                trigger_confirmed=True,risk_gate="APPROVED",prop_gate="APPROVED",
                material_conflict=False)
            self.assertEqual(result,FinalDecision.INSUFFICIENT_DATA)

    def test_risk_veto_precedes_unverified_prop_rule(self):
        score=OpportunityScore(99,"UNVALIDATED_BASELINE",())
        result=final_decision(data_verdict=DataVerdict.PASS,score=score,
            trigger_confirmed=True,risk_gate="VETO",prop_gate="RULE_UNVERIFIED",
            material_conflict=False)
        self.assertEqual(result,FinalDecision.REJECT)

    def test_unverified_prop_rules_have_explicit_disposition(self):
        score=OpportunityScore(99,"UNVALIDATED_BASELINE",())
        result=final_decision(data_verdict=DataVerdict.PASS,score=score,
            trigger_confirmed=True,risk_gate="APPROVED",prop_gate="RULE_UNVERIFIED",
            material_conflict=False)
        self.assertEqual(result,FinalDecision.RULE_UNVERIFIED)

    def test_rejected_market_data_is_not_reported_as_missing(self):
        score=OpportunityScore(99,"UNVALIDATED_BASELINE",())
        result=final_decision(data_verdict=DataVerdict.REJECT,score=score,
            trigger_confirmed=True,risk_gate="APPROVED",prop_gate="APPROVED",
            material_conflict=False)
        self.assertEqual(result,FinalDecision.REJECT)

    def test_currency_strength_rejects_mixed_horizons(self):
        rows=(
            PairReturn("EURUSD","EUR","USD",0.01,("a",),"2026-12-04T10:00:00Z",DataVerdict.PASS),
            PairReturn("GBPUSD","GBP","USD",0.02,("b",),"2026-12-04T11:00:00Z",DataVerdict.PASS),
        )
        with self.assertRaises(MIEDSError):
            calculate_currency_strength(rows)


class MIEDSEntryTests(unittest.TestCase):
    def make_opportunity(self, oid, *, risk="APPROVED", prop="APPROVED", score=85.0, as_of="2026-12-04T10:00:00Z", sources=("feed-a",)):
        entry=build_entry_map(side="BUY",entry_low=1.1,entry_high=1.101,
            ideal_entry=1.1005,trigger_price=1.101,stop_loss=1.099,
            take_profits=(1.103,),transaction_cost_price=0.0001,
            setup_expires_at_utc="2026-12-04T12:00:00Z")
        evidence=tuple(Evidence(f"e-{source}","price","source-backed price evidence",
            (source,),as_of,"M5",DataVerdict.PASS) for source in sources)
        return Opportunity(oid,"EURUSD",MarketKind.SPOT_FX,"BUY","strategy-v1","BREAKOUT",
            as_of,DataVerdict.PASS,entry,OpportunityScore(score,"UNVALIDATED_BASELINE",()),
            evidence,(),("close below 1.099",),"BULLISH","M5","LOW","GOOD",risk,prop)

    def test_scanner_ranks_only_triggered_gate_passed_opportunities(self):
        ready=self.make_opportunity("ready",score=88)
        waiting=self.make_opportunity("waiting",score=95)
        blocked=self.make_opportunity("blocked",risk="VETO",score=99)
        report=scan_with_healthy_fixture_sources((ready,waiting,blocked),now_utc="2026-12-04T10:01:00Z",
            trigger_confirmations={"ready":True,"blocked":True})
        self.assertEqual([x.opportunity_id for x in report.best_opportunities],["ready"])
        self.assertEqual(report.best_opportunities[0].disposition,"CANDIDATE_FOR_HUMAN_REVIEW")
        self.assertEqual(report.waiting_for_confirmation[0].reason,"entry_trigger_not_confirmed")
        self.assertEqual(report.rejected_opportunities[0].reason,"risk_or_prop_veto")


    def test_scanner_rejects_nonpassing_supporting_evidence(self):
        candidate = self.make_opportunity("bad-evidence")
        rejected_evidence = replace(candidate.supporting_evidence[0],
                                    verdict=DataVerdict.REJECT)
        candidate = replace(candidate, supporting_evidence=(rejected_evidence,))
        report = scan_with_healthy_fixture_sources(
            (candidate,), now_utc="2026-12-04T10:01:00Z",
            trigger_confirmations={"bad-evidence": True},
        )
        self.assertEqual(report.best_opportunities, ())
        self.assertEqual(report.rejected_opportunities[0].reason,
                         "supporting_evidence_rejected")

    def test_scanner_rejects_duplicate_evidence_ids_across_both_sides(self):
        candidate = self.make_opportunity("duplicate-evidence")
        duplicate = replace(candidate.supporting_evidence[0],
                            statement="same identity with conflicting role")
        candidate = replace(candidate, contradictory_evidence=(duplicate,))
        with self.assertRaisesRegex(MIEDSError, "scanner_evidence_ids_must_be_unique"):
            scan_with_healthy_fixture_sources(
                (candidate,), now_utc="2026-12-04T10:01:00Z",
                trigger_confirmations={"duplicate-evidence": True},
            )

    def test_scanner_waits_for_stale_supporting_evidence(self):
        candidate = self.make_opportunity("stale-evidence")
        stale_evidence = replace(candidate.supporting_evidence[0],
                                 observed_at_utc="2026-12-04T09:00:00Z")
        candidate = replace(candidate, supporting_evidence=(stale_evidence,))
        report = scan_with_healthy_fixture_sources(
            (candidate,), now_utc="2026-12-04T10:01:00Z",
            trigger_confirmations={"stale-evidence": True},
            evidence_max_age_seconds=300,
        )
        self.assertEqual(report.best_opportunities, ())
        self.assertEqual(report.waiting_for_confirmation[0].reason,
                         "evidence_snapshot_stale")

    def test_scanner_waits_for_credible_counter_evidence_review(self):
        candidate = self.make_opportunity("counter-evidence")
        counter = replace(candidate.supporting_evidence[0],
                          evidence_id="counter-1",
                          statement="credible opposing evidence")
        candidate = replace(candidate, contradictory_evidence=(counter,))
        report = scan_with_healthy_fixture_sources(
            (candidate,), now_utc="2026-12-04T10:01:00Z",
            trigger_confirmations={"counter-evidence": True},
        )
        self.assertEqual(report.best_opportunities[0].disposition,
                         "CANDIDATE_FOR_HUMAN_REVIEW")
        self.assertEqual(report.best_opportunities[0].opportunity_id,
                         "counter-evidence")

    def test_scanner_surveillance_gate_blocks_alerts_and_missing_coverage(self):
        candidate = self.make_opportunity("surveillance")
        blocked = scan_with_healthy_fixture_sources(
            (candidate,), now_utc="2026-12-04T10:01:00Z",
            trigger_confirmations={"surveillance": True},
            surveillance_state_by_opportunity={"surveillance": "WAIT_REVIEW_REQUIRED"},
        )
        self.assertEqual(blocked.best_opportunities, ())
        self.assertEqual(blocked.waiting_for_confirmation[0].reason,
                         "surveillance_gate:WAIT_REVIEW_REQUIRED")

        missing = scan_with_healthy_fixture_sources(
            (candidate,), now_utc="2026-12-04T10:01:00Z",
            trigger_confirmations={"surveillance": True},
            surveillance_state_by_opportunity={},
        )
        self.assertEqual(missing.waiting_for_confirmation[0].reason,
                         "surveillance_status_missing")

        passed = scan_with_healthy_fixture_sources(
            (candidate,), now_utc="2026-12-04T10:01:00Z",
            trigger_confirmations={"surveillance": True},
            surveillance_state_by_opportunity={
                "surveillance": "RESEARCH_CONTINUE_NO_PATTERN_FLAGGED"
            },
        )
        self.assertEqual(passed.best_opportunities[0].disposition,
                         "CANDIDATE_FOR_HUMAN_REVIEW")

    def test_scanner_session_gate_blocks_closed_or_missing_session_context(self):
        open_candidate = self.make_opportunity("open")
        closed_candidate = self.make_opportunity("closed")
        missing_candidate = self.make_opportunity("missing")
        veto_candidate = self.make_opportunity("veto", risk="VETO")
        report = scan_with_healthy_fixture_sources(
            (open_candidate, closed_candidate, missing_candidate, veto_candidate),
            now_utc="2026-12-04T10:01:00Z",
            trigger_confirmations={"open": True, "closed": True, "missing": True},
            session_open_by_opportunity={"open": True, "closed": False, "veto": False},
        )
        self.assertEqual([x.opportunity_id for x in report.best_opportunities], ["open"])
        reasons = {x.opportunity_id: x.reason for x in report.waiting_for_confirmation}
        self.assertEqual(reasons["closed"], "outside_configured_trading_session")
        self.assertEqual(reasons["missing"], "session_status_missing")
        self.assertEqual(report.rejected_opportunities[0].opportunity_id, "veto")
        self.assertEqual(report.rejected_opportunities[0].reason, "risk_or_prop_veto")

    def test_scanner_session_gate_rejects_non_boolean_values(self):
        with self.assertRaisesRegex(MIEDSError, "session_status_value_must_be_boolean"):
            scan_with_healthy_fixture_sources(
                (self.make_opportunity("bad"),),
                now_utc="2026-12-04T10:01:00Z",
                trigger_confirmations={"bad": True},
                session_open_by_opportunity={"bad": 1},
            )

    def test_scanner_requires_surveillance_snapshot_by_default(self):
        candidate = self.make_opportunity("surveillance-snapshot-required")
        report = scan_opportunities(
            (candidate,), now_utc="2026-12-04T10:01:00Z",
            trigger_confirmations={"surveillance-snapshot-required": True},
            source_health_state_by_id={"feed-a": "RECENT_SUCCESS_REPORTED"},
        )
        self.assertEqual(
            report.waiting_for_confirmation[0].reason,
            "surveillance_status_missing",
        )

    def test_scanner_requires_source_health_snapshot_by_default(self):
        candidate = self.make_opportunity("snapshot-required")
        report = scan_opportunities(
            (candidate,), now_utc="2026-12-04T10:01:00Z",
            trigger_confirmations={"snapshot-required": True},
        )
        self.assertEqual(
            report.waiting_for_confirmation[0].reason,
            "source_health_snapshot_missing",
        )

    def test_scanner_legacy_bypass_requires_explicit_opt_out(self):
        candidate = self.make_opportunity("legacy-opt-out")
        report = scan_opportunities(
            (candidate,), now_utc="2026-12-04T10:01:00Z",
            trigger_confirmations={"legacy-opt-out": True},
            require_source_health=False,
            surveillance_state_by_opportunity={
                "legacy-opt-out": "RESEARCH_CONTINUE_NO_PATTERN_FLAGGED"
            },
        )
        self.assertEqual(
            report.best_opportunities[0].disposition,
            "CANDIDATE_FOR_HUMAN_REVIEW",
        )

    def test_scanner_source_health_gate_requires_every_evidence_source(self):
        candidate = self.make_opportunity("source-gated", sources=("feed-a", "feed-b"))
        missing = scan_with_healthy_fixture_sources(
            (candidate,), now_utc="2026-12-04T10:01:00Z",
            trigger_confirmations={"source-gated": True},
            source_health_state_by_id={"feed-a": "RECENT_SUCCESS_REPORTED"},
        )
        self.assertEqual(missing.waiting_for_confirmation[0].reason, "source_health_status_missing")

        unhealthy = scan_with_healthy_fixture_sources(
            (candidate,), now_utc="2026-12-04T10:01:00Z",
            trigger_confirmations={"source-gated": True},
            source_health_state_by_id={
                "feed-a": "RECENT_SUCCESS_REPORTED", "feed-b": "OBSERVATION_STALE",
            },
        )
        self.assertEqual(unhealthy.waiting_for_confirmation[0].reason, "source_health_not_eligible")

    def test_source_registry_snapshot_integrates_with_mieds_scanner(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry = PersistentSourceRegistry.create_new(Path(tmp) / "sources.sqlite")
            contract = SourceContract(
                source_id="feed-a", provider_name="Reviewed Fixture",
                source_type="market_data", official_url="https://example.test/data",
                data_categories=("spot_quote",), terms_reference="https://example.test/terms",
                cost_class=CostClass.FREE, rate_limit_reference="published quota",
                coverage=("EURUSD",), auth_method="none", update_cadence_seconds=60,
                status=SourceStatus.REVIEWED, reviewed_at_utc="2026-12-04T10:00:00Z",
            )
            registry.register(
                contract, event_id="register-feed-a", actor_ref="test",
                recorded_at_utc="2026-12-04T10:00:00Z",
                idempotency_key="register-feed-a",
            )
            registry.observe(
                source_id="feed-a", outcome=ObservationOutcome.SUCCESS,
                observed_at_utc="2026-12-04T10:00:30Z", latency_ms=80,
                event_id="health-feed-a", actor_ref="test",
                recorded_at_utc="2026-12-04T10:00:31Z",
                idempotency_key="health-feed-a",
            )
            candidate = self.make_opportunity("integrated", sources=("feed-a",))
            report = scan_with_healthy_fixture_sources(
                (candidate,), now_utc="2026-12-04T10:01:00Z",
                trigger_confirmations={"integrated": True},
                source_health_state_by_id=registry.health_status_map(
                    as_of_utc="2026-12-04T10:01:00Z",
                ),
            )
            self.assertEqual(report.best_opportunities[0].disposition, "CANDIDATE_FOR_HUMAN_REVIEW")

    def test_scanner_source_health_gate_allows_only_recent_success_reported(self):
        candidate = self.make_opportunity("source-gated", sources=("feed-a",))
        report = scan_with_healthy_fixture_sources(
            (candidate,), now_utc="2026-12-04T10:01:00Z",
            trigger_confirmations={"source-gated": True},
            source_health_state_by_id={"feed-a": "RECENT_SUCCESS_REPORTED"},
        )
        self.assertEqual(report.best_opportunities[0].disposition, "CANDIDATE_FOR_HUMAN_REVIEW")

    def test_scanner_source_health_gate_requires_source_evidence(self):
        candidate = self.make_opportunity("no-source-evidence", sources=())
        report = scan_with_healthy_fixture_sources(
            (candidate,), now_utc="2026-12-04T10:01:00Z",
            trigger_confirmations={"no-source-evidence": True},
            source_health_state_by_id={},
        )
        self.assertEqual(report.waiting_for_confirmation[0].reason, "source_health_evidence_missing")

    def test_scanner_source_health_gate_rejects_malformed_states(self):
        candidate = self.make_opportunity("bad-health", sources=("feed-a",))
        with self.assertRaisesRegex(MIEDSError, "source_health_state_must_be_nonempty_string"):
            scan_with_healthy_fixture_sources(
                (candidate,), now_utc="2026-12-04T10:01:00Z",
                trigger_confirmations={"bad-health": True},
                source_health_state_by_id={"feed-a": True},
            )

    def test_risk_veto_precedes_source_health_wait(self):
        veto = self.make_opportunity("veto-health", risk="VETO")
        report = scan_with_healthy_fixture_sources(
            (veto,), now_utc="2026-12-04T10:01:00Z",
            trigger_confirmations={"veto-health": True},
            source_health_state_by_id={},
        )
        self.assertEqual(report.rejected_opportunities[0].reason, "risk_or_prop_veto")

    def test_scanner_rejects_stale_or_future_snapshots(self):
        stale=self.make_opportunity("stale",as_of="2026-12-04T09:00:00Z")
        future=self.make_opportunity("future",as_of="2026-12-04T11:00:00Z")
        report=scan_with_healthy_fixture_sources((stale,future),now_utc="2026-12-04T10:01:00Z",
            trigger_confirmations={"stale":True,"future":True},max_age_seconds=60)
        self.assertEqual(report.waiting_for_confirmation[0].reason,"opportunity_snapshot_stale")
        self.assertEqual(report.rejected_opportunities[0].reason,"future_opportunity_snapshot")

    def test_missing_score_dimension_has_no_score(self):
        result=score_opportunity({"regime":1.0,"structure":0.8})
        self.assertIsNone(result.score)
        self.assertEqual(result.status,"INSUFFICIENT_DATA")

    def test_complete_score_is_marked_unvalidated_baseline(self):
        values={k:0.8 for k in ("regime","structure","liquidity","trigger","mtf",
                                "fundamental","volume","statistics","execution","risk_reward")}
        result=score_opportunity(values)
        self.assertEqual(result.status,"UNVALIDATED_BASELINE")
        self.assertAlmostEqual(result.score,80.0)

    def test_buy_entry_map_calculates_cost_adjusted_rr(self):
        entry=build_entry_map(side="BUY",entry_low=1.1,entry_high=1.101,
                              ideal_entry=1.1005,trigger_price=1.101,
                              stop_loss=1.099,take_profits=(1.103,1.105),
                              transaction_cost_price=0.0001,
                              setup_expires_at_utc="2026-12-04T12:00:00Z")
        self.assertEqual(len(entry.risk_reward),2)
        self.assertGreater(entry.risk_reward[0],0)

    def test_sell_entry_map_requires_correct_direction(self):
        with self.assertRaises(MIEDSError):
            build_entry_map(side="SELL",entry_low=1.1,entry_high=1.101,
                            ideal_entry=1.1005,trigger_price=1.1,
                            stop_loss=1.099,take_profits=(1.098,),
                            transaction_cost_price=0,
                            setup_expires_at_utc="2026-12-04T12:00:00Z")

    def test_lifecycle_rejects_skipped_safety_states(self):
        with self.assertRaises(MIEDSError):
            transition_setup(opportunity_id="O1",previous=SetupState.ENTRY_CONFIRMED,
                             new=SetupState.EXECUTED,occurred_at_utc="2026-12-04T10:00:00Z",
                             reason="skip risk review")

    def test_data_validation_requires_evidence(self):
        with self.assertRaises(MIEDSError):
            transition_setup(opportunity_id="O1",previous=SetupState.DISCOVERED,
                             new=SetupState.DATA_VALIDATED,occurred_at_utc="2026-12-04T10:00:00Z",
                             reason="validate")

    def test_final_decision_never_emits_trade_instruction(self):
        score=OpportunityScore(99,"UNVALIDATED_BASELINE",())
        result=final_decision(data_verdict=DataVerdict.PASS,score=score,
                              trigger_confirmed=True,risk_gate="APPROVED",
                              prop_gate="APPROVED",material_conflict=False)
        self.assertEqual(result,FinalDecision.WAIT)
        self.assertNotIn(result,{FinalDecision.BUY,FinalDecision.SELL})

    def test_risk_or_prop_veto_blocks(self):
        score=OpportunityScore(99,"UNVALIDATED_BASELINE",())
        result=final_decision(data_verdict=DataVerdict.PASS,score=score,
                              trigger_confirmed=True,risk_gate="VETO",
                              prop_gate="APPROVED",material_conflict=False)
        self.assertEqual(result,FinalDecision.REJECT)

    def test_lifecycle_persists_to_existing_journal_idempotently(self):
        with tempfile.TemporaryDirectory() as tmp:
            journal=Phase3Journal.create_new(Path(tmp)/"mieds.sqlite")
            event=transition_setup(opportunity_id="O1",previous=None,
                                   new=SetupState.DISCOVERED,
                                   occurred_at_utc="2026-12-04T10:00:00Z",
                                   reason="candidate created")
            first=persist_lifecycle_event(journal,event,actor_ref="test")
            second=persist_lifecycle_event(journal,event,actor_ref="test")
            self.assertEqual(first.event_hash,second.event_hash)
            self.assertEqual(journal.count,1)
            self.assertTrue(journal.verify())


if __name__ == "__main__":
    unittest.main()
