# MGX MT5 closed OHLC export — Stage 3 (schema v2)

## Purpose
This local, read-only MT5 Expert Advisor exports explicitly closed OHLC bars. The strict Python importer accepts only schema v2, partitions by operator-labelled broker server and terminal instance, and feeds the existing research report builder. This is not a market-data API, hosted service, trading EA, or proof of authenticated broker identity.

## Files
- `mt5/Experts/MGX_OHLC_ClosedBar_Exporter.mq5`: local schema-v2 closed-bar exporter.
- `mgx/mt5_ohlc_ingest.py`: strict v2 CSV parser, legacy quarantine, deduplication, historical interval-gap candidate audit and research report adapter.
- `mgx/tests/test_mt5_ohlc_ingest.py`: schema, identity isolation, legacy quarantine, offset evidence, closure, conflict, stale-data and gap-candidate tests.

## Exact schema v2
```csv
schema_version,source,broker_server_id,terminal_instance_id,symbol,timeframe,bar_open_utc,server_utc_offset_seconds,offset_evidence_ref,offset_verified_at_utc,offset_valid_from_utc,offset_valid_until_utc,open,high,low,close,tick_volume,volume_kind,bar_closed,captured_at_utc
```
- `schema_version=2`, `source=MT5_TERMINAL`, `bar_closed=true`, `volume_kind=BROKER_TICK`.
- `broker_server_id` and `terminal_instance_id` are operator-supplied stable labels. They are **not cryptographically authenticated** and do not prove which legal broker entity or account supplied the bars.
- No account login, account number, balance, equity, margin, positions or orders are exported.
- Offset evidence is operator supplied: evidence reference, verification timestamp, and UTC validity interval. Every exported bar must fall within the half-open UTC interval `[valid_from, valid_until)`: the start is inclusive and the end is exclusive. One exporter instance uses one fixed offset; when the broker changes offset (e.g. DST), stop and export using a separately verified offset configuration/file. Never combine periods with different offsets under one false offset assertion.
- The parser groups by `(broker_server_id, terminal_instance_id, symbol, timeframe)`; distinct broker/terminal labels are never combined.
- Reports explicitly carry `identity_status=OPERATOR_ASSERTED_UNVERIFIED`, `NO_TRADE` and `execution_allowed=false`.

## Legacy v1 handling
The old 14-column v1 header has no broker or terminal identity. The v2 importer raises `ohlc_schema_v1_legacy_unverified_quarantined` for it. It does not infer identity from symbol, filename, machine, or operator memory. Preserve legacy files unchanged; only a separate documented evidence review can determine whether a file can be re-exported from its original MT5 source. Do not relabel old rows as v2.

## Export behavior
1. The exporter reads only `CopyRates(..., start=1, ...)`; shift 0 (the currently forming candle) is excluded.
2. Default timeframes: M5, M15, M30, H1, H4, D1 and W1. Symbols are limited to Market Watch plus the chart symbol; Forex-only is enabled by default.
3. Output is local to `MQL5/Files/MGX/market_data/closed_ohlc_v2.csv`. No network or account fields are read or transmitted.
4. Tick volume is broker tick activity, not centralized spot-FX volume or exchange traded volume.
5. The exporter may repeat history after a terminal restart. The importer collapses duplicate logical candles and rejects conflicting duplicates for the same broker/terminal/symbol/timeframe/bar.
6. It is a polling exporter, not a tick tape. It runs only while MT5 and the EA are running.

## Local commissioning
1. Use a Windows MT5 demo terminal; do not attach to a live account for commissioning.
2. Copy the EA into `MQL5/Experts/`, open in MetaEditor and compile locally.
3. Enter a stable broker-server label and a unique terminal-instance label. Treat these as operator assertions; record how they were checked.
4. Obtain the server UTC offset from broker documentation for the exact historical interval. Enter the offset, evidence reference, verification time, and UTC validity bounds. Do not leave placeholder values or guess zero.
5. Select intended symbols, attach the exporter, and inspect header, timestamps, offset validity, and `bar_closed=true`.
6. Stop the exporter before copying/archiving the file. Do not edit rows manually.
7. From the repository root, run:
   ```powershell
   python -m mgx.mt5_ohlc_report_cli --csv "C:\PATH\TO\MQL5\Files\MGX\market_data\closed_ohlc_v2.csv" --output "$HOME\.mgx\closed-ohlc-reports.json" --max-age-seconds 7200
   ```
   The CLI emits a separate report per broker/terminal/symbol/timeframe group. Review each report's `data_quality`, `quality_audit.gap_candidates`, and `analysis_state`; do not treat a gap candidate as a confirmed missing market candle.
8. Compare selected bars against MT5 chart Data Window and verify offset/DST evidence independently.

## Safety and acceptance
- No external network, provider, broker API, cloud runtime, paid service or order operation.
- Schema is exact-match; v1 is quarantined; missing identity/evidence, invalid UTC fields, bars outside offset validity, unclosed bars, malformed OHLC, invalid volume semantics and conflicting duplicate candles fail closed.
- Historical interval gaps are reported as `GAP_CANDIDATE`, not definitive gaps: session closures, weekends, holidays and broker maintenance are not inferred. Across all symbols and timeframes belonging to one broker/terminal identity, overlapping offset-evidence validity windows that assert different UTC offsets are rejected. Adjacent windows may meet exactly at the exclusive end / inclusive start boundary; a bar timestamp exactly at the old window's end is rejected and may belong to the new window. Stale data is `STALE`; a last bar later than the report time fails closed as `FUTURE`. Conflicting duplicates are `CONFLICTED` in the audit summary; malformed inputs are `INVALID`.
- No interpolation, forward-fill, synthetic candle generation or automatic repair is performed. Leading/trailing missing coverage cannot be inferred unless an operator supplies an expected coverage interval.
- Python CI validates parser/report logic only. It cannot compile MQL5 or prove the broker's identity, UTC offset, MT5 runtime, historical completeness or profitability.
- Still required on the operator's Windows workstation: MetaEditor compile with zero errors, demo-terminal export test, comparison of selected OHLC bars against MT5 chart Data Window, DST/offset verification, and Strategy Tester/out-of-sample review.
