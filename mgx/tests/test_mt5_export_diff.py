import unittest

from mgx.mt5_export_diff import compare_deal_record_sets


def row(deal, **overrides):
    value = {
        "account": "123456", "server": "Demo", "currency": "USD",
        "deal": str(deal), "order": str(80000 + deal), "position": str(90000 + deal),
        "symbol": "EURUSD", "magic": "7", "deal_type": "0", "entry": "0",
        "reason": "0", "volume": "0.10", "price": "1.1", "profit": "0",
        "commission": "0", "swap": "0", "fee": "0", "time_msc": "1796803200000",
        "deal_time": "1796803200", "comment": "fixture",
    }
    value.update(overrides)
    return value


class MT5IndependentExportDiffTests(unittest.TestCase):
    def test_identical_sets(self):
        records = {"1": row(1)}
        result = compare_deal_record_sets(records, records)
        self.assertEqual(result["status"], "IDENTICAL_DEAL_SETS")
        self.assertEqual(result["unchanged_deals"], 1)

    def test_added_and_removed_tickets(self):
        result = compare_deal_record_sets({"1": row(1)}, {"2": row(2)})
        self.assertEqual(result["added_in_later"], ["2"])
        self.assertEqual(result["removed_from_later"], ["1"])
        self.assertEqual(result["status"], "DEAL_SET_DIFFERENCES_FOUND")

    def test_changed_financial_fields_are_reported(self):
        result = compare_deal_record_sets(
            {"1": row(1)}, {"1": row(1, commission="-0.25")}
        )
        self.assertEqual(result["changed_deals"], [{"deal": "1", "fields": ["commission"]}])

    def test_completeness_and_cause_are_never_inferred(self):
        result = compare_deal_record_sets({}, {})
        self.assertEqual(result["completeness"], "NOT_VERIFIED")
        self.assertEqual(result["difference_cause"], "NOT_INFERRED")


if __name__ == "__main__":
    unittest.main()
