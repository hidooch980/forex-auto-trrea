# MGX TITAN — Scalable Intelligence Network & Live FX Data Acquisition

**Status:** Target extension to TITAN v1  
**Operating posture:** Read-only market-data collection; research/simulation/shadow-only  
**Default source:** User's own connected MT5 terminal and its broker feed  
**No paid provider, new hosting, domain or remote service is enabled by this specification.**

## 1. Scale the research network intelligently

The network grows by verified instrument identity and research workload, not by arbitrary fixed agent counts.

### 1.1 Role capacity
- 12 canonical departments.
- 3 role blueprints per department: accountable lead, domain specialist, evidence reviewer.
- 36 reusable agent-role blueprints.
- 11 seats per currency or instrument council.
- 4 debate roles per research run: bull, bear, adversarial critic and independent judge.
- 10 shared councils: global macro, central banks, currency strength, cross-market, liquidity/execution, portfolio risk, broker/counterparty, news/event verification, quant/model validation, cyber/security/audit.

These are role templates and assignments, not 36 deployed AI workers. A role becomes an executing agent only after a model/runtime, tool allowlist, identity, budget, evaluation suite, monitoring and human escalation path are implemented and tested.

### 1.2 Dynamic council generation
The canonical registry is the only source of council scope:
- one currency council per verified currency code in the active instrument universe;
- one instrument council per unique canonical tradable instrument (broker-specific FX pair, metal, index, equity, crypto instrument, etc.);
- shared councils are always available for cross-instrument research;
- instrument identity includes provider/broker, symbol, contract specification, asset class and jurisdiction where relevant;
- no symbol is invented from a currency code combination and no pair is assumed tradable until the selected source confirms it.

The council network is recalculated when the registry changes. Duplicate symbols, aliases and broker suffixes resolve to one canonical instrument identity while retaining the provider-specific symbol mapping. Distinct broker feeds remain distinct observations, not interchangeable prices.

### 1.3 Per-instrument research packet
Every council receives the same frozen point-in-time evidence packet. Its 11 seats cover:
1. chair and research accountability;
2. macro/fundamental/protocol analysis;
3. technical and market structure;
4. quantitative statistics;
5. news and event verification;
6. liquidity and execution;
7. intermarket/currency-strength context;
8. sentiment/positioning with sampling limitations;
9. model and forecast validation;
10. adversarial critic;
11. independent evidence reviewer.

D12 remains outside the council as independent oversight and veto authority. The four debate roles are a separate deliberation step, not additional voting seats. No majority vote can overrule evidence failure or D12.

### 1.4 Agent execution contract
Every future agent must have a unique role ID, scoped task ID, allowed input types, tool allowlist, prohibited actions, cost/time budget, output schema, source citations, evidence references, confidence/uncertainty, reviewer and audit event. Agents cannot:
- fabricate missing data or claim a feed is live when it is stale;
- place orders, withdraw funds, change risk limits or approve themselves;
- access credentials or account functions outside an explicitly authorized adapter;
- mark their own work independently reviewed;
- clear a D12 veto.

The scheduler must use bounded concurrency, deduplicate equivalent work, reuse valid evidence snapshots, cache only within declared freshness windows, cancel stale tasks and quarantine repeated low-quality outputs. Scaling must be measured by useful completed research, calibration, reproducibility and cost—not by the number of agent instances.

## 2. Live FX and currency-pair collection

### 2.1 What “live” means
Every quote must carry:
- canonical instrument ID and exact broker/provider symbol;
- source/provider and account/terminal context where applicable;
- Bid, Ask, Last only when actually supplied, and volume only when source supplies it;
- source tick timestamp in UTC and local receive timestamp in UTC;
- sequence/tick identity where available;
- spread in points and price units, symbol digits and point size;
- feed status, market-session status and freshness classification;
- raw observation reference and validation result.

Do not substitute mid-price for Bid/Ask, do not infer traded volume from tick count, and do not label broker-specific OTC FX quotes as a consolidated global exchange price.

### 2.2 First adapter: local MetaTrader 5 terminal
The first implementation path is a read-only MQL5 collector attached to the user's MT5 terminal:
- discover only symbols visible/selected in Market Watch, or an explicitly configured allowlist;
- identify FX symbols using terminal-provided symbol metadata; do not guess pair names from text alone;
- capture chart-symbol ticks in OnTick and sample other selected symbols using a configurable millisecond timer;
- deduplicate by symbol and source tick time_msc;
- append CSV observations under the terminal's local MQL5/Files directory;
- never call OrderSend, CTrade, position modification, account setting or trade functions;
- expose heartbeat, last-seen timestamp, symbol count, stale count, dropped/unknown status and file-write errors.

**Important sampling limit:** OnTick receives events for the chart symbol. Polling other Market Watch symbols can miss intermediate ticks between timer events. The collector must label those observations as sampled latest quotes, not a complete tick tape. For complete per-symbol tick capture, use one event-driven collector instance per chart/symbol or a separately validated provider stream. MT5 mobile does not run Expert Advisors; a compatible desktop MT5 terminal is required for this adapter.

### 2.3 Ingestion pipeline
`MT5_TERMINAL → LOCAL_CSV → VALIDATOR → CANONICAL_NORMALIZER → PHASE3_JOURNAL → OMNIBRAIN → COUNCILS`

- The terminal collector is a read-only edge adapter.
- A local importer validates the CSV schema, timestamp, symbol mapping, numeric bounds, duplicates and freshness.
- Valid observations become typed `market_data_quote` events in the Phase 3 journal through `mgx/market_data_ingest.py`.
- Invalid observations become `market_data_rejected` events with reason codes when a trustworthy receive timestamp exists; rows without a usable UTC receive timestamp are reported to the caller and not misrepresented as accepted data.
- Import is bounded and checkpointed with idempotent row hashes; it is an explicit local process, not an always-running daemon.
- OMNIBRAIN creates a frozen research snapshot and routes the same snapshot to the relevant councils.
- The control center reports source health and lag; it does not invent a fallback quote.

The importer is an explicit local CLI: `python -m mgx.import_mt5_quotes --csv <collector.csv> --journal <mgx.sqlite> --after-line <checkpoint>`. It prints the next data-row checkpoint; the caller must persist that checkpoint and schedule/invoke the command locally if repeated ingestion is desired. GitHub Actions is not a continuous market-data daemon and should only run tests/builds.


### 2.3.1 Local live quote report refresh

The repository now includes a read-only local reporting path:
`MGX_TITAN_FX_Collector → shared local CSV → mgx.live_report_watch → validated Phase 3 journal → mgx.live_reports → authenticated Control Center /api/mgx/live-report`.

The watcher uses a local checkpoint and waits for a stable CSV file size across polling intervals before importing appended rows. It stops if the CSV shrinks or is rotated unexpectedly. The report shows latest per-symbol Bid/Ask, spread, source/receive time, freshness, and rejected-event counts. It never labels a stale quote as live.

**Strict coverage boundary:** this is a latest-quote status report, not candle history. Trend, support/resistance, chart lines, Fibonacci, order blocks, FVG, volatility-by-timeframe, news impact and account-specific risk remain unavailable or WAIT until their required timestamped data and validated analysis modules are connected. The endpoint always returns `execution_allowed=false` and `trade_signal=NO_TRADE`. The watcher is local, manually started, and not a 24/7 service.

### 2.4 Optional external providers
Provider adapters may be designed behind the same contract, but must remain disabled until the Owner explicitly approves provider, plan, licensing, privacy, credentials and any cost. A provider's “real-time” label does not guarantee every tick or a consolidated FX market.

Examples of documented integration characteristics:
- MetaTrader 5 Python integration can retrieve terminal tick history with `copy_ticks_range`; its timestamps are UTC and the API documents Bid/Ask/Last/volume fields. See [MQL5 copy_ticks_range](https://www.mql5.com/en/docs/python_metatrader5/mt5copyticksrange_py).
- Twelve Data offers WebSocket price streaming; its documentation describes symbol-based subscription credits and plan-dependent access. Its free Basic tier lists 8 trial WebSocket symbols; broader streaming access is plan-dependent. See [WebSocket documentation](https://twelvedata.com/docs/websocket/websocket-getting-started) and [pricing](https://twelvedata.com/pricing).
- OANDA's account pricing stream sends at most four price updates per second per instrument and may omit intermediate prices during rapid movement. It is account/authorization dependent, not a universal consolidated FX feed. See [OANDA pricing stream](https://developer.oanda.com/rest-live-v20/pricing-ep/).

No external provider is connected by this document. Do not create or purchase an API key automatically.

## 3. FX universe and currency intelligence

### 3.1 Universe discovery
- Enumerate broker/terminal symbols and metadata.
- Filter to confirmed FX calculation modes and valid base/profit currencies where exposed.
- Preserve exact broker symbol, suffix, digits, point, tick size, contract size, trading sessions and swap/commission metadata.
- Separate majors, minors, crosses and exotics only after canonical classification.
- Keep metals and CFDs out of the FX-pair universe even if their symbol text resembles a currency pair.
- Refresh the universe on demand and record snapshot time; do not hard-code a supposedly complete list.

### 3.2 Currency strength and FX matrix
Currency strength is a derived statistic, not a directly traded price:
- compute from a declared set of valid pair returns and consistent time windows;
- normalize quote/base direction correctly;
- use only synchronized or explicitly lag-adjusted observations;
- show constituent pairs, weights, missing pairs and coverage ratio;
- publish uncertainty and sensitivity to weights;
- do not infer a missing cross from stale legs without labeling it as synthetic and excluding it from executable quote views.

### 3.3 Pair dossier
Each pair council tracks:
- bid/ask/mid (mid is derived and labelled);
- spread and spread percentile against its own history;
- realized volatility by horizon;
- session/liquidity regime;
- rolling correlation and currency-factor exposure;
- scheduled macro releases and central-bank events;
- technical structure and liquidity zones from confirmed bars;
- execution costs, swaps and broker contract specifics;
- data-quality, staleness and no-trade flags.

## 4. Data quality and freshness policy

Each source has a configured expected update cadence. Freshness is classified as:
- `LIVE`: update observed within source-specific threshold while the instrument is expected to trade;
- `DELAYED`: observation older than live threshold but within the allowed research window;
- `STALE`: beyond research freshness limit;
- `CLOSED`: source confirms market/session closed;
- `DISCONNECTED`: terminal/provider connection unavailable;
- `INVALID`: malformed, crossed, zero/negative or otherwise impossible quote;
- `UNKNOWN`: insufficient evidence to classify.

Do not classify a closed weekend market as a live-feed failure or treat a stale last quote as current. Thresholds must be per instrument/session/source and versioned.

Reject or quarantine:
- Bid/Ask <= 0, Ask < Bid, non-finite numbers;
- timestamps missing, future-dated beyond clock tolerance or out of order;
- unrecognized symbol or unresolved broker suffix;
- duplicate tick IDs or duplicate observation hashes;
- impossible precision/contract metadata;
- spread beyond configured anomaly bounds (flag first; hard reject only under documented policy);
- inconsistent source time and receive time.

Every rejection retains a reason code and raw record reference. Missing volume remains null, not zero.

## 5. Storage, throughput and resource controls

- Store raw observations in rotating local append-only files partitioned by date and source.
- Store validated canonical events in the Phase 3 journal with source and dataset identity.
- Maintain latest-quote cache separately from immutable history; cache entries expire.
- Batch journal writes to bound I/O, but never silently discard records; count and report dropped observations.
- Enforce file-size limits, retention policy, disk-space alarms and export/backup checks.
- Use bounded queues and backpressure; if the consumer lags, mark degraded and stop claiming live coverage.
- No infinite retry loops, unbounded memory buffers or uncontrolled agent fan-out.
- Preserve source licensing terms; local collection does not automatically grant redistribution rights.

## 6. Operational dashboards and alerts

The control center must show:
- selected/recognized FX symbols and canonical pair count;
- source/provider and terminal connection state;
- last source tick and last receive time per symbol;
- LIVE / DELAYED / STALE / CLOSED / DISCONNECTED / INVALID / UNKNOWN counts;
- spread, precision, session and quote anomalies;
- collector heartbeat, file-write status, queue depth, journal lag and dropped-record count;
- currency-council and pair-council assignments;
- agent task queue, completed/failed/expired tasks, evidence completeness and model costs;
- portfolio risk and D12 veto status.

Alerts are informational only by default. No alert may trigger an order.

## 7. Rollout and acceptance

1. **D1 — Registry:** discover real MT5 symbols and validate FX classification.
2. **D2 — Collector:** read-only quote capture; source contract tests and local MetaEditor compile.
3. **D3 — Ingestion:** CSV parser, normalization, quality gates and Phase 3 journal integration.
4. **D4 — Coverage:** verify a representative sample of majors, minors and crosses against terminal Market Watch.
5. **D5 — Council scale:** generate one currency council per verified currency, one instrument council per canonical instrument and ten shared councils; verify unique IDs and workload limits.
6. **D6 — Research:** route identical point-in-time snapshots to the 11-seat council and four-role debate.
7. **D7 — Reliability:** disconnect/reconnect, terminal restart, duplicate ticks, stale feeds, disk full, file lock and recovery tests.
8. **D8 — Shadow pilot:** prospective observation only, no orders; audit data gaps and forecast calibration.

Acceptance requires exact-source evidence, a successful local MetaEditor compile, repeatable collector tests, journal integrity, restart recovery and Owner review. CI source tests alone do not prove MT5 execution or live feed connectivity.

## 8. Current limits and prohibitions

- The existing repository has no proven live market feed connection.
- This extension defines the architecture and first local collector path; it does not create broker credentials, subscribe to paid feeds or claim data is already arriving.
- No VPS, domain, hosted data service or external database is introduced.
- No live orders or account actions are added.
- Broker feed prices are venue/provider-specific, not a global consolidated FX tape.
- GitHub Actions cannot continuously collect market ticks.
- All source, provider, timestamp, licensing and quality limits must remain visible to the user.
