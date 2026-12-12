# ASI V4: exploratory bid/ask quote replay for XAUUSD

The direct datafeed returned 503 at the time of this run. The downloaded inputs
are the publicly available [third-party archive mirror](https://github.com/Touhid-HZ/xauusd-tick-data-2025/tree/6d70a6ebb132080b6adaedbc2a1d6f5d2f9771d1/data/tick)
that attributes its quotes to [Dukascopy's historical data](https://www.dukascopy.com/swiss/english/marketwatch/historical/).
These are archived quote data, not our broker's fills or independently attested
origin data. Three immutable gzip hashes are checked by the CLI. The licensed
raw data is not redistributed in this repository.

## Frozen protocol

- XAUUSD only, M5 UTC closed-mid signal bars. Use weekdays May 12–16, 2025
  for exploratory selection, and reserve May 19–23 as a holdout. Warmup from
  10:00 UTC, candidate session 12:00–16:00 UTC. No market-news calendar
  verification. This explicitly permits exploratory historical pattern
  recognition without treating the absence of a calendar as proof of no news.
- Entry at the first qualifying best quote after 250 ms, within five seconds.
  Longs enter at ask and exit at bid; shorts invert those sides. A one-ATR
  stop, a 1.5-ATR target and a 15-minute timeout share the same quote replay
  across the patterns. One simulated position per pattern. Gap rejection
  applies on every scored session; displayed counts of reserved dates
  are parsed counts, not holdout scores.
- Quotes already contain bid/ask spread. Baseline assumes USD 0.03 adverse
  slippage per side and USD 0.04 roundtrip fee; stress assumes 0.15 and 0.08.
  Amounts are for a theoretical one troy ounce, not one MT5 lot. Higher
  estimated cost also suppresses some candidates, so baseline and stress
  are not identical-fill samples. No depth, real orders, out-of-quote
  fills, account capital, margin, news timings or broker conditions are modeled.
- A candidate needs positive net in both cost regimes with at least 10
  completed trades and 3 active days in each. Only one preselected strategy
  can advance to an unused holdout; no fallback or ranking on evaluation.
  This small research floor is not enough to establish real-world edge.

## Reproduce

Download three archives named XAUUSD_2025_w19.csv.gz, XAUUSD_2025_w20.csv.gz
and XAUUSD_2025_w21.csv.gz from the revision linked above, then run:

    python mt5/gold_tick_trial.py --archives XAUUSD_2025_w19.csv.gz XAUUSD_2025_w20.csv.gz XAUUSD_2025_w21.csv.gz --source-commit 6d70a6ebb132080b6adaedbc2a1d6f5d2f9771d1

The trace has no trade or broker integration. Further tests should use a
larger, independently reserved sample, audited news-window coverage, and
broker-specific live-paper costs. This is not MT5 Strategy Tester or an EA.
