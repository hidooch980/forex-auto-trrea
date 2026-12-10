# Meta MGX 5 specialist agents

This registry defines evidence-producing roles, not autonomous permission to trade. All specialist outputs are routed through the single MGX Core. The deterministic risk controller and independent risk/compliance veto remain authoritative.

## Five requested specialist roles

- **Watchdog** (market_data_sentinel) — monitors source health, quote/bar freshness, symbol mapping, spread, feed continuity and surveillance anomalies. It reports stale, missing or conflicting data and fails closed.
- **Skeptic** (independent_critic) — independently challenges assumptions, searches for counter-evidence, contradictions, invalidation conditions and overconfidence. It cannot waive missing evidence or override risk vetoes.
- **Chart** (technical_structure) — evaluates multi-timeframe market structure, confirmed pivots, support/resistance, trendlines and chart-geometry evidence. It must respect candle-close confirmation and anti-look-ahead rules.
- **Sentiment** (market_sentiment) — evaluates source-bound sentiment observations and positioning evidence, reports confidence and disagreement, and must not infer sentiment from absent inputs.
- **News** (news_intelligence) — tracks timestamped headlines, publisher/source quality, affected instruments, economic events and event-impact context. It does not claim a live feed unless a provider is connected and verified.

## Other specialist roles

- **Macro & Calendar Analyst** — central-bank policy, rates, inflation, employment and event windows; every claim must cite timestamped evidence.
- **Regime & Cross-Asset Analyst** — trend/range/volatility regime and FX/gold/intermarket context; never infer unprovided data.
- **Strategy Research Analyst** — hypothesis generation, feature review, leakage checks and walk-forward research; cannot approve its own backtest.
- **Execution & Broker Observer** — read-only MT5 terminal, symbol specifications, bid/ask, spread, market state and order constraints. No order-send permission.
- **Risk & FTMO Controller** — independent deterministic policy checks. Missing, stale or contradictory evidence means reject.
- **Master Brain** — fuses fresh specialist outputs, records weights/reasons and emits auditable research dispositions. It does not directly execute orders.

## Agent output contract

Every agent result must carry: agent_id, schema_version, symbol or explicit market scope, as_of UTC timestamp, source_ids, data_quality, confidence in [0,1], stance, rationale, invalidations, and limitations. Unsupported claims are omitted, not guessed.

## Permission and decision model

1. Research agents have read-only market/news/calendar inputs.
2. The Skeptic has read-only access to other agent outputs and source evidence.
3. Risk control is deterministic code, not an LLM judgment.
4. The execution observer is read-only.
5. The five specialist agents cannot submit, modify or close orders.
6. Missing data, stale evidence, unresolved disagreement or incomplete independent review results in WAIT / NO_TRADE.
7. The single MGX Core remains the only coordinator. No second EA or decision core is introduced.

All roles remain research-only. live_execution_enabled=false; execution locks stay disabled.
