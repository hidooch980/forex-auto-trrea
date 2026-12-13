# MGX Unified System Link Map — 2026-12-11

## Scope and evidence rules

This map distinguishes code-level integration from a connected runtime. A Python import, contract, API route, or passing CI test does not prove a live provider, MetaTrader terminal, Windows Gateway, Android device, or broker is connected.

## Canonical research path — linked in source

```mermaid
flowchart TD
  A[Operator-supplied snapshots] --> B[Typed ingestion and provenance checks]
  B --> C[One MGXCore]
  C --> D[Seven registered capabilities]
  D --> E[EvidencePacket validation]
  E --> F[Central Brain dossier]
  F --> G[Governance workflow and risk veto]
  G --> H[Optional GFIMAC to MIEDS opportunity stage]
  H --> I[WAIT / NO_TRADE / human review]
  I --> J[Phase 3 append-only journal]
  J --> K[Integrity and audit APIs]
```

The canonical registry is assembled by `mgx.capability_adapters.build_mgx_capabilities()` and instantiated by `create_mgx_core()`. The registered bindings are:

| Capability | Department | Connected implementation |
|---|---|---|
| `market_data_quality` | D03 | Closed-bar quality validation |
| `news_context` | D07 | Structured news context and freshness/provenance checks |
| `market_structure_research` | D01 | Confirmed pivots, order-block and trendline research, breakouts/retests |
| `technical_indicator_research` | D06 | Technical indicators and multi-condition context |
| `macro_fundamental_context` | D05 | Dated macro observations and optional economic-calendar gate |
| `portfolio_risk_veto` | D10 | Gross portfolio exposure, leverage, margin, liquidity and spread veto |
| `behavior_risk_veto` | D10 | Account-loss, trade-frequency, cooldown and behavior veto |

The seven-capability integration and independent veto path are exercised by `mgx/tests/test_risk_capability_adapters.py`, including a single dossier with all seven packets and a risk-veto override test. Missing or invalid context fails closed.

## Linked persistence and council paths

- Control Center creates one `MGX_CORE` at process startup and exposes its capability registry through `GET /api/mgx/core/status`.
- Authenticated `GET /api/mgx/sources/status` exposes 25 candidate data sources with `NOT_CONFIGURED` status; the endpoint performs no network requests and reports collection disabled. Control Center tests cover authentication and fail-closed source status.
- `mgx/source_adapters.py` supplies a provider-neutral typed observation validation contract (source/category binding, reviewed/verified source evidence, canonical payload digest, UTC and freshness checks). It is not a network adapter and is not yet wired to live collection.
- `POST /api/mgx/research/run` validates supplied MT5 closed-bar/news snapshots, sends them to that same core, and now appends both the input snapshot (`research_artifact`) and canonical result (`analysis_run`) to the same Phase 3 journal.
- `POST /api/mgx/agents/council/assess` routes the five specialist outputs through `MGX_CORE.assess_specialist_council` and appends the assessment as `decision_review`. A request digest binds the request ID to its exact inputs; identical retries reuse the first event and changed inputs conflict.
- The API tests cover missing specialist roles, complete council review, result persistence, replay, and request-ID conflict behavior.
- Phase 2 producer services use `Phase2JournaledOrchestrator` and `phase2_journal_bridge` to append typed results to `Phase3Journal`. This is a persistence integration; it is not a distributed transaction with every research capability.
- OmniBrain task/forecast lifecycle and source/GFIMAC records also use the Phase 3 / integrated local stores, but remain distinct workflows rather than autonomous live agents.

## Runtime boundaries — not yet connected or not verified

| Boundary | Current status | What is still required |
|---|---|---|
| MT5 closed-bar intake | Source and local import/API path implemented; inputs are explicitly unauthenticated operator snapshots | Authenticated producer attestation, replay protection, real terminal test |
| Windows Gateway | Identity/DPAPI/process controls exist as components; named-pipe telemetry Gateway is not implemented | Owner pairing, named-pipe feasibility test, process/terminal binding, challenge/attestation handshake |
| EA to MGX Core | **Not end-to-end connected**; EA event loop is fail-closed and no MGX command channel exists | Read-only telemetry adapter, Gateway integration, MetaEditor compile and Windows terminal tests |
| Android | Companion UI and signed-update verifier/build path only | Signed production APK, update-key/certificate verification and real Android install/update tests |
| Live market/news providers | Four bounded public connectivity probes implemented (World Bank V2, GDELT DOC 2.0, ECB SDMX, and CFTC TFF Futures-Only); the CFTC probe retrieves only one weekly futures-only row as a connectivity/schema sample. No verified provider is promoted in the registry and no probe data is ingested into GFIMAC/MGXCore | Run manual probe and inspect artifact; review reuse terms; add typed ingestion/provenance; scheduled runs require workflow on default branch; remaining sources need individual adapters/rights review |
| Broker/account connection | No verified broker feed or live account reconciliation | Real terminal identity binding and read-only account snapshot verification |
| Order execution | Disabled by design | Separate owner-approved implementation, independent execution-side risk gate, demo lifecycle tests; no automatic enablement |

The proposed named-pipe protocol is documented in `docs/MGX_LOCAL_GATEWAY_PROTOCOL_V1.md`; it is a design contract, not an implemented transport. The EA README also states that no MGX command channel exists. Do not bridge these boundaries with plain CSV, unauthenticated localhost HTTP, guessed account identity, or an order command channel.

## Safety invariants

- Every current `MGXCoreResult` returns `execution_allowed=false` and `command=None`.
- Specialist council and Central Brain outputs are research dispositions only.
- Missing, stale, conflicted, unreviewed, or untrusted inputs must remain visible as WAIT/NO_TRADE or failed capability evidence.
- No live data, broker identity, account snapshot, Gateway pairing, Android device test, or MetaEditor compile is inferred from CI.
- Execution locks remain off; this map does not enable trading.

## CI verification reference

The current-head Python workflow includes the complete `mgx/tests` suite, the control-center tests, Phase 2/Phase 3 journal tests, agent contracts, risk guards, and MT5 source contracts. The latest exact-head result must be checked on the PR checks page; this document is not a substitute for that evidence.


## Geometry engine update — 2026-12-11

- The chart geometry research module now includes confirmed-pivot Fibonacci retracement/extension overlays and exposes them through `build_geometry_report` when an eligible alternating swing pair exists.
- Breakout lifecycle states now distinguish pending retest, confirmed retest, expired retest window and failed breakout using closed bars only.
- These additions are local deterministic research primitives; they do not imply chart UI rendering, live feed connectivity, a validated trade signal or execution authority.


### Chart geometry → canonical technical evidence

The single MGX technical capability adapter consumes the same validated operator-supplied closed-bar snapshot used by the market-structure and indicator engines. When `MarketResearchContext.timeframe` is explicitly supplied, it binds `build_geometry_report` to `ResearchRequest.instrument_id` and that exact timeframe, then includes the geometry report in the structure evidence digest. It does not infer a timeframe. Missing timeframe is recorded as unavailable, not fabricated; geometry remains descriptive-only and cannot authorize execution.


### BOS / CHoCH wiring

The technical capability adapter includes confirmed structure-break events in the D01 market-structure evidence digest. The detector requires a close-crossing of a previously confirmed pivot, records its as-of cutoff and never returns trade authorization. MSS remains explicitly separate and unsupported rather than being silently equated with CHoCH.
