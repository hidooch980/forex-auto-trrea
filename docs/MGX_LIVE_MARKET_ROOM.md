# MGX Live Market Room — first vertical slice

**Status:** source implementation candidate; exact-head CI pending.  
**Scope:** authenticated, local, read-only Control Center page backed by the existing Phase 3 MT5 quote journal.  
**Execution:** permanently denied in this feature.

## User-facing capability

The Control Center adds a separate **تالار تحلیل لحظه‌ای** page. It reads the existing `GET /api/mgx/live-report` endpoint and displays:

- symbols actually present in the local quote journal;
- broker-server label and source;
- Bid, Ask, spread and quote age;
- FRESH / STALE classification and last report generation time;
- rejected/invalid event count;
- explicit current analysis boundaries for trend, chart geometry, news and account risk;
- `NO_TRADE` when the report has no independent validated trade decision.

The page has a manual refresh action. It does not create another collector, provider client, polling daemon, market-data store or order route. It uses DOM `textContent` for journal-derived values rather than injecting HTML.

## Data contract and trust boundaries

- Source of truth: local, hash-verified MGX Phase 3 journal.
- Existing report freshness default: 30 seconds; the UI labels this threshold.
- Quotes are grouped by the existing report's broker-server/symbol identity.
- A fresh quote is not a complete tick tape, OHLC history, consolidated FX price, market direction or execution-quality guarantee.
- The collector's sampled `POLL_LATEST` mode can miss intermediate ticks.
- The page does not infer a trend, support/resistance, chart line, candle pattern, order block, FVG, liquidity sweep, news impact, sentiment or account risk from a quote snapshot.
- News remains unavailable unless a verified provider is connected under a separately reviewed data-rights contract.
- No price, symbol, news item, technical level, risk metric or signal is generated when its source evidence is absent.
- All roles use the existing authenticated read boundary for `/api/mgx/live-report`; the page itself adds no write endpoint.

## Explicit non-authorizations

- `execution_allowed=false`; displayed signal remains `NO_TRADE`.
- No BUY/SELL order, broker adapter, MT5 order bridge, account write, risk override or live-trading toggle is added.
- No paid API, hosted runtime, VPS, external database, remote telemetry or new recurring cost is introduced.
- GitHub Actions validates source/tests only; it is not a local MT5 terminal or live-market test.

## Closed-OHLC evidence integration (second vertical slice)

The room now has a separate authenticated read-only endpoint, `GET /api/mgx/ohlc-report`, which reads the JSON report emitted by the existing local `mgx.mt5_ohlc_live_watch` process. It does not read the CSV, start the watcher, or add a scheduler.

- Configure `MGX_OHLC_REPORT_PATH` for the local Control Center process. Default: `~/.mgx/live-closed-ohlc-analysis.json`. In PowerShell, set the same value in the terminal used to start the Control Center:
  ```powershell
  $env:MGX_OHLC_REPORT_PATH = "$HOME\.mgx\live-closed-ohlc-analysis.json"
  ```
- Start the existing watcher manually on the same workstation as MT5 and the Control Center. In its terminal, use the matching `--output` path:
  ```powershell
  python -m mgx.mt5_ohlc_live_watch --csv "C:\PATH\TO\MQL5\Files\MGX\market_data\closed_ohlc_v2.csv" --output "$HOME\.mgx\live-closed-ohlc-analysis.json" --poll-seconds 5 --max-age-seconds 7200
  ```
- The watcher must remain running for refreshes. Stopping it leaves the last report on disk; the API labels it stale after the configured age threshold.
- The API rejects missing, symlinked, oversized, malformed, future-dated, unrecognized, or execution-authorized reports. It requires exact `execution_allowed=false`, `trade_signal=NO_TRADE`, and the operator-asserted identity label.
- The watcher records the source CSV snapshot byte count and SHA-256 in its report; the API validates their shape and bounds. This is a local provenance assertion, not a broker signature or proof that the report file itself is unmodified.
- Only a bounded, allowlisted set of report fields is returned. Raw candle arrays are not exposed by this endpoint.
- Quality groups distinguish `VALID`, `STALE`, `GAP_CANDIDATE`, and `CONFLICTED`. Gap candidates are not silently counted as valid. They may reflect normal sessions, weekends or holidays and require review.
- Reports generated before the watcher snapshot-hash metadata was added are rejected by the new endpoint; restart the updated watcher to produce a fresh report.
- The UI displays counts of trendline, support/resistance, and Order Block candidates. Order Blocks come from the existing `market_structure.py` confirmed-swing-break research detector; candidate lifecycle is bounded to the latest closed-candle cutoff. These are not confirmed market direction or trading signals.
- The watcher also composes the existing `mtf_candle_context.py` output. The API validates per-timeframe counts, data-quality states, broker/terminal isolation and research-only flags before returning a minimal MTF summary. The UI labels this strictly as candle-pattern context; it is not trend confluence, a probability, or a trading signal.

## Remaining stages before a full live analysis room

1. **Local commissioning:** MetaEditor compile of the exporter, Windows MT5 demo-terminal export, comparison of selected bars with the MT5 Data Window, and independent UTC/DST offset verification.
2. **Market-structure expansion:** BOS/CHoCH/MSS taxonomy, liquidity sweeps and FVG remain separate unimplemented research capabilities; the currently connected Order Block detector is only a confirmed-swing-break candidate model.
3. **Per-symbol research dossier:** connect GFIMAC and MIEDS evidence with explicit provenance and counter-evidence; conflicts remain WAIT. MTF candle-pattern context is now displayed, but it does not constitute a full research dossier.
4. **Chart rendering and drilldown:** render only validated OHLC bars and timestamped candidate geometry; add evidence links and audit history.
5. **News and calendar:** rights-cleared offline import first; any live provider is a separate cost/data-rights decision.
6. **Verification:** endpoint, watcher, dashboard, security and exact-head CI; local Windows/MT5 tests remain operator-side and are not implied by CI.

## Acceptance criteria for this first slice

- Page is visible only after existing login and uses the existing role-protected read API.
- Empty journal and unavailable journal produce an explicit unavailable state, never sample prices.
- Stale quotes are never labelled fresh.
- Table values are inserted as text, not executable markup.
- The report's `execution_allowed` must be exactly false; otherwise the UI fails closed.
- The UI displays no invented technical/news/account assessment.
- No order or write API is added.

## Configuration and runtime boundary

`MGX_OHLC_REPORT_PATH` is read at Control Center process startup. Point it at the exact same local JSON path passed to the watcher's `--output` argument. The watcher is an operator-started foreground process; no service, task scheduler, cloud worker, network feed or recurring job is installed. The OHLC endpoint is read-only and has no access to account balances, positions or orders.
