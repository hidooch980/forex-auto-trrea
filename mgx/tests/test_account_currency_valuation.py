import unittest
from mgx.portfolio_currency_exposure import CurrencyExposure, PortfolioCurrencyExposureReport
from mgx.account_currency_valuation import (
    AccountCurrencyValuationError, FXConversionQuote,
    value_portfolio_in_account_currency,
)


NOW = "2026-12-08T12:00:00Z"


def report(rows=None):
    return PortfolioCurrencyExposureReport(
        as_of_utc=NOW, position_count=1,
        exposures=tuple(rows or (CurrencyExposure("EUR", "800", "1200", "1000", "200"),)),
        instrument_ids=("FX.EURUSD.SPOT",), source_ids=("mt5-local",),
        reasons=("test_fixture",),
    )


def quote(qid, base, counter, bid, ask, *, at=NOW, source="provider-a"):
    return FXConversionQuote(
        qid, "FX." + base + counter + ".SPOT", base, counter,
        str(bid), str(ask), at, source,
    )


class AccountCurrencyValuationTests(unittest.TestCase):
    def test_direct_conversion_uses_bid_for_longs_and_ask_for_short_liabilities(self):
        result = value_portfolio_in_account_currency(
            report(), (quote("q-eurusd", "EUR", "USD", "1.10", "1.11"),),
            account_currency="USD", as_of_utc=NOW,
        )
        item = result.valuations[0]
        self.assertEqual(item.long_value_account, "1100.00")
        self.assertEqual(item.short_liability_account, "222.00")
        self.assertEqual(item.net_value_account, "878.00")
        self.assertEqual(item.gross_value_account, "1322.00")
        self.assertEqual(result.quote_ids, ("q-eurusd",))
        self.assertFalse(result.execution_allowed)
        self.assertEqual(result.trade_signal, "NO_TRADE")

    def test_reverse_conversion_uses_conservative_inverse_sides(self):
        rows = (CurrencyExposure("JPY", "800", "1200", "1000", "200"),)
        result = value_portfolio_in_account_currency(
            report(rows), (quote("q-usdjpy", "USD", "JPY", "149", "150"),),
            account_currency="USD", as_of_utc=NOW,
        )
        item = result.valuations[0]
        self.assertEqual(item.long_value_account, str(__import__("decimal").Decimal("1000") / __import__("decimal").Decimal("150")))
        self.assertEqual(item.short_liability_account, str(__import__("decimal").Decimal("200") / __import__("decimal").Decimal("149")))

    def test_unique_two_hop_conversion_path_is_provenanced(self):
        result = value_portfolio_in_account_currency(
            report(),
            (quote("q-eurgbp", "EUR", "GBP", "0.85", "0.86"),
             quote("q-gbpusd", "GBP", "USD", "1.25", "1.26")),
            account_currency="USD", as_of_utc=NOW,
        )
        self.assertEqual(result.valuations[0].long_value_account, "1062.5000")
        self.assertEqual(result.quote_ids, ("q-eurgbp", "q-gbpusd"))
        self.assertEqual(result.source_ids, ("provider-a",))

    def test_multiple_shortest_paths_fail_closed(self):
        with self.assertRaisesRegex(AccountCurrencyValuationError, "ambiguous_shortest_conversion_paths"):
            value_portfolio_in_account_currency(
                report(),
                (quote("q-eurgbp", "EUR", "GBP", "0.85", "0.86"),
                 quote("q-gbpusd", "GBP", "USD", "1.25", "1.26"),
                 quote("q-eurchf", "EUR", "CHF", "0.95", "0.96"),
                 quote("q-chfusd", "CHF", "USD", "1.05", "1.06")),
                account_currency="USD", as_of_utc=NOW,
            )

    def test_missing_path_fails_closed(self):
        with self.assertRaisesRegex(AccountCurrencyValuationError, "conversion_path_missing"):
            value_portfolio_in_account_currency(
                report(), (quote("q-gbpusd", "GBP", "USD", "1.25", "1.26"),),
                account_currency="USD", as_of_utc=NOW,
            )

    def test_stale_and_future_quotes_rejected(self):
        with self.assertRaisesRegex(AccountCurrencyValuationError, "conversion_quote_stale"):
            value_portfolio_in_account_currency(
                report(), (quote("q-eurusd", "EUR", "USD", "1.10", "1.11", at="2026-12-08T11:00:00Z"),),
                account_currency="USD", as_of_utc=NOW,
            )
        with self.assertRaisesRegex(AccountCurrencyValuationError, "conversion_quote_from_future"):
            value_portfolio_in_account_currency(
                report(), (quote("q-eurusd", "EUR", "USD", "1.10", "1.11", at="2026-12-08T12:00:01Z"),),
                account_currency="USD", as_of_utc=NOW,
            )

    def test_invalid_spread_and_duplicate_pair_rejected(self):
        with self.assertRaisesRegex(AccountCurrencyValuationError, "bid_exceeds_ask"):
            value_portfolio_in_account_currency(
                report(), (quote("q-eurusd", "EUR", "USD", "1.12", "1.11"),),
                account_currency="USD", as_of_utc=NOW,
            )
        with self.assertRaisesRegex(AccountCurrencyValuationError, "duplicate_conversion_pair"):
            value_portfolio_in_account_currency(
                report(), (quote("q1", "EUR", "USD", "1.10", "1.11"),
                           quote("q2", "EUR", "USD", "1.10", "1.11")),
                account_currency="USD", as_of_utc=NOW,
            )

    def test_signed_exposure_arithmetic_must_reconcile(self):
        invalid = report((CurrencyExposure("EUR", "900", "1200", "1000", "200"),))
        with self.assertRaisesRegex(AccountCurrencyValuationError, "arithmetic_inconsistent"):
            value_portfolio_in_account_currency(
                invalid, (quote("q-eurusd", "EUR", "USD", "1.10", "1.11"),),
                account_currency="USD", as_of_utc=NOW,
            )

    def test_exposure_snapshot_must_be_fresh_and_not_from_future(self):
        stale = report()
        stale = PortfolioCurrencyExposureReport(
            as_of_utc="2026-12-08T11:00:00Z", position_count=1,
            exposures=stale.exposures, instrument_ids=stale.instrument_ids,
            source_ids=stale.source_ids, reasons=stale.reasons,
        )
        with self.assertRaisesRegex(AccountCurrencyValuationError, "exposure_report_stale"):
            value_portfolio_in_account_currency(
                stale, (quote("q-eurusd", "EUR", "USD", "1.10", "1.11"),),
                account_currency="USD", as_of_utc=NOW,
            )
        future = PortfolioCurrencyExposureReport(
            as_of_utc="2026-12-08T12:00:01Z", position_count=1,
            exposures=stale.exposures, instrument_ids=stale.instrument_ids,
            source_ids=stale.source_ids, reasons=stale.reasons,
        )
        with self.assertRaisesRegex(AccountCurrencyValuationError, "exposure_report_from_future"):
            value_portfolio_in_account_currency(
                future, (quote("q-eurusd", "EUR", "USD", "1.10", "1.11"),),
                account_currency="USD", as_of_utc=NOW,
            )

    def test_non_ascii_currency_code_rejected(self):
        with self.assertRaisesRegex(AccountCurrencyValuationError, "uppercase_iso_code"):
            value_portfolio_in_account_currency(
                report(), (quote("q-eurusd", "EUR", "USD", "1.10", "1.11"),),
                account_currency="ÜSD", as_of_utc=NOW,
            )

    def test_timezone_is_mandatory(self):
        with self.assertRaisesRegex(AccountCurrencyValuationError, "timezone_required"):
            value_portfolio_in_account_currency(
                report(), (quote("q-eurusd", "EUR", "USD", "1.10", "1.11", at="2026-12-08T12:00:00"),),
                account_currency="USD", as_of_utc=NOW,
            )


if __name__ == "__main__":
    unittest.main()
