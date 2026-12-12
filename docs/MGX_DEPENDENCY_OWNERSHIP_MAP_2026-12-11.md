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
- `build_mgx_capabilities()` composes market, technical, fundamental, risk, validation, broker due-diligence, execution-cost and statistical adapter groups.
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
| strategy_walk_forward_validation | D11 | `mgx/validation_capability_adapters.py` | Operator-supplied walk-forward and frozen-holdout validation |
| broker_due_diligence | D09 | `mgx/broker_capability_adapters.py` | Offline legal-entity/regulatory evidence assessment |
| broker_execution_cost_research | D04 | `mgx/execution_capability_adapters.py` | Offline spread/slippage/fill/latency and fee-scenario research |
| quantitative_statistical_research | D02 | `mgx/statistical_capability_adapters.py` | Frozen OOS statistics, bootstrap, multiple-testing correction and Monte Carlo scenarios |
| crypto_asset_identity_and_protocol_research | D08 | `mgx/crypto_asset_capability_adapters.py` | Operator-supplied network/contract identity, protocol-source and venue provenance checks; no live chain verification |

**Current count:** twelve registered capability bindings, owned by eleven distinct department IDs. This is the verified adapter registry, not the full intended motor catalogue. The count was seven at the time of the initial audit and has since been extended by D11, D09 and D04.

## 3. Department dependency graph (executable department contracts)

Edges below mean declared input/dependency relationships, not active network links.

| Department | Declared prerequisites |
|---|---|
| D01 Market Structure | D03, D04 |
| D02 Quantitative Research | D03, D12 |
| D03 Data Quality | None |
| D04 Liquidity / Execution Research | D03, D09 |
| D05 Macro / Fundamental | D03, D07 |
| D06 Technical Pattern | D01, D03 |
| D07 News / World Intelligence | D03 |
| D08 Crypto / Digital Assets | D03, D07, D12 |
| D09 Broker Due Diligence | D12 |
| D10 Portfolio / Capital Risk | D02, D03, D04 |
| D11 Strategy Validation | D02, D03, D04, D10 |
| D12 Independent Security / Audit | None; independent control boundary |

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
Routing hardening added after the initial map: `ResearchJob` now carries an explicit `provided_data_fields` manifest. The route helper blocks jobs missing any hall-required field and rejects non-UTC or invalid as-of timestamps, malformed/duplicate field manifests, duplicate requested departments, and boolean/negative active-load values. This is still a deterministic routing precheck, not verification that the supplied instrument ID belongs to an authenticated canonical registry; that remains a separate registry/provenance gate.


## 5. Coverage gaps and dependency findings

| Domain / department | Architecture status from inspected code | Required next integration |
|---|---|---|
| D01 Market Structure | Capability wired | Broaden end-to-end coverage across all hall-specific instrument schemas |
| D02 Quantitative Research | Capability wired | Expand autocorrelation/regime robustness and validated calibration; current adapter is offline OOS statistics only |
| D03 Data Quality | Capability wired | Add explicit cross-provider/source-health lineage where available |
| D04 Liquidity / Execution Research | Capability wired | Add independently verified venue fee schedules and operator-supplied quote/fill coverage; no broker connection assumed |
| D05 Macro/Fundamental | Capability wired | Strengthen primary-source release-time and revision lineage |
| D06 Technical Pattern | Capability wired | Expand validated geometry and multi-timeframe evidence through the same core |
| D07 News | Capability wired | Source rights, event-time provenance and source health remain separate gates |
| D08 Crypto | Department contract only in this core registry | Canonical network/contract identity and venue-specific evidence |
| D09 Broker Due Diligence | Capability wired | Current adapter only assesses operator-supplied dossiers; primary regulator verification and live source freshness remain manual |
| D10 Portfolio/Capital Risk | Two capabilities wired | Portfolio-wide position/exposure snapshots remain operator-supplied / bounded |
| D11 Strategy Validation | Capability wired | Historical outcomes are operator-supplied; automated point-in-time replay and fill simulation remain unimplemented |
| D12 Independent Audit | Policy/contract exists; not a normal research adapter | Preserve independent veto and audit path outside synthesis authority |

"Department contract only" means no binding in the current MGXCore registry. It does not mean no related modules exist elsewhere in the repository.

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

## 10. Versioned department input/output contracts

A machine-readable contract catalogue now exists at `mgx/department_io_contracts.py` (contract version `1.0.0`). It defines each department's declared input field names and outer shapes, output field names and outer shapes, common evidence envelope, fail-closed dispositions, and authority boundary. The catalogue validator checks exact input/output name parity against `mgx/departments.py`, complete 12-department coverage, unique fields, supported field types, evidence envelope completeness and explicit authority limits.

The contract catalogue is a specification and consistency guard, not a payload transport or runtime schema enforcement for all departments. Only capabilities with registered adapters are executable through the central research core. Other department contracts remain NOT_WIRED until an adapter, validation, provenance path and tests are implemented.

| Department | Input contract fields | Output contract fields |
|---|---|---|
| D01 | point_in_time_ohlcv, instrument_metadata | structure_report, zone_candidates |
| D02 | versioned_features, frozen_datasets | statistical_report, sensitivity_report |
| D03 | provider_dataset, venue_calendar | validated_data_envelope, quality_quarantine |
| D04 | timestamped_quotes_and_fills, fee_schedule | execution_cost_report, stratified_comparison |
| D05 | dated_primary_sources, macro_series | macro_scenarios, event_risk_map |
| D06 | validated_ohlcv, declared_parameters | pattern_candidates, indicator_report |
| D07 | licensed_sources, official_calendars | verified_event_briefs, uncertainty_labels |
| D08 | canonical_asset_registry, protocol_sources, venue_data | asset_dossier, protocol_risk_report |
| D09 | legal_entity_identity, regulator_evidence, fee_and_execution_evidence | broker_dossier, hard_stop_findings |
| D10 | hypothetical_exposures, validated_market_data | risk_report, stress_scenarios, no_trade_flags |
| D11 | frozen_dataset, versioned_strategy, cost_model | validation_report, reproducibility_manifest |
| D12 | action_manifest, approval_evidence, audit_events | governance_findings, veto_or_clearance_record |

All departments require source_id, dataset_id, as_of_utc, quality_status and limitations in their evidence envelope. D12 remains independent and cannot authorize live orders. No runtime, feed, agent or execution path is activated by adding this catalogue.

## 11. Evidence-packet contract enforcement in the single core

The canonical `MGXCore.run_research` now calls `validate_evidence_packet_envelope` before accepting a capability result. The shared gate checks the expected department binding, packet identity, specialist role and dataset identity fields, UTC as-of timestamp, non-empty unique source/evidence IDs, immutable limitations, typed governance flags, and `quality_status == PASS`. Invalid packets fail the capability closed and are excluded from the dossier input. The dossier's existing independent validation remains in place as a second gate.

This is common-envelope enforcement only. It does not claim that every department's domain-specific output payload (for example, a statistical report, broker dossier or crypto protocol report) is implemented or shape-validated. Those outputs require dedicated adapters and payload schemas before the department can be marked wired.

### Current executable binding inventory

| Capability binding | Department | Current evidence scope |
|---|---|---|
| market_data_quality | D03 | Operator-supplied OHLCV quality assessment |
| news_context | D07 | Operator-supplied news context |
| market_structure_research | D01 | Market structure research |
| technical_indicator_research | D06 | Technical indicator/pattern research |
| macro_fundamental_context | D05 | Operator-supplied macro/fundamental context |
| portfolio_risk_veto | D10 | Portfolio risk assessment and veto |
| behavior_risk_veto | D10 | Behavioral/account risk assessment and veto |
| strategy_walk_forward_validation | D11 | Operator-supplied walk-forward and frozen-holdout validation |
| broker_due_diligence | D09 | Operator-supplied broker legal/entity/regulatory evidence assessment |
| broker_execution_cost_research | D04 | Operator-supplied spread, slippage, fill, latency and fee-scenario analysis |
| quantitative_statistical_research | D02 | Frozen out-of-sample return statistics, bootstrap uncertainty, multiple-testing correction and Monte Carlo scenarios |

The eleven bindings cover ten departments; D10 has two separate risk gates. D08 remains without a dedicated capability binding in the canonical registry. D12's independent governance boundary remains enforced through existing governance controls and is not to be converted into a self-approving research capability. Department contracts for unbound departments remain specifications, not running agents.

## 13. D11 strategy-validation capability now bound to MGXCore

Added `mgx/validation_capability_adapters.py` with an operator-supplied `StrategyValidationResearchContext`. It invokes the existing offline validator for chronological walk-forward folds and one frozen holdout, verifies the deterministic report hash, and emits a D11 `EvidencePacket` only for `PASS_FOR_HUMAN_REVIEW`. The packet carries original source/evidence lineage plus report and dataset-manifest hashes. Missing context, unfrozen holdout, insufficient samples, leakage/chronology failures, negative or below-policy performance, and invalid report integrity fail closed.

The adapter is registered in `build_mgx_capabilities()`, and `ResearchRequest` has an optional typed-by-contract D11 context. This is not a live backtest engine: no historical data download, fill simulation, parameter search, multiple-testing correction, or broker connection is performed. The strategy-validation engine explicitly does not claim multiple-testing correction; a policy with `trials_tested > 1` cannot pass. All results remain human-review-only and execution-disabled.

The canonical registry now contains eleven bindings across ten departments (D01, D02, D03, D04, D05, D06, D07, D09, D10, D11). D08 remains without a dedicated binding; D12 remains the independent governance boundary.

## 14. D09 broker due-diligence capability now bound to MGXCore

Added `mgx/broker_capability_adapters.py` and an optional `BrokerResearchContext` on `ResearchRequest`. The adapter calls the existing provider-neutral `assess_broker` engine against operator-supplied dossiers and accepts only `RESEARCH_ONLY_CANDIDATE`. It preserves source URLs, evidence IDs, exact brand/legal-entity/client-jurisdiction/regulator/license identity, assessment findings and a deterministic dossier digest in the D09 evidence packet.

Missing dossier, as-of mismatch, stale/insufficient evidence, regulatory identity hard stop, or any non-candidate status fails closed. The adapter does not fetch regulator registers or current broker terms, verify the truth of uploaded documents, recommend a broker, connect an account, or grant trading authority. All evidence must be supplied and reviewed by the operator; exact country/product/entity eligibility still requires current primary-source verification.

The canonical registry now contains eleven bindings across ten departments: D01, D02, D03, D04, D05, D06, D07, D09, D10 and D11. D08 remains without a dedicated binding. D12 remains the independent governance boundary and is not delegated to this adapter.

## 15. D04 execution-cost capability now bound to MGXCore

Added `mgx/execution_capability_adapters.py` and an optional `ExecutionResearchContext` on `ResearchRequest`. The adapter consumes operator-supplied CSV observations and dated fee schedules, calls the existing execution lab, validates UTC freshness and instrument/dataset identity, requires a fee schedule for every observed broker, and emits a D04 packet with source/evidence lineage. It reports spread, adverse slippage, fill/reject/requote rates and latency by matching symbol/account/session/event strata. Commission and swap are explicitly modeled scenarios using declared lot size and holding duration; they are not represented as observed account charges.

The adapter does not fetch broker feeds, infer missing fees, normalize currencies, build a composite ranking, endorse a broker, connect an account or submit orders. Fee schedules and observations remain operator-supplied and require independent verification. Comparisons are descriptive and sample-threshold gated; no ranking is permitted.

The canonical registry now contains eleven bindings across ten departments: D01, D02, D03, D04, D05, D06, D07, D09, D10 and D11. D08 remains without a dedicated capability binding. D12 remains the independent governance boundary.

## 16. Scope and limitations

This is a source-audited dependency map, not a runtime topology measurement. It does not assert that the 12 departments, 6 halls, 24 desks, agent blueprints, live providers, broker connections, Windows Gateway, Android release, or MT5 command channel are operational. No new external dependency or cost is introduced.


## 17. D02 quantitative/statistical capability now bound to MGXCore

Added `mgx/statistical_capability_adapters.py` and an optional `StatisticalResearchContext` on `ResearchRequest`. The D02 adapter accepts only frozen, hash-verified, operator-supplied out-of-sample return observations across at least two folds. It computes reproducible bootstrap confidence intervals for mean returns, an exact two-sided sign test, Bonferroni family-wise adjustment using the declared number of tested trials, and deterministic single-stream Monte Carlo tail/drawdown scenarios. The complete JSON report and run hash are retained in the EvidencePacket limitations and packet lineage.

The adapter rejects non-OOS rows, future timestamps, dataset-hash mismatches, missing source/evidence lineage, unfrozen datasets, inadequate sample sizes and invalid run parameters. The sign test concerns the median direction, not the mean; Bonferroni correction depends on the operator-declared trial count. Bootstrap and iid resampling do not establish calibrated probabilities and do not model serial dependence or regime shifts. D02 does not select strategies, guarantee returns, fetch market data, or authorize orders.

The canonical registry now contains eleven bindings across ten departments. D08 remains the only department without a dedicated capability binding; D12 remains the independent governance boundary.


## D08 crypto asset adapter (offline evidence only)

- `mgx/crypto_asset_capability_adapters.py` registers `crypto_asset_identity_and_protocol_research` under D08/T09 in the single MGXCore registry.
- Identity is keyed by operator-supplied canonical asset ID plus network ID and contract address; ticker is descriptive only.
- Requires source IDs, evidence IDs, protocol source IDs, venue provenance, dataset ID and exact request as-of timestamp. Optional top-10 holder concentration is range-checked and requires a snapshot ID.
- Deterministic evidence digest and explicit limitations are retained in the EvidencePacket.
- This is not chain/explorer validation, exchange listing/liquidity verification, protocol audit, holder analysis service, recommendation or execution. Inputs remain operator-supplied claims pending independent primary-source review.
