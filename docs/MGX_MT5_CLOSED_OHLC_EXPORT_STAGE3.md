# MGX MT5 closed OHLC export — Stage 3

## Purpose
This stage adds a local, read-only MT5 Expert Advisor that exports explicitly closed OHLC bars, and a strict Python importer that groups bars by symbol/timeframe and feeds the existing technical report builder. It is not a market-data API, hosted service, trading EA, or proof of a live connection.

## Files
- `mt5/Experts/MGX_OHLC_ClosedBar_Exporter.mq5`: local closed-bar exporter.
- `mgx/mt5_ohlc_ingest.py`: strict CSV parser, deduplication and report adapter.
- `mgx/tests/test_mt5_ohlc_ingest.py`: schema, closure, chronology and conflict tests.

## Export behavior
1. The exporter reads only `CopyRates(..., start=1, ...)`; shift 0 (the currently forming candle) is excluded.
2. Default timeframes: M5, M15, M30, H1, H4, D1 and W1. Symbols are limited to Market Watch plus the chart symbol; Forex-only is enabled by default.
3. Output is local to `MQL5/Files/MGX/market_data/closed_ohlc.csv`. No account identity, balance, equity, margin, login, positions or orders are read or transmitted.
4. Tick volume is labelled `BROKER_TICK`; it is not represented as centralized exchange volume.
5. The exporter can append duplicate historical rows after a terminal restart. The importer collapses byte-equivalent logical candles and rejects conflicting duplicates for the same symbol/timeframe/open time.
6. It is a polling exporter, not a tick tape. It runs only while MT5 and the EA are running.

## Critical timestamp configuration
MT5 historical bar timestamps are broker-server wall-clock values. The exporter therefore requires the operator to set `InpServerUtcOffsetSeconds` using the broker's documented server UTC offset for the historical period being exported. The default is zero and must not be assumed correct. If the broker changes offset for daylight-saving time, export separate periods with the correct offset or do not use the resulting UTC alignment. The tool does not guess historical DST transitions. Record the chosen offset and broker documentation with the local evidence. No automatic server-time-to-UTC inference is claimed.

## Local setup
1. Use a Windows MT5 demo terminal; do not attach to a live account for commissioning.
2. Copy `MGX_OHLC_ClosedBar_Exporter.mq5` into `MQL5/Experts/`, open in MetaEditor and compile locally.
3. Review the broker's server-time UTC offset and set `InpServerUtcOffsetSeconds`. Do not leave the default zero unless the broker confirms UTC.
4. Select only intended symbols in Market Watch, attach the exporter, and verify the CSV header, UTC timestamps, symbol/timeframe coverage, and `bar_closed=true`.
5. Stop the exporter before copying/archiving the file. Do not edit rows manually.
6. From the repository root, build a report with Python:
   ```powershell
   python -m mgx.mt5_ohlc_report_cli --csv "C:\PATH\TO\MQL5\Files\MGX\market_data\closed_ohlc.csv" --output "$HOME\.mgx\closed-ohlc-reports.json" --max-age-seconds 7200
   ```
   The command uses current UTC time, writes atomically, and reports each symbol/timeframe group. A group with fewer than five candles, stale data, invalid schema, timestamp conflict or invalid OHLC fails closed.
7. Reports remain research-only: `NO_TRADE`, `execution_allowed=false`.

## Safety and acceptance
- No external network, provider, broker API, cloud runtime, paid service or order operation.
- CSV header is exact-match; unknown columns, invalid source/schema, unclosed bars, malformed timestamps, invalid OHLC, invalid volume semantics and conflicting duplicate candles are rejected.
- Exact duplicate candles are deduplicated.
- Python CI can validate parser/report logic only. It cannot compile MQL5 or prove the broker's UTC offset, MT5 runtime, historical completeness or profitability.
- Still required on the operator's Windows workstation: MetaEditor compile with zero errors, demo-terminal export test, comparison of selected OHLC bars against MT5 chart Data Window, DST/offset verification, and Strategy Tester/out-of-sample review.
