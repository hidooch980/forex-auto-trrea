import unittest
from mgx.market_structure import Candle, MarketStructureError
from mgx.analysis_units import (
    volatility_unit, regime_unit, volume_unit, liquidity_sweep_unit,
    structure_unit, multi_timeframe_unit, run_analysis_suite,
)

def rows(n=30, drift=1.0, last_high=None, last_low=None, volumes=None):
    out=[]
    for i in range(n):
        close=100+i*drift*0.1
        high=close+1
        low=close-1
        op=close-0.1
        if i==n-1 and last_high is not None: high=last_high
        if i==n-1 and last_low is not None: low=last_low
        vol=volumes[i] if volumes else 100+i
        out.append(Candle(f"2026-01-01T00:{i:02d}:00Z",op,high,low,close,vol))
    return out

class AnalysisUnitTests(unittest.TestCase):
    def test_volatility_returns_atr_metrics(self):
        result=volatility_unit(rows(),period=10)
        self.assertEqual(result.unit,"volatility")
        self.assertGreater(result.metrics["atr"],0)

    def test_regime_efficiency_is_bounded(self):
        result=regime_unit(rows(),period=10)
        self.assertGreaterEqual(result.metrics["efficiency_ratio"],0)
        self.assertLessEqual(result.metrics["efficiency_ratio"],1)

    def test_volume_zero_baseline_is_not_divided(self):
        data=rows(8,volumes=[0]*8)
        result=volume_unit(data,baseline=5)
        self.assertIsNone(result.metrics["relative_volume"])
        self.assertEqual(result.status,"insufficient_baseline")

    def test_liquidity_sweep_detected_as_candidate(self):
        data=rows(10)
        last=data[-1]
        data[-1]=Candle(last.timestamp_utc,last.open,110,last.low,last.close,last.volume)
        result=liquidity_sweep_unit(data,lookback=5)
        self.assertTrue(result.metrics["swept_high"])
        self.assertEqual(result.status,"candidate")

    def test_structure_unit_is_not_trade_signal(self):
        result=structure_unit(rows())
        self.assertIn(result.status,{"break_candidate","no_new_break","insufficient_structure"})
        self.assertFalse(hasattr(result,"signal"))

    def test_mtf_requires_multiple_timeframes(self):
        with self.assertRaises(MarketStructureError):
            multi_timeframe_unit({"H1":rows()},period=5)

    def test_mtf_reports_conflict(self):
        result=multi_timeframe_unit({"H1":rows(drift=1),"H4":rows(drift=-1)},period=10)
        self.assertEqual(result.status,"conflicted")

    def test_analysis_parameters_must_be_integers(self):
        with self.assertRaises(MarketStructureError):
            volatility_unit(rows(), period=2.5)
        with self.assertRaises(MarketStructureError):
            regime_unit(rows(), period=True)
        with self.assertRaises(MarketStructureError):
            volume_unit(rows(), baseline=2.5)

    def test_suite_returns_independent_units(self):
        result=run_analysis_suite(rows(30),period=10,volume_baseline=10,liquidity_lookback=10)
        self.assertEqual(len(result),5)
        self.assertEqual(len({x.unit for x in result}),5)

if __name__=="__main__": unittest.main()
