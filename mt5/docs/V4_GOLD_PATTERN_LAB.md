# ASI V4: XAUUSD Pattern Lab

Research-only. This is a scanner on completed M5 bars, not a trading EA,
a selection of winning strategies or a backtest on historical ticks.

- Range breakout: earlier compressed range and completed close beyond its boundary.
- Trend pullback: directional displacement, contact with a short historical reference
  averaged from closed bars, and recovery inside the earlier range.
- Range re-entry: weak displacement, a wick outside the earlier range and a completed
  close back inside, near the same edge.

Previous closed bars establish resistance/support, the pullback reference
and an ATR-style volatility reference. The current trigger candle cannot
move those references. An explicit supplied session/news status and cost in
USD per troy ounce gate candidates. Stale data, gaps, non-XAUUSD input,
or unavailable costs suppress or reject outputs. Detection marks an observed
pattern, not a fill, entry price, position, or profitability result.
No statistical ranking is provided. NO_TRADE is an explicit comparator.

## Relation to the referenced educational map

The [original public reference index](https://poursamadi.com/articles/)
introduces SP2L, Pro BTB and MicroMAP as separate methods. The example
image also shows Time Analysis. These are not claimed implementations.
This lab uses its own simple rules while using the idea of separating
structure, the trigger candle, and timing. Exact detector parity requires
formal unambiguous definitions, matched labeled examples and validation.
A range breakout is not automatically SP2L, and a timed gate is not a full
implementation of Time Analysis.

## Produce the local chart

    python mt5/gold_research.py --fixture mt5/fixtures/v4-gold-chart/synthetic.json --html XAUUSD-research.html

The standalone HTML has SVG candlesticks, support/resistance, a
pullback reference and a marked last closed candle. No network calls.
Test separately with verified broker ticks, frozen training/evaluation splits,
actual costs, and separately verified EA sources and strategy exits before
comparing net performance. No VPS requirement or deployment is inferred here.
