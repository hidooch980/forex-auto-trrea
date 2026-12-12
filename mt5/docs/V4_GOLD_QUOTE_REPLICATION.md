# ASI MGX XAUUSD quote replay: July 2025 replication

New sample, unchanged M5 detection, quote replay rules, cost cases, session
window, and eligibility floors of the [May run](V4_GOLD_QUOTE_TRIAL.md).
July 7–18, 2025 weekdays are the selection stage. July 21–August 1 weekdays
are reserved only for the single eligible selection leader, if one exists.
Dates were fixed locally before scoring. No independent preregistration is
claimed. The same [pinned archive mirror](https://github.com/Touhid-HZ/xauusd-tick-data-2025/tree/6d70a6ebb132080b6adaedbc2a1d6f5d2f9771d1/data/tick)
attributes quotes to Dukascopy; it is not the user's broker and origin is not
independently verified.

## Reproduce

Download weekly archives w27 through w31 from the pinned revision above.
The CLI checks all five SHA-256 digests and rejects missing or overlapping
coverage. It does not silently omit a gap-invalid session.

    python mt5/gold_quote_replication.py --archives XAUUSD_2025_w27.csv.gz XAUUSD_2025_w28.csv.gz XAUUSD_2025_w29.csv.gz XAUUSD_2025_w30.csv.gz XAUUSD_2025_w31.csv.gz

July selection (USD net per theoretical one troy ounce, not per MT5 lot):

| Pattern | Baseline trades / net | Stress trades / net |
|---|---:|---:|
| Breakout | 11 / +0.794 | 2 / +2.028 |
| Trend pullback | 15 / -26.233 | 2 / -4.714 |
| Range re-entry | 2 / +8.630 | 0 / 0.000 |

No eligible candidate; the holdout was not scored. A smaller stress cohort
comes from the unchanged cost gate, not evidence that higher costs improve
profit. No result validates a deployable EA. News and broker account costs
were not verified. Do not tune a failed model and call the reused sample
a new holdout. Next evidence is broker-specific bid/ask quotes and costs
with audited news timing and a truly reserved evaluation period.
