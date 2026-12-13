import unittest

from mgx.execution_lab import ExecutionDataError, compare_brokers, parse_csv, summarize


HEADER = ("broker_id,dataset_id,timestamp_utc,symbol,account_type,session,event_window,"
          "side,bid,ask,point_size,requested_price,fill_price,fill_status,latency_ms\n")


def row(broker, status="filled", fill="1.1002", side="buy", latency="100"):
    return f"{broker},dataset-{broker},2026-12-04T10:00:00Z,EURUSD,raw,London,normal,{side},1.1000,1.1001,0.0001,1.1001,{fill},{status},{latency}\n"


class ExecutionLabTests(unittest.TestCase):
    def test_parse_and_calculate_spread_slippage_latency(self):
        observations = parse_csv(HEADER + row("A"))
        metrics = summarize(observations)[0]
        self.assertEqual(metrics.observations, 1)
        self.assertEqual(metrics.spread_median_points, 1.0)
        self.assertEqual(metrics.adverse_slippage_mean_points, 1.0)
        self.assertEqual(metrics.latency_median_ms, 100.0)

    def test_sell_slippage_direction_is_correct(self):
        observations = parse_csv(HEADER + row("A", fill="1.1000", side="sell"))
        metrics = summarize(observations)[0]
        self.assertEqual(metrics.adverse_slippage_mean_points, 1.0)

    def test_reject_and_requote_are_not_fills(self):
        data = HEADER + row("A", status="rejected", fill="") + row("A", status="requote", fill="")
        metrics = summarize(parse_csv(data))[0]
        self.assertEqual(metrics.filled, 0)
        self.assertEqual(metrics.reject_rate_percent, 50.0)
        self.assertEqual(metrics.requote_rate_percent, 50.0)

    def test_missing_required_column_rejected(self):
        with self.assertRaises(ExecutionDataError):
            parse_csv("broker_id,symbol\nA,EURUSD\n")

    def test_invalid_timestamp_rejected(self):
        with self.assertRaises(ExecutionDataError):
            parse_csv(HEADER + row("A").replace("2026-12-04T10:00:00Z", "not-a-date"))

    def test_cross_broker_comparison_requires_same_stratum_and_sample(self):
        rows = parse_csv(HEADER + row("A") + row("B"))
        result = compare_brokers(rows, minimum_samples_per_broker=2)
        self.assertEqual(len(result["comparisons"]), 1)
        self.assertFalse(result["comparisons"][0]["comparable"])
        self.assertFalse(result["comparisons"][0]["ranking_permitted"])

    def test_comparison_meets_sample_threshold_without_ranking(self):
        data = HEADER + "".join(row(broker) for broker in ("A", "B") for _ in range(30))
        result = compare_brokers(parse_csv(data), minimum_samples_per_broker=30)
        self.assertTrue(result["comparisons"][0]["comparable"])
        self.assertFalse(result["comparisons"][0]["ranking_permitted"])

    def test_rejects_non_finite_numbers(self):
        with self.assertRaises(ExecutionDataError):
            parse_csv(HEADER + row("A").replace("1.1000", "nan"))

    def test_rejects_duplicate_headers_missing_cells_and_extra_cells(self):
        duplicate = HEADER.replace("broker_id,dataset_id", "broker_id,broker_id")
        with self.assertRaisesRegex(ExecutionDataError, "duplicate columns"):
            parse_csv(duplicate + row("A"))
        with self.assertRaisesRegex(ExecutionDataError, "missing or extra cells"):
            parse_csv(HEADER + "A,dataset-A,2026-12-04T10:00:00Z,EURUSD,raw,London,normal,buy,1.1,1.2,0.1,1.1\n")
        with self.assertRaisesRegex(ExecutionDataError, "missing or extra cells"):
            parse_csv(HEADER + row("A").strip() + ",unexpected\n")

    def test_rejects_boolean_or_non_integer_sample_threshold(self):
        rows = parse_csv(HEADER + row("A") + row("B"))
        for threshold in (True, 1.5, "2", 0):
            with self.assertRaisesRegex(ValueError, "positive integer"):
                compare_brokers(rows, minimum_samples_per_broker=threshold)


if __name__ == "__main__":
    unittest.main()
