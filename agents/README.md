# MGX specialist-agent role registry

## Status

This document describes logical research roles and their contracts. It does not claim that autonomous agents, LLM workers, human staff, or continuously running services are deployed. The machine-readable source of role definitions is `agents/registry.yaml` (11 roles).

The system is research-only. The deterministic coordinators and independent risk/compliance gates remain authoritative; no agent may place orders, obtain broker credentials, override a veto, or turn missing evidence into a pass.

## Specialist roles

1. **Market Data Sentinel** (`market_data_sentinel`) — validates provider identity, timestamps, quote freshness, OHLC integrity, spread, symbol mapping and feed continuity.
2. **Technical Structure Analyst** (`technical_structure`) — produces descriptive multi-timeframe trend, volatility, momentum, support/resistance and setup-invalidation evidence.
3. **Macro & Calendar Analyst** (`macro_calendar`) — reviews central-bank policy, rates, inflation, employment and event windows; claims require timestamped source evidence.
4. **News & Sentiment Analyst** (`news_sentiment`) — reviews source credibility, duplicate-story clustering, currency mapping, event novelty and sentiment uncertainty. A lexicon baseline is not an NLP model.
5. **Regime & Cross-Asset Analyst** (`regime_cross_asset`) — describes trend/range/volatility regime and cross-asset context; it must not infer unprovided data.
6. **Strategy Research Analyst** (`strategy_research`) — performs hypothesis, feature, leakage and walk-forward research; it cannot approve its own validation.
7. **Execution & Broker Observer** (`execution_observer`) — read-only MT5 terminal and symbol/quote constraints. It has no order-send permission.
8. **Behavior Risk Monitor** (`behavior_risk_monitor`) — evaluates closed-trade history, timing, sizing, loss-streak and signal-age behavior; it does not change policy limits.
9. **FTMO Risk Controller** (`ftmo_risk_controller`) — deterministic, fail-closed account-policy evaluation; unknown or stale rules block clearance. It is not a source of universal prop-firm rules.
10. **Independent Critic** (`independent_critic`) — challenges assumptions, lineage, conflicts and overconfidence; it cannot override hard risk gates.
11. **Master Brain** (`master_brain`) — coordinates and fuses fresh specialist research outputs into an auditable research disposition. It does not run LLMs, fetch market data, issue BUY/SELL instructions, or execute orders.

## Agent output contract

Every agent result must carry `agent_id`, `schema_version`, market `scope`, `as_of` UTC timestamp, `source_ids`, `data_quality`, `confidence` in [0,1], `stance`, `rationale`, `invalidations`, and `limitations`. The contract validator rejects missing provenance, invalid quality and stale/future-dated output. Confidence is not a calibrated probability unless separately validated.

## Permission model

1. Research roles consume only permitted, validated market or external evidence.
2. The critic reads other role outputs and source evidence; it cannot alter them.
3. Behavior and FTMO risk roles evaluate deterministic policy inputs and fail closed.
4. The execution observer is read-only; `order_send: false`.
5. The Master Brain coordinates research records only; `order_send: false`.
6. Any future autonomous runtime requires separately reviewed identity, least-privilege tool permissions, audit evidence, tests, failure handling and human escalation.
7. Live execution remains disabled and is outside this role registry.

See `registry.yaml` for the machine-readable role definitions and `../modules/agent_contracts/contracts.py` for the shared output validator.
