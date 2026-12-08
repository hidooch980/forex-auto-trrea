from __future__ import annotations

from datetime import datetime, timedelta, timezone
import unittest

from mgx.authoritative_source_catalog import official_market_sources
from mgx.gfimac import SourceStatus
from mgx.market_surveillance import (
    InstitutionalPositionSnapshot,
    BankParticipationSnapshot,
    MarketEvent,
    SurveillanceError,
    compare_institutional_positions,
    compare_bank_participation,
    robust_price_volume_anomaly,
    scan_market_events,
    surveillance_research_gate,
    StrategyStyleProfile,
)


class MarketSurveillanceTests(unittest.TestCase):
    def event(self, event_id, seconds, event_type, *, actor="PSEUDO-1",
              order_id=None, price=1.1, owner_buy=None, owner_sell=None, ref_mid=None):
        stamp = datetime(2026, 12, 8, tzinfo=timezone.utc) + timedelta(seconds=seconds)
        sequence_by_venue = getattr(self, "_sequence_by_venue", {})
        sequence_by_venue["TEST-VENUE"] = sequence_by_venue.get("TEST-VENUE", 0) + 1
        self._sequence_by_venue = sequence_by_venue
        return MarketEvent(
            event_id=event_id,
            event_time_utc=stamp.isoformat().replace("+00:00", "Z"),
            symbol="EURUSD",
            venue="TEST-VENUE",
            event_type=event_type,
            actor_ref=actor,
            order_id=order_id or event_id,
            side="BUY",
            price=price,
            quantity=100000,
            buyer_owner_ref=owner_buy,
            seller_owner_ref=owner_sell,
            reference_mid=ref_mid,
            reference_source_id="INDEPENDENT-LP" if ref_mid is not None else None,
            sequence_scope_id="TEST-CHANNEL",
            sequence_number=sequence_by_venue["TEST-VENUE"],
        )


    def test_official_source_catalog_is_primary_and_never_claims_connected(self):
        sources = official_market_sources()
        ids = {source.source_id for source in sources}
        self.assertIn("CFTC_TFF_WEEKLY", ids)
        self.assertIn("CFTC_BANK_PARTICIPATION_MONTHLY", ids)
        self.assertIn("BIS_FX_GLOBAL_CODE", ids)
        self.assertTrue(all(source.status is SourceStatus.REGISTERED_UNVERIFIED for source in sources))
        self.assertTrue(all(source.official_url.startswith("https://") for source in sources))

    def test_empty_data_is_explicitly_insufficient_and_no_trade(self):
        report = scan_market_events([])
        self.assertEqual(report["status"], "DATA_INSUFFICIENT")
        self.assertEqual(report["trade_signal"], "NO_TRADE")
        self.assertFalse(report["execution_allowed"])

    def test_rapid_multi_level_cancellations_are_review_only(self):
        events = []
        for index, price in enumerate((1.1000, 1.1002, 1.1004)):
            events.append(self.event(f"new-{index}", index, "NEW", order_id=f"o-{index}", price=price))
            events.append(self.event(f"cancel-{index}", index + 1, "CANCEL", order_id=f"o-{index}", price=price))
        report = scan_market_events(events, order_book_complete=True)
        codes = {item["alert_code"] for item in report["alerts"]}
        self.assertIn("RAPID_MULTI_LEVEL_CANCELS", codes)
        self.assertTrue(all(item["disposition"] == "REVIEW_REQUIRED" for item in report["alerts"]))
        self.assertTrue(all(item["legal_conclusion"] is False for item in report["alerts"]))
        self.assertFalse(report["execution_allowed"])


    def test_multi_level_cancellations_spread_outside_rapid_window_do_not_alert(self):
        events = []
        for index, price in enumerate((1.1000, 1.1002, 1.1004)):
            base = index * 10
            events.append(self.event(f"slow-new-{index}", base, "NEW", order_id=f"slow-{index}", price=price))
            events.append(self.event(f"slow-cancel-{index}", base + 1, "CANCEL", order_id=f"slow-{index}", price=price))
        report = scan_market_events(events, order_book_complete=True)
        self.assertNotIn("RAPID_MULTI_LEVEL_CANCELS", {x["alert_code"] for x in report["alerts"]})

    def test_layering_indicator_requires_complete_order_lifecycle(self):
        events = []
        for index, price in enumerate((1.1000, 1.1002, 1.1004)):
            events.append(self.event(f"partial-new-{index}", index, "NEW", order_id=f"po-{index}", price=price))
            events.append(self.event(f"partial-cancel-{index}", index + 1, "CANCEL", order_id=f"po-{index}", price=price))
        report = scan_market_events(events, order_book_complete=False)
        self.assertNotIn("RAPID_MULTI_LEVEL_CANCELS", {x["alert_code"] for x in report["alerts"]})

    def test_self_match_needs_beneficial_owner_linkage(self):
        event = self.event("trade-1", 1, "EXECUTION", owner_buy="OWNER-X", owner_sell="OWNER-X")
        report = scan_market_events([event])
        self.assertEqual(report["alerts"][0]["alert_code"], "SAME_BENEFICIAL_OWNER_EXECUTION")

    def test_off_market_execution_uses_independent_reference_mid(self):
        event = self.event("trade-2", 1, "EXECUTION", owner_buy="A", owner_sell="B",
                           price=1.105, ref_mid=1.100)
        report = scan_market_events([event])
        self.assertIn("OFF_MARKET_EXECUTION_PRICE", {x["alert_code"] for x in report["alerts"]})

    def test_duplicate_event_and_naive_timestamp_are_rejected(self):
        event = self.event("same", 1, "NEW")
        with self.assertRaisesRegex(SurveillanceError, "duplicate_event_id"):
            scan_market_events([event, event])
        bad = MarketEvent(**{**event.__dict__, "event_time_utc": "2026-12-08T00:00:00"})
        with self.assertRaisesRegex(SurveillanceError, "timestamp_must_be_utc"):
            scan_market_events([bad])

    def test_cancel_ratio_needs_complete_order_book_and_minimum_sample(self):
        events = []
        for index in range(20):
            events.append(self.event(f"new-{index}", index, "NEW", order_id=f"o-{index}"))
        for index in range(20):
            events.append(self.event(f"cancel-{index}", index + 30, "CANCEL", order_id=f"o-{index}"))
        partial = scan_market_events(events, order_book_complete=False)
        complete = scan_market_events(events, order_book_complete=True)
        self.assertNotIn("HIGH_CANCEL_TO_NEW_RATIO", {x["alert_code"] for x in partial["alerts"]})
        self.assertIn("HIGH_CANCEL_TO_NEW_RATIO", {x["alert_code"] for x in complete["alerts"]})


    def test_cancels_before_order_submission_do_not_count_toward_cancel_ratio(self):
        events = []
        for index in range(20):
            events.append(self.event(f"early-cancel-{index}", index, "CANCEL", order_id=f"o-{index}"))
        for index in range(20):
            events.append(self.event(f"late-new-{index}", index + 30, "NEW", order_id=f"o-{index}"))
        report = scan_market_events(events, order_book_complete=True)
        self.assertNotIn("HIGH_CANCEL_TO_NEW_RATIO", {x["alert_code"] for x in report["alerts"]})

    def test_unmatched_cancels_do_not_inflate_cancel_ratio(self):
        events = []
        for index in range(20):
            events.append(self.event(f"ratio-new-{index}", index, "NEW", order_id=f"known-{index}"))
        for index in range(20):
            events.append(self.event(f"ratio-cancel-{index}", index + 30, "CANCEL", order_id=f"unknown-{index}"))
        report = scan_market_events(events, order_book_complete=True)
        self.assertNotIn("HIGH_CANCEL_TO_NEW_RATIO", {x["alert_code"] for x in report["alerts"]})

    def test_price_volume_outlier_is_not_attributed_to_a_trader(self):
        observations = [(0.001, 100.0)] * 19 + [(0.2, 10000.0)]
        result = robust_price_volume_anomaly(observations)
        self.assertEqual(result["status"], "MARKET_ANOMALY_REVIEW")
        self.assertEqual(result["attribution"], "NONE")
        self.assertFalse(result["execution_allowed"])

    def test_cot_institutional_positioning_is_aggregated_and_not_trade_signal(self):
        previous = InstitutionalPositionSnapshot(
            "EUR FX FUTURES", "2026-12-01", "DEALER_INTERMEDIARY",
            1000, 800, 100, 10000, "CFTC_TFF",
        )
        current = InstitutionalPositionSnapshot(
            "EUR FX FUTURES", "2026-12-08", "DEALER_INTERMEDIARY",
            1200, 700, 150, 11000, "CFTC_TFF",
        )
        result = compare_institutional_positions(current, previous)
        self.assertEqual(result["net_position_contracts"], 500)
        self.assertEqual(result["net_change_contracts"], 300)
        self.assertEqual(result["trade_signal"], "NO_TRADE")
        self.assertIn("AGGREGATED", result["interpretation"])


    def test_complete_order_book_requires_sequence_numbers(self):
        event = self.event("missing-sequence", 1, "NEW")
        missing = MarketEvent(**{
            **event.__dict__, "sequence_scope_id": None, "sequence_number": None,
        })
        report = scan_market_events([missing], order_book_complete=True)
        self.assertEqual(report["status"], "DATA_INSUFFICIENT")
        self.assertFalse(report["order_book_complete"])
        self.assertFalse(report["execution_allowed"])

    def test_sequence_gaps_make_complete_capture_unobservable(self):
        first = self.event("sequence-1", 1, "NEW")
        second = self.event("sequence-3", 2, "NEW")
        second = MarketEvent(**{**second.__dict__, "sequence_number": first.sequence_number + 2})
        report = scan_market_events([first, second], order_book_complete=True)
        self.assertEqual(report["status"], "DATA_INSUFFICIENT")
        self.assertFalse(report["order_book_complete"])

    def test_sequence_timestamp_conflict_makes_capture_unobservable(self):
        later_sequence_earlier_time = self.event("sequence-time-1", 10, "NEW")
        earlier_sequence_later_time = self.event("sequence-time-2", 5, "NEW")
        report = scan_market_events(
            [later_sequence_earlier_time, earlier_sequence_later_time],
            order_book_complete=True,
        )
        self.assertEqual(report["status"], "DATA_INSUFFICIENT")
        self.assertFalse(report["order_book_complete"])

    def test_cancel_ratio_does_not_join_orders_across_venues(self):
        events = []
        for index in range(20):
            events.append(self.event(f"venue-a-new-{index}", index, "NEW", order_id=f"shared-{index}"))
        for index in range(20):
            row = self.event(f"venue-b-cancel-{index}", index + 30, "CANCEL", order_id=f"shared-{index}")
            events.append(MarketEvent(**{**row.__dict__, "venue": "OTHER-VENUE",
                                         "sequence_scope_id": "OTHER-CHANNEL",
                                         "sequence_number": index + 1}))
        report = scan_market_events(events, order_book_complete=True)
        self.assertNotIn("HIGH_CANCEL_TO_NEW_RATIO", {item["alert_code"] for item in report["alerts"]})

    def test_event_burst_is_not_aggregated_across_venues(self):
        events = []
        for venue in ("VENUE-A", "VENUE-B"):
            for index in range(25):
                row = self.event(f"{venue}-{index}", index % 2, "NEW")
                events.append(MarketEvent(**{**row.__dict__, "venue": venue,
                                             "sequence_scope_id": venue + "-CHANNEL",
                                             "sequence_number": index + 1}))
        report = scan_market_events(events, order_book_complete=False)
        self.assertNotIn("ABNORMAL_ORDER_EVENT_BURST", {item["alert_code"] for item in report["alerts"]})

    def test_reference_mid_must_be_from_independent_source(self):
        event = MarketEvent(
            event_id="trade-ref", event_time_utc="2026-12-08T00:00:00Z",
            symbol="EURUSD", venue="VENUE-A", event_type="EXECUTION",
            actor_ref="P", order_id="O", side="BUY", price=1.1, quantity=1,
            buyer_owner_ref="A", seller_owner_ref="B", reference_mid=1.0,
            reference_source_id="VENUE-A",
        )
        with self.assertRaisesRegex(SurveillanceError, "independent_reference_source_required"):
            scan_market_events([event])

    def test_invalid_boolean_completeness_is_rejected(self):
        with self.assertRaisesRegex(SurveillanceError, "order_book_complete_must_be_boolean"):
            scan_market_events([], order_book_complete="yes")


    def test_surveillance_gate_blocks_alerts_and_unobservable_order_book(self):
        alert_report = scan_market_events([
            self.event("trade-gate", 1, "EXECUTION", owner_buy="X", owner_sell="X")
        ])
        self.assertEqual(surveillance_research_gate(alert_report)["disposition"], "WAIT_REVIEW_REQUIRED")
        partial_report = scan_market_events([self.event("new-gate", 1, "NEW")], order_book_complete=False)
        self.assertEqual(surveillance_research_gate(partial_report)["disposition"], "NOT_OBSERVABLE")
        empty_report = scan_market_events([])
        self.assertEqual(surveillance_research_gate(empty_report)["disposition"], "WAIT_DATA_INSUFFICIENT")


    def test_cftc_bank_participation_is_monthly_aggregate_not_named_bank(self):
        previous = BankParticipationSnapshot(
            "EUR FX FUTURES", "2026-11-01", "NON_US_BANKS",
            800, 900, 50, 10000, "CFTC_BPR",
        )
        current = BankParticipationSnapshot(
            "EUR FX FUTURES", "2026-12-01", "NON_US_BANKS",
            1000, 850, 75, 11000, "CFTC_BPR",
        )
        result = compare_bank_participation(current, previous)
        self.assertEqual(result["net_position_contracts"], 150)
        self.assertEqual(result["net_change_contracts"], 250)
        self.assertIn("AGGREGATED_BANK", result["interpretation"])
        self.assertFalse(result["execution_allowed"])

    def test_strategy_profile_requires_traceable_evidence_and_oos_status(self):
        profile = StrategyStyleProfile(
            profile_id="FX-TREND-001",
            style="TREND_MOMENTUM_CTA",
            hypothesis="Time-series momentum may persist across liquid FX futures.",
            instruments=("EUR FX FUTURES",),
            horizons=("W1", "D1"),
            required_data=("point_in_time_settlement", "roll_adjusted_history"),
            failure_regimes=("sideways_chop", "volatility_shock"),
            source_references=("CFTC_TFF_DOC", "PEER_REVIEWED_STUDY_01"),
            evidence_class="PEER_REVIEWED",
            validation_status="RESEARCHED",
        )
        profile.validate()
        invalid = StrategyStyleProfile(
            **{**profile.__dict__, "evidence_class": "SECONDARY_ATTRIBUTED",
               "validation_status": "OOS_VALIDATED"}
        )
        with self.assertRaisesRegex(SurveillanceError, "secondary_attribution_cannot_validate_strategy"):
            invalid.validate()


    def test_institutional_snapshot_rejects_non_string_report_date(self):
        snapshot = InstitutionalPositionSnapshot(
            "EUR", 20261208, "LEVERAGED_FUNDS", 10, 5, 0, 100, "CFTC"
        )
        with self.assertRaisesRegex(SurveillanceError, "report_date_must_be_iso_date"):
            snapshot.validate()

    def test_cot_scope_mismatch_rejected(self):
        a = InstitutionalPositionSnapshot("EUR", "2026-12-01", "LEVERAGED_FUNDS", 10, 5, 0, 100, "CFTC")
        b = InstitutionalPositionSnapshot("JPY", "2026-12-08", "LEVERAGED_FUNDS", 20, 5, 0, 100, "CFTC")
        with self.assertRaisesRegex(SurveillanceError, "position_snapshots_scope_mismatch"):
            compare_institutional_positions(b, a)


if __name__ == "__main__":
    unittest.main()
