import unittest
from mgx.live_technical_reports import build_live_technical_report

def sample_candles(n=30):
    rows=[]
    for i in range(n):
        base=1.1000+(0.0004 if (i//4)%2 else -0.0004)*(i%4)
        rows.append({"timestamp_utc":f"2026-01-{(i//24)+1:02d}T{i%24:02d}:00:00Z",
            "open":base,"high":base+(0.001 if i%6==2 else 0.0002),
            "low":base-(0.001 if i%6==4 else 0.0002),"close":base+0.0001,
            "volume":100+i,"volume_kind":"BROKER_TICK"})
    return rows

class LiveTechnicalReportTests(unittest.TestCase):
    def build(self, **kwargs):
        args=dict(symbol="EURUSD",timeframe="H1",candles=sample_candles(),
            as_of_utc="2026-01-02T06:00:00Z",max_candle_age_seconds=7200,closed_candles_only=True)
        args.update(kwargs)
        return build_live_technical_report(**args)
    def test_report_is_research_only(self):
        r=self.build()
        self.assertEqual(r["data_quality"],"VALID")
        self.assertEqual(r["trade_signal"],"NO_TRADE")
        self.assertFalse(r["execution_allowed"])
        self.assertFalse(r["is_trade_signal"])
        self.assertIsInstance(r["candlestick_patterns"], list)
        self.assertEqual(r["candlestick_pattern_count"], len(r["candlestick_patterns"]))
        self.assertIsInstance(r["order_block_candidates"], list)
        self.assertEqual(r["order_block_candidate_count"], len(r["order_block_candidates"]))
        self.assertTrue(all(item["is_trade_signal"] is False for item in r["order_block_candidates"]))
        self.assertTrue(all(item["as_of_index"] == r["candle_count"] - 1 for item in r["order_block_candidates"]))
    def test_stale_data_waits(self):
        r=self.build(max_candle_age_seconds=60)
        self.assertEqual(r["analysis_state"],"WAIT_STALE_OHLC")
    def test_unclosed_candles_rejected(self):
        with self.assertRaisesRegex(ValueError,"closed_candles_only_must_be_true"):
            self.build(closed_candles_only=False)
    def test_future_candle_rejected(self):
        with self.assertRaisesRegex(ValueError,"last_candle_is_in_future"):
            self.build(as_of_utc="2026-01-01T01:00:00Z")
    def test_unknown_fields_rejected(self):
        rows=sample_candles(); rows[0]["account_balance"]=1000
        with self.assertRaisesRegex(ValueError,"unsupported_fields"):
            self.build(candles=rows)
    def test_bool_and_nonfinite_prices_rejected(self):
        for value in (True,float("nan"),float("inf")):
            rows=sample_candles(); rows[0]["open"]=value
            with self.assertRaisesRegex(ValueError,"open_must_be_finite_number"):
                self.build(candles=rows)
    def test_invalid_ohlc_rejected(self):
        rows=sample_candles(); rows[0]["high"]=rows[0]["low"]-0.01
        with self.assertRaises(ValueError): self.build(candles=rows)
    def test_duplicate_timestamp_rejected(self):
        rows=sample_candles(); rows[-1]["timestamp_utc"]=rows[-2]["timestamp_utc"]
        with self.assertRaises(ValueError): self.build(candles=rows)
    def test_naive_timestamp_rejected(self):
        rows=sample_candles(); rows[-1]["timestamp_utc"]="2026-01-02T05:00:00"
        with self.assertRaisesRegex(ValueError,"timezone_aware"): self.build(candles=rows)

if __name__=="__main__": unittest.main()
