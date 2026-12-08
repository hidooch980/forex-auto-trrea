import unittest
from mgx.chart_geometry import GeometryCandle, GeometryError
from mgx.candlestick_patterns import detect_candlestick_patterns


def bars(spec):
    rows=[]
    for i,(o,h,l,c) in enumerate(spec):
        rows.append(GeometryCandle(f"2026-01-01T{i:02d}:00:00Z",o,h,l,c))
    # Add neutral valid bars when a focused pattern uses fewer than five candles.
    while len(rows)<5:
        i=len(rows)
        rows.append(GeometryCandle(f"2026-01-01T{i:02d}:00:00Z",10,10.4,9.6,10.05))
    return tuple(rows)


class CandlePatternTests(unittest.TestCase):
    def names(self, rows):
        return {x["pattern"] for x in detect_candlestick_patterns(rows)}

    def test_doji_and_dragonfly(self):
        rows=bars([(10,11,9,10),(10,10.1,8.9,10.01),(10,10.4,9.6,10.1),(10,10.4,9.6,10.1),(10,10.4,9.6,10.1)])
        self.assertIn("DRAGONFLY_DOJI",self.names(rows))

    def test_bullish_engulfing(self):
        rows=bars([(10,10.4,9.6,10.2),(10,10.2,9.4,9.6),(9.5,10.5,9.4,10.4),(10,10.4,9.6,10.1),(10,10.4,9.6,10.1)])
        self.assertIn("BULLISH_ENGULFING",self.names(rows))

    def test_bearish_engulfing(self):
        rows=bars([(10,10.4,9.6,10.2),(10,10.5,9.7,10.4),(10.5,10.6,9.5,9.6),(10,10.4,9.6,10.1),(10,10.4,9.6,10.1)])
        self.assertIn("BEARISH_ENGULFING",self.names(rows))

    def test_harami(self):
        rows=bars([(10,10.4,9.6,10.2),(10.5,10.6,9.3,9.4),(9.8,10.1,9.7,9.9),(10,10.4,9.6,10.1),(10,10.4,9.6,10.1)])
        self.assertIn("HARAMI",self.names(rows))

    def test_morning_star(self):
        rows=bars([(10,10.1,9.4,9.5),(9.5,9.7,9.3,9.55),(9.6,10.5,9.5,10.4),(10,10.4,9.6,10.1),(10,10.4,9.6,10.1)])
        self.assertIn("MORNING_STAR",self.names(rows))

    def test_evening_star(self):
        rows=bars([(9.5,10.5,9.4,10.4),(10.4,10.6,10.2,10.45),(10.3,10.4,9.5,9.6),(10,10.4,9.6,10.1),(10,10.4,9.6,10.1)])
        self.assertIn("EVENING_STAR",self.names(rows))

    def test_future_bars_are_not_used(self):
        rows=bars([(10,10.4,9.6,10.1)]*5)
        result=detect_candlestick_patterns(rows,as_of_index=3)
        self.assertTrue(all(x["end_index"]<=3 for x in result))

    def test_bad_cutoff_and_parameters_rejected(self):
        rows=bars([(10,10.4,9.6,10.1)]*5)
        with self.assertRaises(GeometryError): detect_candlestick_patterns(rows,as_of_index=99)
        with self.assertRaises(GeometryError): detect_candlestick_patterns(rows,doji_body_max=float("nan"))

    def test_no_pattern_is_trade_signal(self):
        rows=bars([(10,10.4,9.6,10.1)]*5)
        self.assertTrue(all(x["is_trade_signal"] is False for x in detect_candlestick_patterns(rows)))


if __name__=="__main__": unittest.main()
