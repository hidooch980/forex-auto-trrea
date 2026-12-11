# MGX Architecture Decision Record — Canonical Boundaries and Reconciliation

**Date:** 2026-12-11  
**Status:** Architecture audit / proposed decisions; unresolved identity mappings are explicitly blocked pending owner decision  
**Applies to:** MGX / TITAN / OMNIBRAIN / MT5 adapter / local Control Center  
**Execution posture:** Research-only; all execution locks remain closed

## 1. Purpose

This record converts the existing architecture documents and source contracts into one implementable boundary map. It does not create a second architecture, runtime, coordinator, agent fleet, database, network service, or execution authority.

The authoritative target architecture remains docs/MGX_TITAN_TARGET_ARCHITECTURE_V1.md. Existing source is evidence of implementation, not proof that every target capability is deployed. Where the target document conflicts with executable registries, the conflict is recorded below instead of silently renaming or reassigning departments.

## 2. Canonical naming and authority

| Name | Single responsibility | Must not become |
|---|---|---|
| MGX | Entire product/system boundary | A second MGX instance or parallel product |
| TITAN | Master architecture and system design | Runtime coordinator |
| OMNIBRAIN | Central research intake, routing, task state, debate and synthesis | Independent risk veto, human approval or order executor |
| ARIAN PRIME | Work coordinator, dependency tracking and reporting | Specialist finding editor or policy approver |
| D12 | Independent security, governance and audit control | A proposer, council chair or subordinate of OMNIBRAIN |
| Owner | Final human authority for sensitive actions | An AI-generated approval identity |
| MGXCore | Current in-process deterministic research coordinator | Claim of a distributed, always-on service |
| MT5 EA | Future subordinate terminal adapter; currently fail-closed | Strategy engine or independent decision-maker |
| Windows Gateway | Future authenticated local transport/security boundary | Decision engine or broker |
| Android companion | Monitoring/review surface | Broker-order client |

**Invariant:** exactly one canonical MGX research coordinator (MGXCore) may aggregate capability results for a research request. Phase 2/Phase 3 journal bridges, OMNIBRAIN task/forecast workflows, councils, scanners and local services remain bounded subordinate workflows. They do not form competing decision loops.

## 3. Seven-layer logical architecture

The layers are logical responsibility boundaries, not seven processes or servers.

1. **Infrastructure and interfaces:** repository, local Control Center, local operator tools, optional MT5 terminal, explicitly approved file import/export.
2. **Runtime and orchestration:** typed requests, deterministic routing, capability invocation, bounded task state, idempotency, cancellation and recovery.
3. **Data and evidence:** canonical instrument identity, source registry, rights status, schema, timestamp, freshness, quality, dataset digest, evidence lineage and quarantine.
4. **Research intelligence:** market structure, technical geometry, indicators, macro/fundamental, news, regime, cross-asset, broker, prop rules and strategy validation.
5. **Synthesis and portfolio research:** OMNIBRAIN/Central Dossier, contradiction and dissent, portfolio context, stress, cost and WAIT/NO_TRADE disposition.
6. **Governance and security:** independent D12 veto, identity, least privilege, approval verification, audit integrity, backups and recovery.
7. **Human authority:** Owner scope, review, approval and acceptance of sensitive, public, paid, account-related or irreversible actions.

A component may implement more than one logical layer, but its authority and interface must remain explicit. A diagram arrow is not evidence of a working connector.

## 4. Canonical request and evidence path

    Operator / approved local source
      -> versioned input contract
      -> identity + provenance + freshness + quality validation
      -> one MGXCore request
           -> registered capability adapters
                -> existing deterministic engines / configured providers
           <- typed EvidencePacket results (including failures)
      -> Central Dossier (lineage, quality, limitations, dissent)
      -> governance workflow + independent risk veto
      -> WAIT / NO_TRADE / READY_FOR_HUMAN_REVIEW
      -> append-only research and audit records
      -> Control Center / reports

Rules:
- Capabilities return evidence, analysis, proposals or vetoes; they do not call each other as independent coordinators.
- A capability failure is visible and fail-closed; absence is never replaced with synthetic evidence.
- Every packet must retain packet ID, capability/department identity, specialist role, source IDs, dataset ID, as-of time, quality state and limitations.
- Dataset and packet lineage are evidence references, not proof that a source is licensed, authentic or connected.
- A dossier is a research record. READY_FOR_HUMAN_REVIEW is not a trade signal, approval or execution permit.
- Journaling is append-only and idempotent where defined. It is not a distributed transaction across every producer.

## 5. Department identity reconciliation — BLOCKED

A material semantic conflict exists and must not be hidden:

- mgx/departments.py currently assigns D03 to Market Data & Quality, D05 to Macro & Fundamental, D07 to World Intelligence & News, D08 to Crypto, D09 to Broker Due Diligence, D10 to Portfolio & Capital Risk, D11 to Strategy Validation, and D12 to Security/Governance/Audit.
- docs/MGX_MASTER_ORGANIZATIONAL_ARCHITECTURE.md also describes D03 as Market Data & Quality and D08 as Crypto research.
- docs/MGX_TITAN_TARGET_ARCHITECTURE_V1.md currently assigns D03 to Digital Asset & Protocol Research, D06 to Equity/Index/Commodity Research, D08 to Crypto Market Structure/On-chain, and D12 to Independent Risk/Security/Audit. This changes the meaning of stable IDs consumed by code and evidence packets.
- The four-division names in the historical master organizational document also differ from the four-division names in TITAN v1.

**No ID remapping is performed in this record.** A silent change would mislabel evidence, capability ownership, routing, risk and audit records. Before any registry or data migration, the Owner must approve one canonical D01–D12 mapping. Until then:
- Treat mgx/departments.py as the current executable registry contract.
- Treat TITAN v1's conflicting department labels as target-document debt, not as permission to reinterpret existing packet IDs.
- Do not add a second department registry or aliases that make a conflicting ID appear valid.
- Add an explicit migration/version plan only after the canonical mapping is approved.

## 6. Capability and agent architecture

- Engines are versioned libraries/services called through typed adapters; they are not eight independent daemons.
- Departments own domain accountability; OMNIBRAIN desks route work; asset councils specialize by canonical instrument. These are different dimensions, not duplicate organizations.
- An agent blueprint is not a running agent. A running provider must be explicitly configured, identifiable, testable, scoped to approved tools and able to emit source-bound evidence.
- Missing provider => NOT_CONFIGURED / NO_TRADE; provider failure => visible failure; no LLM/network client is implied by a contract.
- Councils preserve dissent and counter-evidence. Majority vote cannot clear a D12 veto.
- No model self-promotes. Model outputs remain shadow/research-only until separate validation and approval gates are satisfied.

## 7. Data plane, runtime plane and control plane

**Data plane:** instrument/source registries, local snapshots, market/news/macro records, typed evidence packets, dataset hashes, evidence vault and Phase 3 journal.

**Runtime plane:** one MGXCore instance per Control Center process, registered capability adapters, bounded local service workflows, explicit operator invocation and deterministic fail-closed behavior.

**Control plane:** identity/roles, policy versions, D12 veto, human approval evidence, execution locks, release gates, audit and recovery.

These planes are logical separations, not a requirement for network microservices. Local-first implementation is preferred while it satisfies security and resource constraints.

## 8. MT5 boundary and future protocol

Current truth:
- MT5 closed-bar and quote files have local import paths; these are not a live authenticated feed.
- The EA has no end-to-end MGX command channel and must remain fail-closed.
- The Windows Gateway transport is not implemented.
- Audit/deal/order-lifecycle evidence import and full broker reconciliation are incomplete.
- The Android companion does not submit orders.

Future design gate (not authorized for implementation or activation by this record):
- Versioned, authenticated, account-bound, expiring, single-use, replay-safe command envelope.
- Independent owner approval verification and D12 veto before any sensitive transition.
- EA validates and may further restrict; it cannot originate a signal, change strategy, increase risk or bypass MGX.
- Read-only telemetry and execution evidence return path must be implemented and tested before any command path is considered.
- MetaEditor compile and actual terminal/device tests are mandatory.
- No protocol design, source flag or CI test enables execution.

Preserve:
- MGX_EXECUTION_BUILD_ENABLED=false
- InpStartEnabled=false
- InpAllowNewEntries=false
- execution_allowed=false
- command=None

## 9. Architecture migration sequence

| Order | Work package | Exit evidence | Current assessment |
|---|---|---|---|
| A1 | Resolve D01–D12 and division identity conflict | Owner-approved canonical mapping; updated source/docs/tests and migration version | BLOCKED |
| A2 | Freeze canonical contracts and component ownership | Contract catalogue, dependency graph, no duplicate authority | PARTIAL |
| A3 | Finish one-core capability wiring | Every approved existing capability mapped to one typed adapter; single-core tests | PARTIAL |
| A4 | Complete evidence graph and quality propagation | Packet-to-source/dataset lineage; stale/invalid/conflict reasons in dossier | IN PROGRESS |
| A5 | Unify bounded workflow persistence | Clear transaction/idempotency/recovery boundaries across API and journals | PARTIAL |
| A6 | Implement specialist provider governance | Explicit provider registry, permissions, source checks, timeouts, failure tests | PARTIAL |
| A7 | Define and test read-only MT5 telemetry boundary | Versioned schema, authenticated producer, replay protection, terminal tests | NOT IMPLEMENTED end-to-end |
| A8 | Adapter-only EA architecture | No local strategy/order logic; source tests + MetaEditor/terminal evidence | BLOCKED |
| A9 | Production operations | backup/restore, signed builds, device tests, monitoring and owner acceptance | BLOCKED |

## 10. Explicit non-goals

This architecture work does not connect live market/news APIs, buy data, provision hosting, create a remote database, install a broker integration, publish a release, merge PR #245, enable order execution, or claim production readiness.

## 11. Architecture acceptance checklist

- [ ] One canonical department ID map approved and versioned.
- [ ] One MGXCore authority; no duplicate decision loop.
- [ ] Every registered capability has owner, contract, provenance and failure behavior.
- [ ] Every evidence packet's lineage survives central synthesis and journal persistence.
- [ ] Provider, agent and model statuses distinguish blueprint/source/CI/runtime/device/production.
- [ ] Independent D12 veto cannot be overridden by synthesis or majority.
- [ ] MT5 remains fail-closed and cannot originate a trade decision.
- [ ] Data rights, freshness and source authenticity are separately represented.
- [ ] Backup/restore and append-only integrity are tested.
- [ ] Device, terminal and release gates are evidenced independently from CI.
