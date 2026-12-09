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

## Remaining stages before a full live analysis room

1. **OHLC evidence intake:** define and validate candle batches with exact instrument mapping, timeframe, source rights, finality, source/receive timestamps, gap detection and point-in-time cutoffs.
2. **Technical analysis composition:** consume canonical `chart_geometry.py`, `market_structure.py`, candle-pattern and MIEDS outputs. Preserve pivot confirmation time and do not duplicate engines.
3. **News and calendar:** add only a reviewed, rights-cleared user-supplied/offline import path initially; live provider integration is a separate approval and cost decision.
4. **Research dossier:** join market structure, MTF context, GFIMAC evidence, MIEDS candidates, account-risk context and independent vetoes; incomplete or conflicted evidence remains WAIT.
5. **UI expansion:** per-symbol drilldown, timeframe selection, chart rendering from validated OHLC, evidence links and audit history.
6. **Verification:** unit/integration/security tests, exact-head CI, local Windows/MT5 collector validation and owner review. None of these is implied by the initial dashboard source change.

## Acceptance criteria for this first slice

- Page is visible only after existing login and uses the existing role-protected read API.
- Empty journal and unavailable journal produce an explicit unavailable state, never sample prices.
- Stale quotes are never labelled fresh.
- Table values are inserted as text, not executable markup.
- The report's `execution_allowed` must be exactly false; otherwise the UI fails closed.
- The UI displays no invented technical/news/account assessment.
- No order or write API is added.
