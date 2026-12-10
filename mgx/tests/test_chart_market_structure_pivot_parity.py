from __future__ import annotations

import unittest

from mgx.chart_geometry import GeometryCandle, confirmed_pivots as geometry_pivots
from mgx.market_structure import Candle, confirmed_pivots as structure_pivots


def _paired_candles(count: int) -> tuple[list[Candle], list[GeometryCandle]]:
    structure_rows = []
    geometry_rows = []
    for index in range(count):
        # Deterministic non-monotonic prices with unique local extrema.
        center = 100.0 + ((index * 7) % 13) * 0.37 + ((index * 3) % 5) * 0.11
        open_price = center - (0.13 if index % 2 else 0.07)
        close_price = center + (0.09 if index % 3 else 0.17)
        high = max(open_price, close_price) + 0.31 + (index % 4) * 0.03
        low = min(open_price, close_price) - 0.29 - (index % 3) * 0.02
        timestamp = f"2026-01-{1 + index // 24:02d}T{index % 24:02d}:00:00Z"
        structure_rows.append(Candle(timestamp, open_price, high, low, close_price, 100.0 + index))
        geometry_rows.append(
            GeometryCandle(timestamp, open_price, high, low, close_price, 100.0 + index, "TICK")
        )
    return structure_rows, geometry_rows


class ChartMarketStructurePivotParityTests(unittest.TestCase):
    def test_pivot_algorithms_remain_equivalent_for_supported_windows_and_prefixes(self):
        for count in (8, 13, 29):
            structure_rows, geometry_rows = _paired_candles(count)
            for left, right in ((1, 1), (2, 2), (3, 1), (1, 3)):
                for cutoff in range(max(5, left + right + 1), count + 1):
                    with self.subTest(count=count, left=left, right=right, cutoff=cutoff):
                        structure = structure_pivots(
                            structure_rows[:cutoff], left=left, right=right
                        )
                        geometry = geometry_pivots(
                            geometry_rows[:cutoff], left=left, right=right
                        )
                        structure_signature = tuple(
                            (item.kind.upper(), item.index, item.confirmed_index, item.price)
                            for item in structure
                        )
                        geometry_signature = tuple(
                            (item.kind, item.index, item.confirmed_index, item.price)
                            for item in geometry
                        )
                        self.assertEqual(structure_signature, geometry_signature)

    def test_pivot_algorithms_agree_on_tied_extrema_exclusion(self):
        timestamps = [f"2026-02-01T{hour:02d}:00:00Z" for hour in range(8)]
        highs = (10.0, 11.0, 15.0, 12.0, 15.0, 11.0, 10.0, 9.0)
        lows = (8.0, 7.0, 5.0, 7.0, 5.0, 8.0, 9.0, 10.0)
        structure_rows = [
            Candle(ts, (hi + lo) / 2, hi, lo, (hi + lo) / 2, 100.0)
            for ts, hi, lo in zip(timestamps, highs, lows)
        ]
        geometry_rows = [
            GeometryCandle(row.timestamp_utc, row.open, row.high, row.low, row.close, row.volume, "TICK")
            for row in structure_rows
        ]
        structure = structure_pivots(structure_rows, left=1, right=1)
        geometry = geometry_pivots(geometry_rows, left=1, right=1)
        self.assertEqual(
            tuple((x.kind.upper(), x.index, x.confirmed_index, x.price) for x in structure),
            tuple((x.kind, x.index, x.confirmed_index, x.price) for x in geometry),
        )
        self.assertFalse(any(x.index in (2, 4) for x in structure if x.kind == "high"))
        self.assertFalse(any(x.index in (2, 4) for x in structure if x.kind == "low"))


if __name__ == "__main__":
    unittest.main()
