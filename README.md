# MGX Forex / Crypto Research and MetaTrader 5 EA

**Operating model: GitHub-only project repository + local MetaTrader terminal.**

This repository is for source control, documentation, deterministic tests and downloadable source artifacts. It does not require or include a hosted web application, VPS, domain, remote database, cloud trading runtime or paid data API for the standalone MT5 Expert Advisor.

## Main deliverable: standalone MT5 EA

- Source: `mt5/Experts/MGX_Risk_Manager.mq5`
- Guide: `mt5/README.md`
- Source safety tests: `mt5/tests/test_ea_source.py`
- Offline Strategy Arena: `mt5/strategy_arena.py` and `mt5/docs/STRATEGY_ARENA.md`
- Broker Intelligence: `mgx/brokers.py` and `docs/MGX_BROKER_INTELLIGENCE.md`
- Local MetaEditor build helper: `mt5/scripts/compile_local.ps1`
- GitHub Actions: `.github/workflows/mgx-mt5-ea.yml`

The EA contains a transparent EMA/RSI baseline signal, ATR stop/target, risk-based sizing, same-terminal account+Magic risk aggregation, per-bar duplicate guard, cross-chart mutex, local CSV audit, break-even/trailing management and timed close confirmation. New entries are disabled by default. An offline Strategy Arena compares normalized closed-trade CSVs for research only; it cannot promote or execute strategies. MGX Broker Intelligence evaluates supplied broker/legal-entity evidence, flags hard stops and defines a disabled future MT5 handoff; it has not assessed real brokers or connected accounts.

**Important:** GitHub stores and packages the code; it does not run MetaTrader trades. The EA runs locally inside the user's MT5 terminal. MetaEditor is required to compile the `.mq5` source into an `.ex5` binary. CI source tests are not a MetaEditor compile and are not proof of trading performance.

## Repository areas

- `mt5/`: standalone local MT5 Expert Advisor.
- `mgx/`: provider-neutral asset registry, governance, research intelligence, 16-role financial advisory council foundations and the 16-seat pre-trade decision council.
- `docs/`: architecture, remediation and governance specifications.
- `modules/` and `apps/`: retained legacy/research components under rationalization; isolated from the standalone EA release and not a hosted production service. Retired the legacy Master Brain, its live-capable EA bridge and duplicate root starter dashboard from the active branch.

## GitHub-only workflow

1. Develop and review source in GitHub branches and pull requests.
2. Run GitHub Actions source-contract tests.
3. Download the source ZIP artifact from a successful Actions run.
4. Compile locally with MetaEditor.
5. Validate in MT5 Strategy Tester and on a demo account.
6. Keep compiled EX5 and demo test evidence versioned or attached to a release only after verifying the exact artifact and build.

## Explicit non-goals

- No VPS, domain, hosted API, remote database or always-on web dashboard is required for the standalone EA.
- No external market/news provider is connected by this EA.
- No invented broker symbols, prices, fills, trader records or performance results.
- No live trading enabled by default.
- No claim of production readiness until compiler, Strategy Tester, demo-account, restart and independent risk/security tests pass.

See `mt5/README.md` for install instructions and the exact implementation boundaries.

## MGX organizational architecture

- [MGX Master Organizational Architecture](docs/MGX_MASTER_ORGANIZATIONAL_ARCHITECTURE.md): canonical four-division command structure, 12-department ownership, independent risk/audit office, shared services, market halls, councils and structural acceptance gates.

## Completion and audit documents

- [MGX MT5 Product Completion Plan](docs/MGX_MT5_PRODUCT_COMPLETION_PLAN.md): module scope, recommended P0/P1/P2 work, release gates and acceptance criteria.
- [MGX MT5 Technical Audit](docs/MGX_MT5_TECHNICAL_AUDIT.md): source-level findings and blockers; not a compile or runtime certification.
- [MGX Broker Intelligence](docs/MGX_BROKER_INTELLIGENCE.md): due-diligence rubric, evidence hierarchy, hard stops and future EA integration contract.


## MGX Financial Market Ecosystem v2

- [Target architecture](docs/MGX_FINANCIAL_MARKET_ECOSYSTEM_V2.md): seven institutions, twelve target market halls, twenty cross-cutting control capabilities and research/simulation-only lifecycle.

## MGX Pre-Trade Financial Decision Council

`mgx/pre_trade_council.py` implements a deterministic, evidence-bound decision workflow for each candidate trade. It requires sixteen distinct specialist opinions, point-in-time sources, disclosed conflicts, a separate independent risk review and at least 12/16 aligned votes with minimum supporting confidence. The four outcomes are READY_FOR_HUMAN_REVIEW, WAIT, NO_TRADE and BLOCKED_BY_RISK. A risk veto cannot be overruled.

Every result keeps `human_approval_required=true` and `execution_allowed=false`. The module is research-only: it does not instantiate sixteen live agents, fetch market/news data, authenticate real identities, persist an immutable ledger, connect to a broker or place orders. The Brier helper supports evaluation of pre-registered forecasts; it is not proof of profitability. See [the council specification](docs/MGX_PRE_TRADE_FINANCIAL_DECISION_COUNCIL_V1.md).

Run the dedicated tests with:

```bash
python -m unittest mgx.tests.test_pre_trade_council -v
```
