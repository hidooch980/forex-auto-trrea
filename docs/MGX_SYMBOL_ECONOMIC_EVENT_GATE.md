# MGX Symbol-Level Economic Event Gate

## Purpose
The economic-event gate joins the offline economic calendar and point-in-time
forecast snapshots to an explicitly mapped instrument currency pair. It is a
conservative research veto, not a directional model or trading signal.

## Mapping contract
Callers must provide the canonical instrument ID and explicit ISO currency
codes for the base and quote currencies. Broker suffixes and symbol spelling
are never parsed to infer currency mapping. An event is relevant only when its
published currency list intersects the explicit pair mapping.

## Fail-closed rules
- A stale calendar produces WAIT.
- A scheduled event whose timestamp has passed its post-event window without a
  released/cancelled status produces WAIT.
- A high/critical event inside its configured window requires at least one
  validated pre-release forecast snapshot with a matching event ID and exact
  release timestamp.
- Future-captured or stale forecasts are rejected.
- A forecast is not authenticated merely because it contains an HTTPS URL.
- A valid forecast does not clear a high-impact event window: the result remains
  WAIT_HIGH_IMPACT_EVENT.
- Medium-impact windows remain WAIT_MEDIUM_IMPACT_EVENT pending human review.
- Every report is NO_TRADE and execution_allowed=false.

## Research pipeline integration
The integrated research pipeline accepts per-opportunity
EconomicEventGateReport objects. When require_economic_event_gate is enabled,
missing or non-clear reports veto the candidate before downstream research
approval. The caller must prepare each report using an explicit instrument to
currency mapping; no implicit symbol parser or global mapping is trusted.

## Limitations
No live provider, network polling, subscription, scheduler, broker feed, or
external account data is enabled. No actual first-print/revision history is
created by this gate. Forecast snapshots remain operator-supplied evidence.
