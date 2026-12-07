# MGX Implementation Baseline & Integration Map

**Baseline:** 2026-12-05  
**Latest structural audit:** `docs/MGX_STRUCTURAL_AUDIT_2026-12-05.md`  
**Scope:** GitHub source, local/offline research runtime, control-center source management.  
**Execution posture:** Research and human-review only. Live orders are denied.

## Canonical components

| Component | Canonical implementation | Verified boundary |
|---|---|---|
| GFIMAC evidence contracts and fusion | `mgx/gfimac.py` | Typed records, provenance, source contracts, freshness, quality, contradiction handling; requires source-health evidence by default |
| MIEDS opportunity evaluation | `mgx/mieds.py` | Evidence-bound candidate ranking; source-health required by default; returns human-review candidates, not orders |
| Trading sessions | `mgx/session_calendar.py` | IANA zones, explicit holiday inputs, DST fold validation; no automatic official holiday feed or broker-clock mapping |
| Persistent source registry | `mgx/source_health.py` | Append-only revisions and observations, hash verification, point-in-time snapshots |
| Integrated local persistence | `mgx/integrated_store.py` | Phase 3 and source-health journals in one SQLite file; provider batch validation/persistence/replay; verified point-in-time GFIMAC/MIEDS wrappers; verified backup/restore |
| Control-center management API | `apps/control_center/backend/app.py` | Authenticated source catalogue, caller-reported health, admin-only validated batch ingestion, role-limited point-in-time replay and two-chain integrity routes |
| Phase 3 audit | `mgx/phase3_runtime.py`, `mgx/phase3_backup.py` | Local append-only hash chain and verified local recovery |

## Control-center API

- `GET /api/mgx/integrity`
- `GET /api/mgx/sources`
- `GET /api/mgx/source-health?as_of_utc=...`
- `GET /api/mgx/sources/{source_id}/history`
- `POST /api/mgx/sources` (admin only)
- `POST /api/mgx/sources/{source_id}/observations` (admin only)
- `POST /api/mgx/provider-batches` (admin only; validated, complete batches only)
- `GET /api/mgx/provider-batches?after_sequence=...&limit=...` (authenticated metadata; cursor advances over all journal event types and returns `next_after_sequence` / `has_more`)
- `GET /api/mgx/provider-records?as_of_utc=...` (admin/trader/analyst; viewer excluded)

The API is a local management interface. A health observation is operator-reported. It is not a server-side network probe or proof that a provider is connected. The API accepts no provider credentials and exposes no order endpoint.

## Required invariants

1. No source-less, unreviewed, stale, future-dated, disabled, conflicted or insufficient evidence is promoted to valid research.
2. GFIMAC and MIEDS callers use `MGXIntegratedStore` wrappers when persistent source-health state is required. Do not separately fetch registry and health state when point-in-time consistency matters.
3. Source-health success is not inferred from batch validation or successful persistence.
4. Risk and prop vetoes take precedence over session or opportunity scoring.
5. A candidate is not an executable signal. Human approval remains mandatory.
6. All API writes retain existing session, role and CSRF controls. Source mutation is admin-only.
7. Backups are verified and restored to new destinations; never overwrite existing data.
8. No CI run is described as a continuous production service, live market connection, broker connection, or MT5 terminal test.

## Integration gaps still open

- Migrate any future/new GFIMAC and MIEDS application callsites to `MGXIntegratedStore.fuse_evidence` and `MGXIntegratedStore.scan_opportunities`; current control-center API manages source state but does not yet expose a research-run endpoint.
- Read-only provider request/batch contracts now live in `mgx/provider_adapter.py`; validated batches persist in the canonical `MGXIntegratedStore` Phase 3 journal as `market_data_batch`. Replay is bounded by the requested as-of instant and the source revision known at that instant. This is caller-supplied normalized data only; no provider network client, scheduler, or connectivity claim exists. PR29–PR31 remain separate draft history and are not the adopted runtime.
- No live provider adapter, credential vault, automatic fetcher, scheduler, official holiday feed, remote backup target, external hash anchor, identity provider/MFA, broker account connection, or live order execution exists.
- Historical validation still requires trusted datasets, transaction-cost models, walk-forward and frozen out-of-sample runs, leakage controls and independent review.
- MT5 source validation in CI is not a MetaEditor compile or terminal/device test.

## Pull-request reconciliation map

- PR20 is merged and supplies the canonical GFIMAC foundation.
- PR21 is merged and supplies instrument registry/replay work.
- PR22 and PR23 are open Drafts with the same implementation head; PR24 contains the session-calendar integration changes. Keep the duplicate visible until an owner-approved disposition is applied.
- PR25 is the persistent source-health registry parent; PR27 is a separate GFIMAC health-gate branch; PR28 is the MIEDS health-gate branch used by the canonical integrated-store chain.
- PR26 is closed and unmerged; it is an alternate source-registry implementation, not the adopted canonical store.
- PR29–PR31 remain historical draft branches for a competing multi-file `MGXLocalStore` / provider-ingestion path; do not adopt them as a second source of truth.
- PR32 develops the single-file `MGXIntegratedStore` and verified integrated backup path.
- PR33 adds authenticated control-center APIs on top of PR32.
- PR34 reconciles read-only provider batch validation, persistence and point-in-time replay into `MGXIntegratedStore`; it is a Draft PR and is not merged.
- PR35's control-center provider-batch routes were ported onto the PR44 stack by PR45 to remove the incompatible base-branch dependency. PR45 remains Draft pending exact-head CI.
- Do not merge stacked/parallel PRs out of order. Reconcile duplicate/competing storage implementations first.

## Readiness labels

- **Source implemented:** code exists.
- **CI tested:** exact commit passed its CI workflow.
- **Local runtime tested:** not inferred from CI.
- **Provider connected:** false.
- **Broker/MT5 device tested:** false.
- **Production verified:** false.
- **Live execution enabled:** false.

This baseline is the source of truth for distinguishing architecture, source implementation, CI evidence and external operational dependencies.


## MIEDS → GFIMAC → Financial Research Gate (PR35 candidate)

- `mgx/research_pipeline.py` composes only MIEDS candidates with the canonical 16-engine financial research gate.
- `MGXIntegratedStore.evaluate_research_pipeline()` runs MIEDS using the store-owned source-health snapshot, then checks each candidate's typed GFIMAC fusion and ResearchPacket.
- Packet identity is pinned to exact instrument, entry timeframe, as-of timestamp, source IDs, evidence IDs and GFIMAC evidence hash.
- Only a clean GFIMAC `VALID` result without warnings, rejected records or conflicts can proceed. Conflict is `CONFLICTED_NO_TRADE`; missing/mismatched evidence is `INSUFFICIENT_DATA`.
- Canonical financial risk, prop, independent reviewer, strategy validation, cost, adversarial and audit gates remain authoritative.
- The report always requires human approval and always sets `execution_allowed=False`. No Account Survival account snapshot, broker adapter or order path is invoked.
- Focused tests cover missing inputs, evidence mismatch, GFIMAC conflict/warnings, risk veto, duplicate IDs and integrated store health ownership.
- [Research pipeline specification](MGX_RESEARCH_PIPELINE.md).


## Account Survival → MIEDS/GFIMAC → Financial Research (PR37)

- `mgx/research_pipeline.py` now accepts typed, provenance-bound `AccountRiskContext` records and applies the canonical `evaluate_account()` guard before the 16-engine financial research gate.
- `MGXIntegratedStore.evaluate_account_research_pipeline()` is the strict entrypoint: every MIEDS human-review candidate must have an account context. Missing context, invalid provenance, stale/future snapshot, unverified prop rules, drawdown breach, unhealthy state or non-healthy survival status fails closed.
- Account vetoes take precedence over a market packet that otherwise passes. Account source IDs, evidence IDs and SHA-256 dataset identity are retained in the report's account-risk evaluation.
- General research callers may still use the non-account pipeline; this is not account approval. The account context is caller-supplied, not fetched from a broker or independently authenticated.
- `TradePermissionGateway` is not invoked because no typed trade proposal exists in this research stage. No position size is authorized and no order path is added. Every result remains human-review-only and execution-disabled.
- Focused integration tests cover healthy context, missing context, drawdown veto, stale snapshot, malformed provenance, backward compatibility and the IntegratedStore strict entrypoint.


## Account decision audit persistence (PR38)

- `MGXIntegratedStore.persist_account_research_report()` stores the complete account-aware research outcome as one append-only `account_guard_decision` event in the canonical Phase 3 journal.
- Payload includes research disposition/reasons, human approval and execution flags, account ID when known, account source/evidence IDs, dataset hash, Account Twin and GuardResult.
- One report is one atomic journal append; caller-supplied event/idempotency IDs provide replay protection. The integrated journal is verified before and after persistence.
- Fail-closed results with missing or malformed account evidence are persisted with explicit null/empty fields, not silently omitted. General research reports without Account Survival evaluation are rejected by this persistence API.
- `actor_ref` is attribution only. The SQLite hash chain and append-only triggers are locally tamper-evident, not independently anchored or immutable against a privileged filesystem owner. External protected backup, signed identity and independent hash anchoring remain open.


## Account source registry binding (PR39)

- Strict account research now resolves each account source against one verified point-in-time `gfimac_snapshot_details()` result from the persistent registry.
- Every source must be registered, `REVIEWED`, include the `account_snapshot` data category, cover the exact account ID, and have `RECENT_SUCCESS_REPORTED` state at the research run's as-of instant.
- The exact source revision and caller-reported health state are included in the report and persisted account audit event. Missing/unreviewed/out-of-scope/stale/failed source states fail closed.
- The health result is operator-reported, not a network probe or proof of a live broker connection. Source review metadata is declarative; no provider adapter or authentication is implied.


## Offline strategy validation (PR40)

- `mgx/strategy_validation.py` validates typed caller-supplied historical trade results through chronological training/validation/OOS folds and a later frozen holdout.
- Strict feature-as-of timestamps, strategy/instrument identity, segment chronology, OOS ordering, trade-ID uniqueness, currency consistency, dataset hashes and finite full-cost accounting are enforced.
- Metrics deduct spread, commission, swap, funding, slippage and market impact; explicit policy thresholds govern sample counts, expectancy, profit factor and maximum drawdown.
- Multiple trials (`trials_tested > 1`) fail closed because a multiple-testing correction is not implemented.
- Strict account-aware research requires a matching `StrategyValidationReport` and report hash pinned into `ResearchPacket.strategy_validation_hash`. The report is persisted with the account risk audit.
- This is not a market-data backtester, broker fill simulator, signed approval or proof that the frozen holdout was never accessed. Report SHA-256 integrity is not a digital signature. No live trading authority is created.


## Pre-trade council integration (PR41)

- Strict account-aware research now requires a `PreTradeCouncilEnvelope` generated by the canonical 16-seat council and independent risk review.
- The envelope is recomputed and hash-checked, then pinned to the exact opportunity ID, instrument, timeframe, side, as-of timestamp, market source/evidence sets and GFIMAC evidence hash.
- `ResearchPacket.pre_trade_council_hash` binds the research packet to the council envelope. Missing, modified, mismatched, WAIT, NO_TRADE or risk-blocked council outcomes cannot reach human-review readiness.
- The complete envelope (proposal, 16 opinions, independent risk review, result and report hash) is stored with the account and strategy validation audit.
- Identity fields are caller-supplied strings, not authenticated human identities. Role opinions are supplied outputs, not proof of active AI agents. Hashing provides integrity linkage, not a digital signature. Execution remains disabled.


## Account sizing and pre-trade permission (PR42)

- Strict account-aware research now requires `AccountTradeRequest` with the canonical Account Survival `TradeProposal`, `PositionSizeRequest`, explicit account risk cap, remaining portfolio risk and emergency-lock state.
- Position sizing uses the existing Account Twin and GuardResult; the trade proposal is cross-checked against the sizing request for stop distance, value per price, transaction costs, margin and individual costs.
- The existing `TradePermissionGateway` returns APPROVED, APPROVED_WITH_LIMITS, WAIT, BLOCKED, EMERGENCY_LOCK, RULE_UNVERIFIED or INSUFFICIENT_DATA. Only the first two continue, and even then the final research state remains human-review-only.
- Maximum permitted volume and the permission decision are persisted in the account audit event. No order is sent.
- Gateway idempotency is in-memory per evaluation only; emergency-lock state is caller supplied, not a global synchronized kill switch. No live broker account connection or execution adapter exists.


## Prop rule provenance gate (PR43)

- Strict PROP account research now requires a separate registered source declaring `prop_rules`.
- The source must be REVIEWED, cover the exact firm, match the PropRuleSet official URL and reviewed/retrieved timestamp, and have RECENT_SUCCESS_REPORTED health at the evaluation cutoff.
- Rule source revisions, health states and validation reasons are included in the report and persisted audit.
- Missing or mismatched rule source provenance blocks with `BLOCKED_BY_PROP_RULES`.
- Health and review remain operator-reported/declarative; URL matching does not prove official content retrieval or a cryptographic signature. No crawler/provider connection is implemented.


### Provider batch pagination correction (PR46)
- Provider-batch list pagination is explicitly based on the canonical Phase 3 sequence, not the filtered market-data subset.
- Each response exposes `next_after_sequence` and exact `has_more`, determined by a one-event look-ahead; a page with no market batches can still advance the journal cursor. The API page limit is 1–999 to preserve the look-ahead bound.
- Compatibility wrapper `list_provider_batches()` remains available for existing internal callers.
- Regression tests interleave non-market events before and after a market batch and verify every page boundary.


## Persisted evidence intake and MIEDS opportunity assembly (PR47/next stack)

- `mgx/persisted_evidence_intake.py` selects point-in-time journal-persisted
  records by explicit symbol, asset class, market scope and categories; source
  registry, health and revision come from one store-owned snapshot. GFIMAC
  fusion is invoked through `MGXIntegratedStore.fuse_evidence`, which owns
  source-health inputs. It does not accept caller-supplied raw records.
- `mgx/mieds_opportunity_builder.py` binds an analyst-authored hypothesis to
  accepted record IDs, reconstructs supporting and counter-evidence from
  persisted records, requires an explicit IANA session calendar, and calls the
  store-owned MIEDS scanner.
- These components do not derive missing prices, create automatic strategy
  scores, or grant execution authority. The caller still supplies the
  hypothesis, entry map, score, risk/prop states and trigger confirmation.
- `READY_FOR_ANALYST_ASSEMBLY` and `CANDIDATE_FOR_HUMAN_REVIEW` are research
  states only. Human review remains mandatory; execution remains denied.
- No live data provider, scheduler, broker/account connection, external
  identity, external backup, or MT5 terminal validation is implied.


## Offline bid/ask fill simulation (next stack after MIEDS opportunity assembly)

- `mgx/offline_fill_simulator.py` converts explicit analyst trade plans and
  caller-supplied historical bid/ask OHLC bars into `StrategyTradeResult`
  records for the existing walk-forward/frozen-holdout validator.
- It enforces post-signal bar timing, one immutable dataset revision,
  chronological non-overlapping bars, explicit bid/ask spread, commission,
  slippage, impact, swap and funding costs.
- Ambiguous OHLC stop/target bars resolve stop-first; stop gaps receive adverse
  open fills and target gaps receive no price improvement.
- This is a conservative OHLC research model, not tick-accurate broker
  simulation. Partial fills, depth, queue, latency, re-quotes and broker
  rejections remain unmodeled. No live orders or provider access are added.



## Persisted technical hypothesis generation (PR50 candidate)

- `mgx/technical_hypothesis_generator.py` derives confirmed swing-break research hypotheses from GFIMAC-fused, journal-persisted OHLC candle records only.
- It requires a `READY_FOR_ANALYST_ASSEMBLY` snapshot, a clean `VALID` fusion, exact manifest/accepted-record agreement, one candle per timestamp, one timeframe, and no records beyond the snapshot cutoff.
- A bullish/bearish hypothesis requires a close to cross a swing high/low whose pivot confirmation occurred strictly before the breakout candle. Supporting evidence IDs bind the pivot candle, pivot confirmation candle and breakout candle.
- The output has no entry map, stop, target, score, probability, counter-evidence claim, position size or risk approval. Counter-evidence remains explicitly unassessed and must be completed by analyst/council review.
- This is a technical hypothesis generator, not a complete MIEDS opportunity builder, strategy backtest, trade signal, or autonomous agent. Human review remains mandatory and execution remains disabled.
- Only confirmed swing breaks are covered. FVG, Fibonacci, Gann, VWAP, order flow, volume profile, news, fundamentals and multi-timeframe confluence remain unimplemented.
- No live provider, scheduler, UI, broker, account connection or order path is added.



## Persisted technical research pipeline (PR52 candidate)

- `mgx/technical_research_pipeline.py` connects `MGXIntegratedStore.load_provider_records` → point-in-time `build_persisted_evidence_snapshot` → store-owned GFIMAC source-health/fusion → confirmed swing-break hypothesis generation.
- Non-ready snapshots return their explicit BLOCKED/INSUFFICIENT_DATA/WAIT disposition with no hypotheses; only clean GFIMAC-accepted OHLC evidence reaches structure analysis.
- MIEDS conversion requires the exact generated hypothesis object and an analyst-authored Opportunity draft. Instrument, direction, setup type, opportunity ID, timeframe and invalidation condition must match exactly.
- The analyst must provide an explicit entry map, trigger state, all generated supporting record IDs, counter-evidence record IDs and an explicit `counter_evidence_reviewed=True` attestation. Evidence is rebuilt only from the same persisted snapshot.
- Reviewer reference is attribution only, not authenticated identity. The MIEDS session/source-health scan result is not financial/account approval; downstream canonical research, Account Survival, prop, strategy, independent council and human gates remain mandatory.
- Persistence appends one idempotent Phase 3 analysis_run event containing the DISCOVERED lifecycle transition and counter-review attestation together with reviewer attribution, evidence IDs, snapshot cutoff and GFIMAC evidence hash. This avoids splitting the audit across non-atomic writes. No order, signal authorization or live execution is created.
- No live provider, scheduler, broker, account connector, UI or authenticated reviewer is added.

## Financial research gate evidence binding (PR53 candidate)

- The canonical `evaluate_research_gate` now requires both
  `strategy_validation_hash` and `pre_trade_council_hash` to be valid
  64-character hexadecimal SHA-256 references before a packet can reach
  `READY_FOR_HUMAN_REVIEW`.
- Missing or malformed references fail closed as
  `INSUFFICIENT_DATA`; prop-rule and risk vetoes retain their higher blocking
  precedence.
- These hashes are evidence references, not digital signatures. This check
  does not independently retrieve or authenticate the referenced reports,
  prove reviewer identity, or replace source-health and identity/MFA gates.
- When typed strategy-validation or pre-trade council stages are enabled
  in the orchestrator, their reports must pass integrity and identity checks,
  and the packet hashes must match the exact report hashes. When those optional
  typed stages are not enabled, the packet still needs explicit hash references;
  those references alone do not authenticate or retrieve report contents.
- Account, risk, prop, GFIMAC and typed-review checks retain their existing
  configured precedence. A human-review disposition is not an approval to trade.
- Human approval remains mandatory and execution remains disabled.

- The MIEDS-to-financial research orchestrator now fails closed if either
  mandatory typed stage is disabled: strategy validation and pre-trade council
  must both be explicitly enabled and provide verified typed reports before
  the final financial gate is evaluated. Missing stage activation or missing
  report yields `INSUFFICIENT_DATA`.
- Typed report verification recomputes deterministic report integrity and pins
  each report to the opportunity, instrument, timeframe/as-of and evidence
  manifest. These hashes are not digital signatures and do not authenticate
  the human identities behind reviewer references.

## Persisted final research-gate decisions (PR54 candidate)

- `MGXIntegratedStore.evaluate_research_pipeline` now requires typed strategy
  validation and pre-trade council report maps; absent maps become empty maps
  and fail closed at the corresponding mandatory stage.
- `persist_research_pipeline_report` appends one idempotent
  `research_gate_decision` event to the canonical Phase 3 journal. Blocked
  outcomes can be persisted without review reports so missing-evidence vetoes
  remain auditable.
- A `READY_FOR_HUMAN_REVIEW` report cannot be persisted unless both typed
  reports are present, pass deterministic integrity verification, and the
  strategy/council opportunity identity, instrument and as-of references agree.
- Persisted payloads contain decision metadata and report hashes, not raw market
  bars or full reviewer dossiers. `actor_ref` remains attribution only.
- This remains a local SQLite hash-chain journal. It is not external immutable
  storage, authenticated human approval, live market data, or execution authority.

## Research-gate audit read API (PR55 candidate)

- Added read-only `GET /api/mgx/research-gate-decisions` for authenticated
  admin, trader, analyst and viewer roles.
- Pagination advances over the canonical Phase 3 journal sequence, including
  intervening non-research events; `has_more` uses one-event lookahead.
- Response is intentionally redacted: opportunity/disposition/reasons and
  strategy/council report hashes are exposed, while account IDs, raw source IDs,
  evidence IDs and full report payloads are omitted.
- Invalid pagination returns HTTP 400; unavailable or invalid journal state
  returns HTTP 503. Viewer access is read-only.
- This is a local Control Center API surface, not a hosted/always-on service.

