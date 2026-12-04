# MGX Financial Advisory Council and Legacy Rationalization

## Purpose
Create a research and governance council for holistic financial planning, investment policy, asset allocation, market research, portfolio construction, risk, implementation and independent suitability review.

This is an internal research blueprint, not a licensed financial adviser, investment manager, broker, custodian, tax adviser or legal service. It must not be marketed as personalized regulated advice until jurisdiction, licensing, client onboarding, fiduciary obligations, disclosures, data protection and professional supervision are resolved.

## 16 specialist advisers
F01 CIO / Chief Investment Strategist; F02 Personal Financial Planner; F03 Strategic Asset Allocation; F04 Global Macro & FX; F05 Rates & Fixed Income; F06 Equity Valuation; F07 Commodities & Precious Metals; F08 Digital Assets & Protocols; F09 Quantitative Portfolio Construction; F10 Portfolio Risk & Capital Preservation; F11 Liquidity, Costs & Implementation; F12 Tax & Regulatory Context; F13 Retirement, Insurance & Liabilities; F14 Independent Fiduciary & Suitability Reviewer; F15 Red-Team Financial Reviewer; F16 Investment Governance & Ethics Officer.

## Decision flow
1. Establish client objectives, horizon, risk tolerance and capacity, liquidity, cash flow, liabilities, experience, constraints and jurisdiction.
2. Build an economic balance sheet and written Investment Policy Statement (IPS).
3. Research allocation alternatives and capital-market assumptions with dated, sourced evidence.
4. Quantify portfolio-level risk, leverage, liquidity, drawdown and downside scenarios.
5. Include all implementation costs: spreads, commission, financing, custody, taxes, slippage, market impact and settlement.
6. Disclose conflicts and compensation; independent suitability reviewer challenges the proposal.
7. Red-team downside and missing evidence.
8. Present alternatives, assumptions, uncertainties and monitoring/rebalancing triggers to the human owner.
9. Human owner decides. No adviser role can approve, custody assets or execute orders.

## Fail-closed statuses
- INSUFFICIENT_CLIENT_CONTEXT: any required client input missing.
- RESEARCH_ONLY: evidence incomplete.
- BLOCKED_CONFLICT_OR_RISK: unresolved conflict or risk issue.
- INDEPENDENT_REVIEW_REQUIRED: evidence exists but independent suitability review has not passed.
- HUMAN_DECISION_REQUIRED: gates pass; still no authority to transact.

## Legacy module inventory at commit 784237e

### Remove from canonical active architecture
- `modules/master_brain/`: overlaps MGX Think Tank/decision registry and has a legacy signal publisher whose model-level `approved` bit is converted to an MT5 bridge approval flag. Replace with MGX evidence dossier and human-authorization boundary; delete module and its tests only after CI references are removed.
- `mt5/Experts/ForexAIHybridScalper.mq5`: legacy EA with opt-in live-order route. Remove from canonical branch after retaining the exact source in Git history; do not include in release artifacts.
- Root `app.py`, `config.py`, `engine.py`, `guards.py`: old unmounted dashboard/scaffold duplicates, not used by canonical MGX EA release. Remove only after confirming no import references.
- `modules/xauusd_phantom/`: single-instrument strategy-specific duplicate of the generic market research/strategy framework; archive or remove from active CI unless its unique rules are formally migrated into strategy research with tests.

### Keep temporarily; do not delete blindly
- `modules/portfolio_risk_guard/`, `risk_behavior_guard/`, `risk_state_store/`: useful risk and persistence primitives, but overlapping with MGX's emerging governance/risk design. Keep quarantined until capability-by-capability migration and parity tests are complete.
- `modules/broker_directory/`: useful catalog but no verified live broker connectivity; compare against MGX broker registry before consolidation.
- `modules/analytics/`, `market_data_quality/`, `data_pipeline/`: retain pending explicit mapping into MGX data quality, performance and evidence pipelines.
- `modules/news_ai/`: retain as an offline news feature scaffold; no live feed.
- `modules/ensemble_ai/`: research-only model scaffold; no validated deployment, no live inference. Keep isolated from execution.
- `modules/smart_exit/`: pure exit planning logic; retain pending parity review against the canonical MT5 EA.
- `modules/ftmo_compliance/`: optional prop-firm-specific constraints; retain as isolated optional module and revalidate official current rules before use.
- `modules/performance_memory/`, `cognitive_cells/`: retain only until their unique data/learning contracts are mapped; no agent runtime is implied.
- `modules/agent_contracts/`: retain as candidate shared contract layer; reconcile with MGX trusted assistant contracts.
- `modules/erp_api/`, `apps/control_center/`, Android scaffolding: not required by the GitHub-only standalone EA; keep outside canonical EA build and decide separately whether the future MGX dashboard/Android deliverable still needs them.

## Removal safety procedure
1. Freeze branch head and record current commit.
2. Search import, test, workflow, documentation and package references.
3. Remove references and tests only for components approved for retirement.
4. Delete the module and its dedicated tests in one reviewable PR commit group.
5. Run full Python CI, all MGX tests, MT5 source validation, package inspection and import checks.
6. Preserve Git history; never delete from main or merge without owner review.
7. Keep Draft PR open until owner approval; no live trading or external deployment.

## Reference principles
- Suitability requires reasonable inquiry into experience, objectives, risk tolerance/capacity and financial constraints, with investments judged in the context of the total portfolio.
- Diligence and reasonable basis require independent, thorough analysis supported by evidence and scrutiny of data sources.
- Effective asset-allocation governance defines decision rights, approval processes, reporting and periodic governance audits.
