# MGX Dependency and Ownership Map — 2026-12-11

**Status:** source-audited architecture map; not a claim of runtime deployment  
**Authority:** current executable contracts on branch `feature/mgx-unified-structure-2026-12-10`  
**Execution:** research-only; order execution remains disabled

## 1. Canonical runtime spine (verified in source)

```text
Operator-supplied local snapshots / explicit request
                 |
                 v
        ResearchRequest contract
                 |
                 v
        MGXCore (single coordinator)
                 |
       +---------+----------+
       |                    |
       v                    v
 capability registry     optional MIEDS post-evidence stage
       |                    |
       v                    v
 typed EvidencePackets   OpportunityScanReport
       |
       v
 synthesize_dossier()
       |
       v
 CentralDossier + packet/source/dataset lineage
       |
       v
 governance_control_plane.assess_workflow()
       |
       v
 NO_TRADE / WAIT_HUMAN_REVIEW
       |
       v
 append-only journal / Control Center reporting
```

Source-grounded facts:
- `mgx/capability_adapters.py:create_mgx_core()` creates the canonical `MGXCore` with `build_mgx_capabilities()`.
- `build_mgx_capabilities()` composes market, technical, fundamental and risk adapter groups.
- `mgx/orchestrator.py` invokes registered capabilities, validates typed packet ownership and as-of consistency, synthesizes the dossier, applies workflow gates and returns `execution_allowed=False`, `command=None`.
- MIEDS is a post-evidence research gate, not a second coordinator.
- Phase 2 journal bridge is persistence-only; it does not run services or approve decisions.

## 2. Current capability-to-department map

| Capability ID | Owner in executable registry | Adapter source | Current role |
|---|---|---|---|
| market_data_quality | D03 | `mgx/capability_adapters.py` | Validates operator-supplied OHLCV and provenance |
| news_context | D07 | `mgx/capability_adapters.py` | Evaluates supplied news context, age and identity |
| market_structure_research | D01 | `mgx/technical_capability_adapters.py` | Market structure / price-action research |
| technical_indicator_research | D06 | `mgx/technical_capability_adapters.py` | Technical indicator and chart research |
| macro_fundamental_context | D05 | `mgx/fundamental_capability_adapters.py` | Macro/fundamental context |
| portfolio_risk_veto | D10 | `mgx/risk_capability_adapters.py` | Portfolio risk veto |
| behavior_risk_veto | D10 | `mgx/risk_capability_adapters.py` | Behavioral risk veto |

**Count:** seven registered capability bindings, owned by six distinct department IDs. This is the verified adapter registry, not the full intended motor catalogue.

## 3. Department dependency graph (executable department contracts)

Edges below mean declared input/dependency relationships, not active network links.

```text
D03 Data Quality -----> D01 Market Structure -----> D06 Technical Pattern
  |       |                      ^                         ^
  |       +--------------------> D02 Quant                 |
  |       +--------------------> D05 Macro <----- D07 News |
  |       +--------------------> D08 Crypto <--------------+
  |                              ^      ^
  v                              |      |
D09 Broker --------------------> D04    D12
  |                              |
  +------------------------------+-----> D10 Portfolio Risk <----- D02
                                             |
                                             v
                                      D11 Strategy Validation

D12 Independent Security / Governance / Audit
  - prerequisite/control dependency for D02, D08 and D09
  - no department may clear or impersonate its veto
```

The exact declared dependencies remain authoritative in `mgx/departments.py`. The initial source audit found a D04↔D09 circular dependency. It was corrected: D09's prerequisite is now D12's independent governance boundary; D04 depends on D09's identity/regulatory gate. D09 can still consume D04 execution-cost evidence as an input to a later review, but D04 must not wait for that later review. The registry validator now rejects dependency cycles. D12's lack of ordinary upstream dependencies is intentional for independence; it does not mean D12 has no evidence requirements.

## 4. Six market-hall routing coverage

The hall contracts declare eligible departments and required data fields. They do not prove feeds, venues, or workers are connected.

| Hall | Declared departments | Important evidence requirements |
|---|---|---|
| H01 Forex | D01–D07 (excluding D08), D09–D12 | bid/ask, UTC timestamp, venue, contract spec |
| H02 Digital Assets | D01–D04, D06–D08, D10–D12 | price/volume, UTC, venue, network, contract address |
| H03 Equities | D01–D07, D10–D12 | price/volume, UTC, exchange, corporate-action adjustment |
| H04 Indices | D01–D07, D10–D12 | level, UTC, provider, methodology |
| H05 Commodities | D01–D07, D09–D12 | price, UTC, venue, contract month, roll method |
| H06 Macro & Rates | D02, D03, D05, D07, D10–D12 | observation period, release time UTC, source, revision state |

Routing contract:
- unknown hall or missing provenance => REJECTED
- quality other than PASS => BLOCKED
- unauthorized or unavailable department => REJECTED / BLOCKED
- capacity reached => QUEUED
- otherwise => ACCEPTED with research-only reason

The route function is a deterministic decision helper; it does not enqueue jobs, start workers, or execute analysis.

## 5. Coverage gaps and dependency findings

| Domain / department | Architecture status from inspected code | Required next integration |
|---|---|---|
| D01 Market Structure | Capability wired | Broaden end-to-end coverage across all hall-specific instrument schemas |
| D02 Quantitative Research | Department contract only in this core registry | Define typed adapter contract, baseline/holdout evidence and calibration |
| D03 Data Quality | Capability wired | Add explicit cross-provider/source-health lineage where available |
| D04 Liquidity / Execution Research | Department contract only in this core registry | Typed quote/fill/fee evidence; no broker connection assumed |
| D05 Macro/Fundamental | Capability wired | Strengthen primary-source release-time and revision lineage |
| D06 Technical Pattern | Capability wired | Expand validated geometry and multi-timeframe evidence through the same core |
| D07 News | Capability wired | Source rights, event-time provenance and source health remain separate gates |
| D08 Crypto | Department contract only in this core registry | Canonical network/contract identity and venue-specific evidence |
| D09 Broker Due Diligence | Department contract only in this core registry | Identity/regulatory gate first; consume execution-cost evidence only as later corroboration |
| D10 Portfolio/Capital Risk | Two capabilities wired | Portfolio-wide position/exposure snapshots remain operator-supplied / bounded |
| D11 Strategy Validation | Department contract only in this core registry | Frozen dataset, costs, walk-forward and holdout adapters |
| D12 Independent Audit | Policy/contract exists; not a normal research adapter | Preserve independent veto and audit path outside synthesis authority |

"Department contract only" means no binding in the seven-capability MGXCore registry found during this audit. It does not mean no related modules exist elsewhere in the repository.

## 6. Cross-cutting control and evidence boundaries

- Asset registry (`mgx/registry.py`) validates provider-supplied snapshots and canonical identities; it does not fetch symbols or prove live availability.
- Data-quality and news adapters consume explicitly supplied local context; they do not fetch feeds.
- Evidence packets carry source IDs, dataset ID, evidence IDs, as-of time and quality state. The central dossier now retains packet-level lineage.
- Agent runtime accepts explicitly injected providers only. No default LLM/network provider is configured by the module.
- Phase 2 to Phase 3 bridge persists caller-supplied typed results; actor attribution is not authenticated approval.
- D12 veto remains independent; a council vote or synthesis result cannot override it.
- Android is a monitoring/review surface; MT5 EA and Windows Gateway remain incomplete end-to-end integration boundaries.

## 7. Priority integration order

1. **P0 — Identity mapping:** resolve D01–D12 document/code mismatch under Owner approval; no remapping before approval.
2. **P1 — Contract catalogue:** publish versioned input/output schemas and ownership for all 12 departments and six halls.
3. **P2 — Capability completeness:** implement only approved D02/D04/D08/D09/D11/D12 interfaces that add evidence to the same MGXCore; avoid duplicate coordinators.
4. **P3 — Evidence graph:** propagate source health, data quality, freshness, revision, instrument identity and packet lineage through dossier and journal.
5. **P4 — Workflow persistence:** document idempotency, transaction boundaries, retries, recovery and conflict handling across API and Phase 2/3 stores.
6. **P5 — Runtime and device adapters:** read-only authenticated telemetry first; require actual Windows/MT5/Android tests before runtime claims.
7. **P6 — Production gates:** backup/restore, signed release, provider rights, owner approval and operational monitoring.

## 8. Acceptance criteria

- [ ] Every registered capability has exactly one canonical department owner.
- [ ] No duplicate MGXCore or parallel central decision loop exists.
- [ ] Hall routing validates instrument identity, provenance, quality and authorized departments.
- [ ] Every required department's unavailable state is visible; no missing department is silently skipped.
- [x] Department dependency graph is acyclic; registry validation now rejects cycles.
- [ ] D12 is outside proposal/synthesis authority and its veto is independently tested.
- [ ] Source, dataset and evidence lineage survive dossier serialization and journal persistence.
- [ ] CI, local runtime, device test and production evidence remain separate status levels.
- [ ] All order execution controls remain disabled.

## 9. Scope and limitations

This is a source-audited dependency map, not a runtime topology measurement. It does not assert that the 12 departments, 6 halls, 24 desks, agent blueprints, live providers, broker connections, Windows Gateway, Android release, or MT5 command channel are operational. No new external dependency or cost is introduced.
