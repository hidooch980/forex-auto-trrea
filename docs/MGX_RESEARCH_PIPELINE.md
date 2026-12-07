# MGX Integrated Research Pipeline

**Version:** MGX-RESEARCH-PIPELINE-1.0  
**Status:** Source implementation with CI verification pending on this branch  
**Scope:** MIEDS candidate discovery → GFIMAC evidence result → canonical financial research gate → human-review disposition.

## Purpose

This layer closes a software integration gap between MIEDS opportunity discovery and the existing 16-engine financial research gate. It composes existing owners; it does not duplicate market data, risk, account, broker, strategy or execution logic.

## Canonical flow

1. `MGXIntegratedStore.evaluate_research_pipeline()` runs MIEDS through the store-managed source-health snapshot. Callers cannot inject or override that health map.
2. Only MIEDS items already classified `CANDIDATE_FOR_HUMAN_REVIEW` are sent to the financial research gate.
3. Each candidate must have a typed GFIMAC `FusionResult` and typed `ResearchPacket`.
4. The GFIMAC result must be exactly `VALID`, contain accepted record IDs, and contain no warnings, rejected records or conflicts. Conflict produces `CONFLICTED_NO_TRADE`; missing, warning, rejected or incomplete evidence produces `INSUFFICIENT_DATA`.
5. The research packet must match the opportunity's instrument, entry timeframe, exact point-in-time, exact source-ID set, exact evidence-ID set and GFIMAC evidence hash.
6. Only the canonical `evaluate_research_gate()` determines the final research disposition. Its independent reviewer, risk, prop, strategy validation, full cost model, adversarial review, conflict and audit requirements remain authoritative.
7. Every result is checked by `assert_no_execution_authority()`. The report always requires human approval and always sets `execution_allowed=False`.

## Fail-closed rules

- Missing opportunity, fusion result or research packet does not silently skip a gate; it returns insufficient data.
- Duplicate opportunity identity is rejected.
- A mismatched instrument, timeframe, timestamp, source list, evidence list or dataset hash cannot pass.
- A conflicted GFIMAC result is explicitly no-trade.
- Warning/rejected/incomplete GFIMAC results cannot reach human-review readiness through this pipeline.
- The pipeline does not infer a strategy-validation PASS, cost completeness, independent reviewer, risk approval or prop compliance.
- Non-candidate MIEDS results are not promoted to the financial gate.

## Explicit non-capabilities

This is an offline composition layer, not a live scanner or trading agent. It does not:
- fetch or schedule market data;
- construct an Opportunity, EntryMap, score, fusion result or ResearchPacket;
- verify that a caller's underlying research claims are true beyond typed and cross-linked contract checks;
- connect broker accounts or obtain account snapshots;
- calculate or authorize a position size;
- create a signed owner approval;
- send, modify or close an order;
- replace the Account Survival pre-trade guard or independent security veto.

The caller remains responsible for creating the underlying GFIMAC fusion and research packet from the same exact point-in-time dataset. Dataset-hash and evidence identity checks provide linkage, not proof of provider truth.

## Account Survival integration

`MGXIntegratedStore.evaluate_account_research_pipeline()` is the strict account-aware entrypoint. It requires an `AccountRiskContext` for every MIEDS human-review candidate and applies the canonical `mgx.account_survival.evaluate_account()` calculation before the financial research gate.

Each context carries:
- typed account profile, account snapshot, applicable real/prop rule contract and typed open positions;
- an explicit UTC evaluation time and maximum snapshot/rule ages;
- non-empty, unique account-state source IDs and evidence IDs;
- a SHA-256 dataset identity for the supplied account-state evidence.

Missing, malformed, stale, future-dated, unhealthy, unverified-rule or drawdown/margin-blocked account state cannot pass. Account guard vetoes take precedence over a successful market research packet. Non-healthy account survival state is blocked conservatively. General research-only callers may continue to use `evaluate_research_pipeline()` without account context; that does not constitute account-specific approval.

This integration deliberately does not call `TradePermissionGateway` because the research pipeline has no `TradeProposal` and must not invent an order request. No broker snapshot is fetched, no account connection is implied, no position size is approved, and no order is sent. The account context is caller-supplied and its source truth remains externally unverified. Every output remains human-review-only with `execution_allowed=False`.

## Account source registry and health gate

The strict IntegratedStore entrypoint also resolves each account-state source against one verified point-in-time source-registry snapshot. Every account source must be registered, in `REVIEWED` status, declare the `account_snapshot` category, explicitly cover the profile's account ID, and have a `RECENT_SUCCESS_REPORTED` health state at the requested evaluation instant. Exact source revision numbers and health states are carried into the AccountRiskEvaluation and durable audit event. Missing, disabled, unreviewed, out-of-scope, stale or failed sources are insufficient data and cannot pass.

Important: `RECENT_SUCCESS_REPORTED` is an operator-reported observation in this offline system, not an authenticated provider probe or proof of a live broker connection. Registry review is also declarative. The gate strengthens provenance and point-in-time consistency but does not independently verify account-data truth.

## Immutable account decision audit

`MGXIntegratedStore.persist_account_research_report()` appends one complete account-aware report as a single `account_guard_decision` event in the canonical Phase 3 journal. The payload retains each opportunity disposition, reasons, account identity when available, account source/evidence IDs, account dataset hash, and the Account Twin / GuardResult snapshot. The append is idempotent by caller-supplied event and idempotency IDs, and the integrated journal is verified before and after append.

Fail-closed outcomes are auditable too: missing or invalid account evidence is recorded with explicit empty/null account fields rather than discarded. The method rejects reports that lack Account Survival evaluations or that violate the human-review-only / execution-disabled invariant.

`actor_ref` remains caller attribution, not authenticated identity. The journal is local SQLite with a hash chain and append-only SQL triggers; a privileged filesystem owner can still replace the database. External immutable anchoring, remote protected backup and identity-backed signatures remain production gaps.

## Walk-forward strategy validation gate

`mgx/strategy_validation.py` adds offline validation of caller-supplied historical trade outcomes:
- multiple chronological walk-forward folds with separate training, validation and out-of-sample segments;
- a later frozen holdout segment, strict feature-as-of-before-entry checks, no trade reuse across segments, no overlapping/reordered OOS windows, and exact strategy/instrument identity;
- net PnL deducts spread, commission, swap, funding, slippage and market-impact costs;
- OOS and holdout metrics include sample count, expectancy, win rate, profit factor, total costs and maximum drawdown;
- minimum samples, drawdown and performance thresholds are explicit `ValidationPolicy` inputs, not hidden defaults;
- if more than one strategy trial is reported, validation fails closed because a multiple-testing correction is not implemented.

The strict account-aware IntegratedStore path now also requires a typed `StrategyValidationReport` with `PASS_FOR_HUMAN_REVIEW` status, exact strategy/instrument/as-of identity, deterministic report integrity, and a matching `ResearchPacket.strategy_validation_hash`. The validation report is retained in the durable account decision event.

This is validation of caller-supplied trade results, not a market-data backtester or a broker fill simulator. It does not create strategy trades, establish the truth of historical fills, provide a digital signature, or prove that the holdout was never previously viewed. SHA-256 report integrity is not an authenticated signature; the caller can recompute it. No strategy receives execution authority.

## 16-seat pre-trade council gate

The strict account-aware IntegratedStore path additionally requires a `PreTradeCouncilEnvelope` produced by the canonical `evaluate_pre_trade_council_envelope()` wrapper. The envelope contains the typed proposal, exactly sixteen role opinions, an independent risk review, the recomputed council result, evaluation time and deterministic report hash. The pipeline requires the council to be `READY_FOR_HUMAN_REVIEW` and binds its proposal to the exact opportunity ID, instrument, timeframe, direction, as-of timestamp, source IDs, evidence IDs and GFIMAC dataset hash. `ResearchPacket.pre_trade_council_hash` must match the envelope.

Council risk veto, WAIT and NO_TRADE dispositions cannot be promoted. The full envelope is persisted with the account/strategy audit record. This proves structural consistency of supplied opinions and the independent review record, not that those identity strings belong to real independent humans or active AI agents. The envelope hash is not a digital signature. No order is authorized.

## Account position sizing and trade permission

The strict IntegratedStore path now requires a typed `AccountTradeRequest` containing the canonical Account Survival trade proposal, a `PositionSizeRequest`, an explicit account risk cap, remaining portfolio risk and emergency-lock state. The proposal and sizing request must agree on stop distance, price value, transaction cost, margin and each cost component, and the proposal must match the opportunity's order ID, instrument and direction.

The existing `evaluate_account()` computes the Account Twin and maximum permitted position size using the account guard, open risk, daily/max drawdown remaining, margin, account risk cap and portfolio remaining risk. `TradePermissionGateway` then evaluates the typed proposal. `APPROVED` and `APPROVED_WITH_LIMITS` remain only pre-trade policy results; the research pipeline's final state is still `READY_FOR_HUMAN_REVIEW` with execution disabled. Emergency lock, unconfirmed trigger, invalid market-data flag, rule failure, over-limit or missing sizing inputs fail closed or reduce the permitted size.

The gateway instance is scoped to one evaluation; its in-memory order-ID cache is not a persistent cross-run deduplication mechanism. The report is persisted in the Phase 3 audit journal, but there is no broker connection, global emergency-lock service, or order submission. The emergency-lock state is caller-supplied and must not be interpreted as an independently synchronized account-wide kill switch.

## Official prop-rule source gate

For PROP accounts, the strict IntegratedStore path now requires a separate registered source for the rule contract. Each rule source must be `REVIEWED`, declare `prop_rules`, cover the exact prop firm, match the rule contract's official URL, match its reviewed/retrieved timestamp, and have `RECENT_SUCCESS_REPORTED` health at the evaluation cutoff. Exact registry revisions, health states and validation failures are included in the AccountRiskEvaluation and durable audit event. Missing or mismatched rule provenance blocks with `BLOCKED_BY_PROP_RULES`.

As with account snapshots, `RECENT_SUCCESS_REPORTED` is operator-reported and source review is declarative. The URL match does not prove that the content was fetched from the official website or cryptographically signed. No external rule crawler or live provider is connected.

## Verification

Focused coverage includes:
- clean candidate reaches human review only;
- missing fusion or packet fails closed;
- GFIMAC conflict forces no-trade;
- warnings/rejections block promotion;
- packet identity/hash mismatch blocks;
- financial risk veto remains authoritative;
- non-candidate is not promoted;
- duplicate opportunity IDs are rejected;
- integrated store uses its own health snapshot and refuses caller override;
- Account Survival requires typed, provenance-bound account state and verified applicable rules;
- account drawdown, stale snapshot and missing context fail closed before financial research readiness;
- integrated store exposes a mandatory account-aware pipeline entrypoint.

Full repository CI must pass on the exact branch head before this change is considered CI-tested. CI does not establish live data, MetaTrader compilation, demo trading, or production readiness.
