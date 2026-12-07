# MGX Persisted Market Board Service

This service is the controlled bridge between the canonical `MGXIntegratedStore`
and the multi-symbol technical/news board.

## Contract

- Caller must supply the exact instrument universe as (symbol, asset class, market scope) tuples.
- Caller must supply explicit OHLC and news freshness policies; the service invents no freshness SLA.
- For each instrument, the service builds OHLC and news/economic-event snapshots independently using `build_persisted_evidence_snapshot`.
- Both snapshots use the same caller-supplied UTC cutoff and the same canonical store-owned source registry, health snapshot, source revisions and GFIMAC fusion.
- Only journal-persisted provider batches are replayed; arbitrary caller records cannot be injected into the service.
- Duplicate instrument scopes, unspecified market scope, missing policy and malformed universe are rejected.

## Failure behavior

- No matching persisted records remains INSUFFICIENT_DATA.
- Unreviewed sources, missing or stale source-health evidence and GFIMAC conflicts remain BLOCKED/WAIT according to the existing intake and fusion contracts.
- Missing news does not imply absence of news risk and does not erase otherwise valid technical levels.
- The board reports requested/analyzed/blocked counts so partial coverage is visible.

## Security and operations

This is a Python service adapter, not a scheduled job or live feed. No provider credentials,
network polling, persistent runtime, API route, UI, broker/account connection or execution
permission is added. Source-health observations remain operator-reported unless a provider
adapter and independent verification path are implemented. Human review remains mandatory.
