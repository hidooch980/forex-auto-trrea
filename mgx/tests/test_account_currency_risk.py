import unittest
from dataclasses import replace

from mgx.account_currency_valuation import (
    AccountCurrencyRiskPolicy, AccountCurrencyValuationError,
    AccountCurrencyValuationReport, evaluate_account_currency_risk,
)


NOW = "2026-12-08T12:00:00Z"


def report(**changes):
    values = dict(
        account_currency="USD", as_of_utc=NOW, currency_count=2,
        net_value_account="878.00", gross_value_account="1322.00",
        valuations=(), quote_ids=("q-eurusd",), source_ids=("provider-a",),
        instrument_ids=("FX.EURUSD.SPOT",),
    )
    values.update(changes)
    return AccountCurrencyValuationReport(**values)


def policy(**changes):
    values = dict(
        policy_id="ACCT-RISK-USD-1", version="v1",
        account_currency="USD", maximum_absolute_net_value="1000",
        maximum_gross_value="1500", source_ref="operator-approved-risk-policy",
        approved_by="risk-owner", created_at_utc=NOW,
    )
    values.update(changes)
    return AccountCurrencyRiskPolicy(**values)


class AccountCurrencyRiskTests(unittest.TestCase):
    def test_passes_within_account_currency_caps(self):
        result = evaluate_account_currency_risk(report(), policy(), evaluated_at_utc=NOW)
        self.assertEqual(result.status, "PASS")
        self.assertFalse(result.execution_allowed)
        self.assertEqual(result.trade_signal, "NO_TRADE")

    def test_blocks_net_and_gross_caps(self):
        result = evaluate_account_currency_risk(
            report(), policy(maximum_absolute_net_value="800", maximum_gross_value="1200"),
            evaluated_at_utc=NOW,
        )
        self.assertEqual(result.status, "BLOCKED")
        self.assertIn("account_currency_net_limit_exceeded", result.blockers)
        self.assertIn("account_currency_gross_limit_exceeded", result.blockers)

    def test_account_currency_mismatch_rejected(self):
        with self.assertRaisesRegex(AccountCurrencyValuationError, "account_currency_policy_mismatch"):
            evaluate_account_currency_risk(
                report(), policy(account_currency="EUR"), evaluated_at_utc=NOW,
            )

    def test_stale_valuation_returns_stale(self):
        old = replace(report(), as_of_utc="2026-12-08T11:00:00Z")
        result = evaluate_account_currency_risk(old, policy(), evaluated_at_utc=NOW)
        self.assertEqual(result.status, "STALE")

    def test_future_valuation_fails_closed(self):
        future = replace(report(), as_of_utc="2026-12-08T12:00:01Z")
        result = evaluate_account_currency_risk(future, policy(), evaluated_at_utc=NOW)
        self.assertEqual(result.status, "INSUFFICIENT_DATA")
        self.assertIn("valuation_report_from_future", result.blockers)

    def test_stale_policy_fails_closed(self):
        old = policy(created_at_utc="2026-01-01T00:00:00Z")
        result = evaluate_account_currency_risk(
            report(), old, evaluated_at_utc=NOW, max_policy_age_days=30,
        )
        self.assertEqual(result.status, "INSUFFICIENT_DATA")

    def test_gross_must_cover_absolute_net(self):
        invalid = replace(report(), net_value_account="-900", gross_value_account="800")
        with self.assertRaisesRegex(AccountCurrencyValuationError, "gross_below_absolute_net"):
            evaluate_account_currency_risk(invalid, policy(), evaluated_at_utc=NOW)


if __name__ == "__main__":
    unittest.main()
