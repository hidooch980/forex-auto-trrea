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
- integrated store uses its own health snapshot and refuses caller override.

Full repository CI must pass on the exact branch head before this change is considered CI-tested. CI does not establish live data, MetaTrader compilation, demo trading, or production readiness.
