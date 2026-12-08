import unittest
from dataclasses import replace

from mgx.instrument_registry import InstrumentContract, InstrumentRegistry, InstrumentStatus
from mgx.portfolio_currency_exposure import (
    CurrencyExposureError, FXExposurePosition, calculate_portfolio_currency_exposure,
)


NOW = "2026-12-08T12:00:00Z"


def registry(status=InstrumentStatus.ACTIVE):
    return InstrumentRegistry((InstrumentContract(
        instrument_id="FX.EURUSD.SPOT", asset_class="FX", instrument_type="SPOT",
        venue_id="BROKER_A", market_scope="SPOT", broker_symbol="EURUSD.a",
        base_currency="EUR", quote_currency="USD", price_increment="0.00001",
        pip_size="0.0001", contract_size="100000", lot_minimum="0.01",
        lot_maximum="100", lot_step="0.01", quote_unit="USD per EUR",
        venue_timezone="UTC", session_calendar_id="FX_WEEKDAY_V1",
        contract_version="1", status=status,
    ),))


def position(**overrides):
    values = dict(position_id="p1", venue_id="BROKER_A", market_scope="SPOT",
        broker_symbol="EURUSD.a", side="BUY", base_units="10000",
        mark_price="1.10", mark_as_of_utc=NOW, source_id="operator-mark-1")
    values.update(overrides)
    return FXExposurePosition(**values)


class PortfolioCurrencyExposureTests(unittest.TestCase):
    def test_buy_exposure_is_long_base_and_short_quote(self):
        report = calculate_portfolio_currency_exposure(
            (position(),), registry=registry(), as_of_utc=NOW)
        by_currency = {item.currency: item for item in report.exposures}
        self.assertEqual(by_currency["EUR"].net_units, "10000")
        self.assertEqual(by_currency["USD"].net_units, "-11000.00")
        self.assertEqual(by_currency["USD"].short_units, "11000.00")
        self.assertFalse(report.execution_allowed)
        self.assertEqual(report.trade_signal, "NO_TRADE")

    def test_sell_reverses_signed_exposure(self):
        report = calculate_portfolio_currency_exposure(
            (position(side="SELL"),), registry=registry(), as_of_utc=NOW)
        by_currency = {item.currency: item for item in report.exposures}
        self.assertEqual(by_currency["EUR"].net_units, "-10000")
        self.assertEqual(by_currency["USD"].net_units, "11000.00")

    def test_multiple_pairs_net_same_currency(self):
        eurusd = position()
        usdjpy = replace(position(), position_id="p2", broker_symbol="USDJPY",
                         base_units="5000", mark_price="150")
        reg = InstrumentRegistry((*registry().snapshot(), InstrumentContract(
            instrument_id="FX.USDJPY.SPOT", asset_class="FX", instrument_type="SPOT",
            venue_id="BROKER_A", market_scope="SPOT", broker_symbol="USDJPY",
            base_currency="USD", quote_currency="JPY", price_increment="0.001",
            pip_size="0.01", contract_size="100000", lot_minimum="0.01",
            lot_maximum="100", lot_step="0.01", quote_unit="JPY per USD",
            venue_timezone="UTC", session_calendar_id="FX_WEEKDAY_V1",
            contract_version="1", status=InstrumentStatus.ACTIVE,
        )))
        report = calculate_portfolio_currency_exposure(
            (eurusd, usdjpy), registry=reg, as_of_utc=NOW)
        usd = next(item for item in report.exposures if item.currency == "USD")
        self.assertEqual(usd.net_units, "-6000.00")

    def test_unknown_suffix_is_not_guessed(self):
        with self.assertRaisesRegex(CurrencyExposureError, "instrument_registry_mapping"):
            calculate_portfolio_currency_exposure(
                (position(broker_symbol="EURUSD.pro"),), registry=registry(), as_of_utc=NOW)

    def test_stale_and_future_marks_fail_closed(self):
        with self.assertRaisesRegex(CurrencyExposureError, "mark_timestamp_stale"):
            calculate_portfolio_currency_exposure(
                (position(mark_as_of_utc="2026-12-08T11:00:00Z"),),
                registry=registry(), as_of_utc=NOW)
        with self.assertRaisesRegex(CurrencyExposureError, "mark_timestamp_future"):
            calculate_portfolio_currency_exposure(
                (position(mark_as_of_utc="2026-12-08T12:01:00Z"),),
                registry=registry(), as_of_utc=NOW)

    def test_inactive_contract_blocks(self):
        with self.assertRaisesRegex(CurrencyExposureError, "not_active_fx"):
            calculate_portfolio_currency_exposure(
                (position(),), registry=registry(InstrumentStatus.SUSPENDED), as_of_utc=NOW)

    def test_duplicate_position_ids_rejected(self):
        with self.assertRaisesRegex(CurrencyExposureError, "duplicate_position_id"):
            calculate_portfolio_currency_exposure(
                (position(), position()), registry=registry(), as_of_utc=NOW)


if __name__ == "__main__":
    unittest.main()
