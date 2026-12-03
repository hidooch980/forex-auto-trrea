# MGX MetaTrader 5 Expert Advisor — GitHub-only, local terminal

**Deliverable:** `Experts/MGX_Risk_Manager.mq5`, a self-contained MT5 Expert Advisor source. GitHub stores source, documentation and CI source packages. No VPS, web host, domain, remote database, API service or Python server is required for this EA.

## What is included

- EMA crossover with RSI confirmation, using completed candles.
- ATR-based stop-loss and reward/risk take-profit.
- Risk-percent or fixed-lot sizing with symbol tick-value/tick-size and broker volume-step checks.
- Account-wide (same account + Magic Number) daily equity loss lock and peak-equity drawdown lock shared across chart symbols.
- Spread, session, free-margin, per-symbol position cap, account-wide total-position cap and account-wide max-entry-per-day guards.
- Break-even and ATR trailing-stop management.
- Symbol and Magic Number position isolation by default.
- On-chart status, pause/resume new entries and close-current-symbol MGX positions.
- Local terminal Global Variables for day-start equity and peak-equity state.
- Two independent entry permissions default to false.

## Not included / not claimed

- No remote AI, Python signal bridge, live news feed, economic-calendar filter or cloud service.
- No multi-account copier or account-wide multi-symbol portfolio risk aggregation.
- No claim of profitability, institutional order-flow data, or validated strategy edge.
- No guarantee that daily loss/drawdown lock closes existing positions; it blocks new entries. Broker-side SL/TP remains the primary per-position protection.
- No compiled `.ex5` is included until the official MetaEditor compiler has actually run and produced it.

The older `ForexAIHybridScalper.mq5` is a separate local signed-file bridge experiment and is **not required** by the self-contained MGX EA. Do not run both EAs on the same account/symbol unless their magic numbers, risk budgets and behavior have been independently reviewed.

## Install / compile

1. Install MetaTrader 5 from your broker or MetaQuotes.
2. In MT5 select **File → Open Data Folder**.
3. Copy `mt5/Experts/MGX_Risk_Manager.mq5` into `MQL5/Experts/`.
4. Open MetaEditor, open the file and press **F7**.
5. Confirm the compiler reports zero errors. Review any warnings.
6. In MT5 Navigator, refresh Expert Advisors and attach to a demo chart.
7. Keep both `InpStartEnabled=false` and `InpAllowNewEntries=false` during initial testing.
8. Test the Strategy Tester and demo terminal, including rejected orders, symbol suffixes, stops level, spread spikes, daily loss, restart persistence and emergency close.
9. Live entry requires both explicit input permissions, the chart button and MT5 AutoTrading permission. Do not enable it until testing and independent review are complete.

The EA is MQL5/MT5, not MT4/MQL4.

## Local operation model

The EA executes inside the user's own MetaTrader terminal. The terminal must be running and connected for tick-driven management. Protective SL/TP orders are sent to the broker when an entry is accepted; break-even/trailing updates require the terminal to be running. GitHub Actions does not run trades and does not host a trading process.

## Build and verification status

GitHub Actions runs deterministic Python source-contract tests and packages the source ZIP. These checks do **not** compile MQL5. A genuine EX5 build requires MetaEditor and a separate compile log plus Strategy Tester evidence. Until those are supplied, status is **Source Implemented / CI Source Checks**, not **Compiled / Device Tested / Production Verified**.

## Safety and limitations

- No martingale, grid, averaging-down or recovery multiplier.
- New entries disabled by default.
- Position management is limited to the current chart symbol; with default settings it is limited to this EA's Magic Number.
- The daily equity baseline, peak and pause switch are local terminal Global Variables keyed by account and Magic Number; chart instances using the same account+Magic Number share these controls on that terminal. They are not shared across machines or accounts.
- The max trades/day counter is account-wide for the configured Magic Number, across symbols.
- Daily loss and drawdown locks prevent new entries; they do not automatically liquidate existing positions.
- Close button closes positions matching the configured scope on the current chart symbol.
- A restart preserves risk baseline only while terminal Global Variables remain intact.
- Broker fills, commissions, swaps, gaps, slippage and execution policies can differ from backtest assumptions.

Use a demo account first. No EA guarantees returns. This software is a technical tool, not financial advice.

## Completion plan and source audit

See [`../docs/MGX_MT5_PRODUCT_COMPLETION_PLAN.md`](../docs/MGX_MT5_PRODUCT_COMPLETION_PLAN.md) for the full module plan, new feature proposals, release gates and acceptance criteria. See [`../docs/MGX_MT5_TECHNICAL_AUDIT.md`](../docs/MGX_MT5_TECHNICAL_AUDIT.md) for known source-level risks and remediation order. These documents deliberately distinguish design/source/CI status from MetaEditor compile, Strategy Tester, demo and production evidence.
