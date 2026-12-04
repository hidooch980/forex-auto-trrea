# MGX MetaTrader 5 Expert Advisor — GitHub-only, local terminal

**Product model:** GitHub stores source, documentation, tests and downloadable source artifacts. The Expert Advisor runs locally inside the user's MetaTrader 5 terminal. No VPS, web host, domain, remote database, API service or always-on cloud process is required.

## MGX TITAN read-only FX market collector

- Source: `mt5/Experts/MGX_TITAN_FX_Collector.mq5`
- Local journal importer: `mgx/market_data_ingest.py` (explicitly invoked; not a background daemon).
- It captures the attached chart symbol through `OnTick` and samples selected Market Watch FX symbols on a configurable timer.
- Output: `MQL5/Files/MGX/market_data/quotes.csv`.
- It is read-only and contains no order placement or position-management functions.
- Timer sampling of other symbols can miss intermediate ticks; those records are explicitly labelled `POLL_LATEST`, not a complete tick tape. Attach per-symbol event-driven instances for complete OnTick capture where needed.
- MetaEditor compilation and a local terminal test are still required; CI source-contract checks are not a compile.

## Main deliverable

- EA source: `mt5/Experts/MGX_Risk_Manager.mq5`
- Persian user guide: `mt5/docs/USER_GUIDE_FA.md`
- Source-contract tests: `mt5/tests/test_ea_source.py`
- GitHub Actions source workflow: `.github/workflows/mgx-mt5-ea.yml`
- Local MetaEditor build helper: `mt5/scripts/compile_local.ps1`
- Offline Strategy Arena: `mt5/strategy_arena.py` with deterministic tests and CSV input contract.
- Broker Intelligence foundation: `mgx/brokers.py`; due-diligence output is documented in docs/MGX_BROKER_INTELLIGENCE.md and is not yet consumed by the EA.

## Implemented source features

- EMA crossover + RSI confirmation using completed candles.
- ATR-based SL/TP, risk-percent or fixed-lot sizing, broker volume-step normalization.
- Daily equity loss and peak drawdown guards.
- Same-terminal account + Magic Number shared state across chart symbols: total-position cap, daily entry cap, aggregate open SL risk and projected risk of a new order.
- Spread, session, free-margin and symbol trade-mode filters.
- Tick-size price normalization and stops/freeze-level checks against current quote sides.
- Atomic cross-chart entry mutex, persistent processed-bar timestamp and per-bar request-intent guard.
- Initial risk stored by position identifier for stable R-multiple break-even/trailing calculations.
- Break-even and ATR trailing-stop management.
- Shared pause switch for chart instances using the same account + Magic Number in one terminal.
- Two-click, 10-second confirmation before closing this EA's positions on the current chart symbol.
- Local CSV audit events for order intent/result, deals, risk locks, pause changes and SL modifications.
- Offline Strategy Arena to compare normalized closed-trade CSVs using net expectancy, R multiples, profit factor, drawdown and tail-loss metrics; it is research-only and cannot promote or execute strategies.

## Important boundaries

- New entries are disabled by default using two independent inputs; the shared pause starts closed.
- Account-wide controls apply only inside one MT5 terminal, for one account login and one Magic Number. They exclude manual trades, other Magic Numbers, other terminals/devices and other MT5 installations.
- The aggregate open-risk ceiling is calculated from existing stop-losses and the proposed new order with `OrderCalcProfit`. If a matching-Magic position has no SL or conversion fails, new entries are blocked.
- Daily loss/drawdown lock blocks new entries; it does not automatically liquidate existing positions.
- Persistent per-bar intent and mutex reduce duplicate submissions but do not replace broker reconciliation after an ambiguous response.
- Local Global Variables and CSV logs are not cryptographically immutable or cross-device synchronized.
- The close button acts only on this EA's Magic Number on the current chart symbol.
- No remote AI, news/calendar provider, sentiment feed, external market-data API or cloud signal bridge is connected. Broker Intelligence is a separate research module; it does not connect an account or alter EA execution.
- EMA/RSI/ATR is a transparent baseline, not evidence of a validated edge or profitability.
- No compiled `.ex5` is claimed until MetaEditor actually compiles the exact source.

## Install and compile

1. Install desktop MetaTrader 5 and open **File → Open Data Folder**.
2. Copy `mt5/Experts/MGX_Risk_Manager.mq5` into `MQL5/Experts/`.
3. Open MetaEditor, open the file and press **F7**.
4. Alternatively, from the repository root run:

```powershell
powershell -ExecutionPolicy Bypass -File mt5/scripts/compile_local.ps1 -MetaEditorPath "C:\Path\To\metaeditor64.exe"
```

5. The helper checks the MetaEditor log for zero errors, copies the generated EX5 to `dist/`, and writes a SHA-256 build manifest. Review all compiler warnings and retain the log.
6. In MT5 refresh Navigator and attach the EA to a demo chart.
7. Keep `InpStartEnabled=false` and `InpAllowNewEntries=false` during initial testing.

The PowerShell helper has not been executed in this environment. It requires a local Windows desktop installation of MetaEditor. MT5 mobile cannot compile MQL5 source.

## Offline Strategy Arena

Use the standard-library Python module with a normalized closed-trade CSV (net PnL after commission/swap/fees, initial cash risk and timezone-aware exit timestamp):

```bash
python mt5/strategy_arena.py path/to/closed_trades.csv --starting-equity 10000 --min-sample 30
```

See [Strategy Arena specification](docs/STRATEGY_ARENA.md). Results below the sample threshold are marked insufficient; all results remain research-only.

## Verification status

GitHub Actions runs deterministic Python source-contract tests and packages a source ZIP. This does **not** compile MQL5 or validate broker execution. The EA source-validation workflow passed on commit `a91ae2235727aaf3a057e6e2a83d59740db383e7`, including Strategy Arena unit tests. Project-wide Python checks are tracked separately.

Still required:
- MetaEditor compile with zero errors and reviewed warnings.
- Strategy Tester runs with realistic spread, commission, swap and slippage assumptions.
- Demo tests for netting/hedging, partial fills, ambiguous responses, restarts, disconnections, daily rollover, broker stop/freeze rules and cross-chart concurrency.
- Independent security/risk review.

## Safety rules

- No martingale, grid, averaging-down or recovery multiplier.
- Live trading remains off until every release gate passes and the owner explicitly approves.
- Broker fills, commissions, swaps, gaps, slippage and execution policies can differ from backtest assumptions.
- Use a demo account first. No EA guarantees returns.

See [the product completion plan](../../docs/MGX_MT5_PRODUCT_COMPLETION_PLAN.md), [the technical audit](../../docs/MGX_MT5_TECHNICAL_AUDIT.md), [the release gates](docs/RELEASE_GATES.md) and [the Persian user guide](docs/USER_GUIDE_FA.md).


## Legacy source warning

`Experts/ForexAIHybridScalper.mq5` is a legacy AI-bridge EA and is not the canonical MGX Risk Manager release. It contains an opt-in live-order path and is not included in the MGX source artifact. Do not enable `InpEnableLiveTrading` or use this legacy EA for live trading. The supported source artifact contains only `Experts/MGX_Risk_Manager.mq5` and its matching guide, tests and local compile helper.
