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

## Five-agent council gate

The typed contract lives in `mgx.agent_contracts`; the deterministic council assessment is `assess_specialist_council`. It requires exactly one fresh, provenance-bearing output for each of the five specialist IDs, aligned scope and point-in-time timestamp, and a non-empty Skeptic invalidation review. Missing/invalid/stale output, scope or timestamp mismatch, duplicate/unexpected roles, or opposing bullish/bearish stances returns `NO_TRADE`. A complete, consistent council can only return `WAIT_HUMAN_REVIEW`; it always sets `execution_allowed=false` and `command=null`.

The Control Center exposes `POST /api/mgx/agents/council/assess` for authenticated analysts, traders, and administrators to submit specialist reports for contract validation. This endpoint validates supplied reports; it does not invoke LLM agents, fetch live feeds, or authenticate provider provenance. A fail-closed provider runtime now exists in `mgx/agent_runtime.py`. It invokes only explicitly registered providers, constrains provider source IDs to the supplied evidence context, and forces `NO_TRADE` when any required provider is missing, fails, or returns invalid provenance. No production specialist providers, LLM credentials, live market/news feeds, or autonomous data acquisition are configured by this runtime; those integrations still require separate reviewed implementations and source verification. The endpoint remains research-only and cannot authorize orders.


## Runtime activation audit (2026-12-11)

The registry contains 12 role definitions. This is a role catalogue, not evidence that 12 autonomous agents are deployed.

- The current SpecialistRuntime provider contract executes only the five required research specialists listed above. Providers are dependency-injected; none are configured by default.
- Macro, Regime, Strategy Research, Execution Observer, Behavior Risk, FTMO Risk Controller, and Master Brain remain registry-defined roles with supporting research or deterministic policy components in the wider codebase. They are not represented as independently running LLM providers by the five-specialist runtime.
- The runtime validates its freshness policy and clock before invoking any provider. Invalid policy is rejected before provider side effects; missing/failing providers force NO_TRADE.
- A provider's claimed agent_id and source_ids are schema/context checks, not cryptographic identity or proof that a human or model actually produced the output.
- Provider outputs remain point-in-time research evidence. The deterministic risk/compliance gate retains independent veto authority; no agent has an order API.
- Runtime observability is limited to per-specialist registration/output/failure status and council flags. It is not a continuous heartbeat, deployment monitor, or model trace service.

Activation gates for each role: reviewed provider implementation; explicit read-only tool allowlist; authenticated provider identity; source and timestamp provenance; per-role input/output evaluation set; timeout and retry budget; trace correlation; failure/circuit-breaker tests; and human review where an action could have side effects. Do not mark a role active until these gates are independently verified.
