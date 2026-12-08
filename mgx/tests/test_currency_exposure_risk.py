import unittest
from dataclasses import replace

from mgx.portfolio_currency_exposure import (
    FXExposurePosition, calculate_portfolio_currency_exposure,
)
from mgx.instrument_registry import InstrumentContract, InstrumentRegistry, InstrumentStatus
from mgx.currency_exposure_risk import (
    CurrencyExposureLimit, CurrencyExposurePolicy, CurrencyRiskPolicyError,
    evaluate_currency_exposure_policy,
)


NOW = "2026-12-08T12:00:00Z"


def make_report():
    contract = InstrumentContract(
        instrument_id="FX.EURUSD.SPOT", asset_class="FX", instrument_type="SPOT",
        venue_id="BROKER_A", market_scope="SPOT", broker_symbol="EURUSD.a",
        base_currency="EUR", quote_currency="USD", price_increment="0.00001",
        pip_size="0.0001", contract_size="100000", lot_minimum="0.01",
        lot_maximum="100", lot_step="0.01", quote_unit="USD per EUR",
        venue_timezone="UTC", session_calendar_id="FX_WEEKDAY_V1",
        contract_version="1", status=InstrumentStatus.ACTIVE,
    )
    registry = InstrumentRegistry((contract,))
    row = FXExposurePosition("p1", "BROKER_A", "SPOT", "EURUSD.a", "BUY",
                             "10000", "1.10", NOW, "operator-mark")
    return calculate_portfolio_currency_exposure((row,), registry=registry, as_of_utc=NOW)


def policy(limits=None, created=NOW):
    return CurrencyExposurePolicy(
        "POLICY-1", "v1", "operator-approved-local-policy", "risk-owner",
        created, tuple(limits or (
            CurrencyExposureLimit("EUR", "12000", "12000"),
            CurrencyExposureLimit("USD", "12000", "12000"),
        )),
    )


class CurrencyExposureRiskTests(unittest.TestCase):
    def test_passes_when_all_native_unit_limits_hold(self):
        result = evaluate_currency_exposure_policy(
            make_report(), policy(), evaluated_at_utc=NOW)
        self.assertEqual(result.status, "PASS")
        self.assertEqual(len(result.measurements), 2)
        self.assertFalse(result.execution_allowed)
        self.assertEqual(result.trade_signal, "NO_TRADE")

    def test_blocks_net_or_gross_limit_breach(self):
        result = evaluate_currency_exposure_policy(
            make_report(), policy((
                CurrencyExposureLimit("EUR", "9000", "12000"),
                CurrencyExposureLimit("USD", "12000", "12000"),
            )), evaluated_at_utc=NOW)
        self.assertEqual(result.status, "BLOCKED")
        self.assertIn("currency_exposure_limit_exceeded:EUR", result.blockers)

    def test_missing_currency_limit_blocks(self):
        result = evaluate_currency_exposure_policy(
            make_report(), policy((CurrencyExposureLimit("EUR", "20000", "20000"),)),
            evaluated_at_utc=NOW)
        self.assertEqual(result.status, "BLOCKED")
        self.assertIn("currency_limit_missing:USD", result.blockers)

    def test_stale_report_waits(self):
        old = replace(make_report(), as_of_utc="2026-12-08T11:00:00Z")
        result = evaluate_currency_exposure_policy(old, policy(), evaluated_at_utc=NOW)
        self.assertEqual(result.status, "STALE")

    def test_stale_policy_fails_closed(self):
        old_policy = policy(created="2026-01-01T00:00:00Z")
        result = evaluate_currency_exposure_policy(
            make_report(), old_policy, evaluated_at_utc=NOW, max_policy_age_days=30)
        self.assertEqual(result.status, "INSUFFICIENT_DATA")

    def test_duplicate_limits_rejected(self):
        with self.assertRaisesRegex(CurrencyRiskPolicyError, "duplicate_currency_limit"):
            policy((CurrencyExposureLimit("EUR", "1", "1"),
                    CurrencyExposureLimit("EUR", "2", "2"))).validate()

    def test_negative_or_nonfinite_limits_rejected(self):
        with self.assertRaises(CurrencyRiskPolicyError):
            CurrencyExposureLimit("EUR", "-1", "10").validate()
        with self.assertRaises(CurrencyRiskPolicyError):
            CurrencyExposureLimit("USD", "NaN", "10").validate()


if __name__ == "__main__":
    unittest.main()
