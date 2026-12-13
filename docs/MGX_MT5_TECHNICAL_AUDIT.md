# MGX MT5 Technical Audit — Post-remediation source review

## Scope and evidence boundary

Reviewed the current branch source for `mt5/Experts/MGX_Risk_Manager.mq5`, its Python source-contract tests and its local-only documentation. This is a source review only. It is not a MetaEditor compile, Strategy Tester run, broker-demo test, device test or financial-performance assessment.

## Implemented source controls

- Two independent entry inputs default to false; chart runtime switch and MT5 terminal/account permissions are additional gates.
- Same-terminal shared pause state is keyed by account login + Magic Number and fails closed if absent.
- Daily equity baseline, peak drawdown state, total-position cap, daily entry count and aggregate open SL risk are shared across symbols for the same account + Magic Number.
- A short-lived atomic Global Variable mutex serializes entry checks between chart instances sharing the same account + Magic Number.
- Processed-bar timestamp and per-bar request intent persist in terminal Global Variables to suppress duplicate sends for the same symbol/timeframe bar after restart.
- Initial risk is stored by position identifier so R-multiple calculations do not use the moving SL after break-even/trailing. Missing state is logged and falls back to current SL distance.
- Aggregate open SL risk is estimated in account currency with `OrderCalcProfit`, including projected risk for the proposed new order; a matching-Magic position without an SL or an uncalculable risk blocks new entries.
- Local CSV audit records order intents/results, deal events, risk locks, pause changes and SL changes. Files remain in the local terminal's `MQL5/Files`.
- Price normalization uses symbol tick size; entry and SL-modification distance checks consider broker stops and freeze levels.
- Partial-fill retcodes are recognized; order/deal events are logged through `OnTradeTransaction`.
- No HTTP, WebRequest, sockets, hosted API, VPS dependency, martingale or grid recovery logic is present.

## Remaining findings

### F-01 — Risk aggregation boundary
**Severity:** High  
Risk is shared only inside one MT5 terminal for one account login and one Magic Number. Manual positions, other Magic Numbers, other terminals/devices and other MT5 installations are not included. No cross-terminal portfolio coordinator exists.

### F-02 — Initial-risk recovery is best-effort if local state is missing
**Severity:** Medium  
Initial risk is persisted by position identifier and recovered on trade-deal events. If terminal Global Variables are manually deleted or unavailable after an abnormal sequence, fallback uses the current stop distance; the original R baseline may not be reconstructable.

### F-03 — Uncertain broker response reconciliation is incomplete
**Severity:** High  
A persistent request intent per symbol/timeframe bar, last-bar persistence and an atomic same-terminal mutex reduce routine duplicate submissions. Shared pause and risk limits are rechecked while holding the mutex. They do not prove whether a broker accepted an order after a timeout or ambiguous server response. The operator must reconcile orders, positions, deals and history before any manual retry. A complete request-state machine is still required.

### F-04 — Broker constraints are source-implemented but not broker-verified
**Severity:** High  
Tick-size normalization and stops/freeze-level checks are present. Trade mode and filling policy are inspected/configured. Broker-specific execution modes, dynamic stop levels, requotes, gaps, partial fills and freeze behavior still require MetaEditor and demo testing.

### F-05 — Daily loss / drawdown lock does not liquidate open positions
**Severity:** Medium  
By design the lock blocks new entries and continues protective position management. It does not automatically close open positions. This must not be described as a hard liquidation guarantee.

### F-06 — Portfolio exposure model remains incomplete
**Severity:** High  
Aggregate open stop-risk is estimated for positions with this Magic Number using broker profit conversion. Currency exposure, correlation, concentration, manual trades and other Magic Numbers are not included.

### F-07 — Local persistence is not cross-device or tamper-proof
**Severity:** Medium  
Global Variables and CSV audit files are local to the MT5 terminal installation. They are not cryptographically immutable, remotely backed up or synchronized. A terminal migration needs an explicit backup/restore procedure.

### F-08 — Strategy performance has not been validated
**Severity:** High  
EMA/RSI/ATR is a transparent baseline only. No Strategy Tester, out-of-sample, walk-forward, costs, demo forward or independent profitability evidence is attached.

## Release decision

**NOT READY for live trading.** Source safeguards have improved, but compilation and broker execution remain unverified. Keep both new-entry inputs false and keep live trading disabled until all release gates pass.

## Remaining implementation / verification order

1. Run latest GitHub Actions source tests and inspect the source ZIP artifact.
2. Compile exact branch commit in MetaEditor; fix every compiler error and review warnings.
3. Run Strategy Tester across symbols/timeframes with spread, commission, swap and slippage assumptions.
4. Demo-test netting/hedging, partial fills, ambiguous responses, restarts, disconnections, daily rollover, stop/freeze constraints and cross-chart concurrency.
5. Complete broker order-state reconciliation and account/currency/correlation exposure controls.
6. Independent security and risk review.
7. Only then consider a separately approved release; never auto-enable live trading.

## 2026-12-10 — MGX Core / MT5 integration audit (repository evidence)

This section supersedes any ambiguous interpretation of the word "integrated". The audit inspected the current PR branch, the complete 2,949-line `MGX_Risk_Manager.mq5`, the shared contract registry, envelope validator, lifecycle include, source tests, workflow and the central-authority contract.

### Integration verdict

**Architecture aligned; runtime integration NOT IMPLEMENTED.** The MT5 EA is assigned the constrained-adapter role in `mgx/contracts/registry.json`, but the repository does not contain a running authenticated Core↔EA transport or a command/acknowledgement implementation. The envelope validator deliberately returns messages as UNVERIFIED / NOT_AUTHORIZED. The envelope schema has no executable order message type. Therefore, a schema or registry declaration must not be reported as a working integration.

### Evidence-backed component map

| Component | Current evidence | Status |
|---|---|---|
| `mt5/Experts/MGX_Risk_Manager.mq5` | 2,949-line terminal EA; risk-state, panel, local journal and broker-observation code; `OnTick` returns without invoking local signal/order/position-management paths | Source Implemented; CI Source Tested |
| `mt5/Include/MGX_Order_Lifecycle.mqh` | Local durable lifecycle journal; not connected to MGX Core's authoritative lifecycle/reconciliation service | Local-only |
| `mt5/Experts/MGX_TITAN_FX_Collector.mq5` | Separate read-only quote collector writing local CSV | Source Implemented; separate adapter |
| `mt5/Experts/MGX_OHLC_ClosedBar_Exporter.mq5` | Separate closed-bar exporter writing local CSV | Source Implemented; separate adapter |
| `mgx/contracts/registry.json` | Declares Core, Desktop, Mobile and EA roles plus seven contract schemas | Contract registry only |
| `mgx/contracts/message_envelope.py` | Structural, identity and freshness checks; explicitly does not authenticate, authorize, persist replay state or authorize trading | Validator only |
| `mgx/contracts/envelope_replay_store.py` | Local persistent replay/sequence guard | Local component; not wired to EA transport |
| Core research / risk / MIEDS | Python modules and tests exist | No end-to-end EA command producer demonstrated |
| EA acknowledgement → Core reconciliation | No authenticated transport/consumer path demonstrated | Not Implemented |

### EA source findings

1. The only main EA candidate in this branch is `MGX_Risk_Manager.mq5`; the other two Expert files are standalone telemetry exporters/collectors, not the unified MGX EA.
2. The main EA still contains legacy local EMA/RSI/ATR indicator handles and local `PlaceEntry` / `ManagePositions` implementations. The current `OnTick` explicitly returns before those paths; they are dormant technical debt, not MGX-connected functionality.
3. `OnChartEvent` blocks manual toggle/close actions and records a blocked-action audit event. The panel is not a command interface to MGX Core.
4. The EA logs `MGX_COMMAND_CHANNEL_NOT_IMPLEMENTED`; this is an explicit runtime diagnostic, not merely a documentation caveat.
5. The EA's local risk and lifecycle journal are not the MGX-wide portfolio/risk authority. Their scope and durability limits remain as documented above.
6. Existing CI validates source contracts and Python tests. It does not compile MQL5, execute MetaTrader, connect an EA to Core, or validate broker behavior.

### Mandatory integration work — ordered, no independent core

- **I0 — Remove dormant autonomy:** remove obsolete local signal generation, indicator initialization and local order-submission/position-management code after dependency review; keep the EA as telemetry + constrained adapter only.
- **I1 — Shared transport:** implement one local-only, authenticated, integrity-protected and atomic Core↔EA transport. Plain CSV, unauthenticated JSON, a shared boolean or a schema-valid envelope is not trusted authority.
- **I2 — Trust and replay:** bind every message to exact account fingerprint, broker server, terminal instance, contract version, expiry, nonce, sequence and idempotency; authenticate sender and integrity before any message can affect terminal state.
- **I3 — Core decision producer:** connect the existing MGX research, MIEDS, account/prop policy, portfolio risk and independent compliance veto into one Core-owned decision pipeline. EA must not synthesize or modify a decision.
- **I4 — EA adapter:** consume only a Core-authenticated decision; report terminal facts and acknowledgements to Core. For the current release, accept telemetry/status only and reject all execution actions.
- **I5 — Single lifecycle authority:** reconcile broker orders, deals and positions in MGX Core; EA local journal is evidence/cache only. Resolve CSV/JSONL and schema mapping gaps explicitly.
- **I6 — Verification:** add protocol integration tests for invalid MAC/signature, stale/future message, wrong account/server/terminal, replay, duplicate, sequence rollback, crash/partial write, restart, concurrent consumers and Core disconnect. Then compile in MetaEditor and run terminal/Strategy Tester checks when Windows is available.

### Current safety decision

No order path is to be enabled as part of this integration work. Preserve:
- `MGX_EXECUTION_BUILD_ENABLED=false`
- `InpStartEnabled=false`
- `InpAllowNewEntries=false`
- `execution_allowed=false`

Do not remove the lock or add a permissive fallback merely to make a demonstration work. A completed source bridge is not a compiled or broker-verified release. PR #245 remains Draft and unmerged.

## 2026-12-10 — Read-only MT5 telemetry contract increment

Added and registered two strict V1 schemas:

- `mgx/contracts/mt5_account_snapshot_v1.schema.json`: read-only account/terminal snapshot; uses an opaque account fingerprint, excludes raw login/password/API-key fields, records margin model and observed positions, and fixes trust to UNVERIFIED with execution authority MGX_CORE_ONLY.
- `mgx/contracts/mt5_ingest_receipt_v1.schema.json`: MGX ingestion outcome with source hash, row counts, checkpoint and ACCEPTED/QUARANTINED/REJECTED status; it cannot represent an order command.

The registry and `mt5/tests/test_mgx_ea_contract_schemas.py` now require both schemas and assert their non-authoritative shape. These are **contract definitions only**: no EA snapshot writer, authenticated transport, receipt publisher/consumer, or runtime integration has been implemented by this increment. GitHub Actions/check-runs had not appeared for the latest head when checked, so this change is not reported as CI-tested. The EA's existing execution locks remain unchanged and closed.

## 2026-12-10 — Core-side MT5 account snapshot ingestion (source implementation)

Implemented the first Core-side consumer for the V1 read-only account snapshot contract:

- `mgx/mt5_snapshot_ingest.py` validates exact top-level and position field sets, timestamp format, identifiers, numeric finiteness/ranges, position counts, account/margin modes and fixed non-authoritative trust fields.
- Input is explicit JSONL file ingestion only; file size is bounded to 64 MiB and each line to 1 MiB. No socket, HTTP listener, polling daemon, or broker connection is created.
- Valid snapshots are appended to the existing MGX Phase 3 journal as `account_twin_snapshot` events. The journal's idempotency key scopes the snapshot by terminal, opaque account fingerprint and sequence. Batch-local monotonicity and persisted per-stream sequence heads across importer invocations are checked by scanning the append-only journal.
- The result emits the registered V1 ingestion receipt; empty batches are rejected. The CLI is `python -m mgx.import_mt5_account_snapshots --jsonl <file> --journal <existing-journal> --core-instance-id <stable-id>`.
- Tests cover valid ingest, replay idempotency after restart, batch sequence rollback, cross-invocation stale-sequence rejection, account scope, unknown/raw-login fields, non-finite numbers, position count mismatch, authority lock, empty input and oversized lines.

**Important boundary:** this consumer does not establish that the producer is MT5 or authenticate the claimed broker, terminal or account identity. `trust_status` remains `UNVERIFIED`; a local JSONL file can be forged or replaced. It is not a secure live Core↔EA channel, enforces cross-invocation sequence monotonicity for the offline single-writer importer, but this check is not an atomic multi-process transport-level replay guard. It does not create an order/command pathway. The EA has not yet been modified to emit this account snapshot JSONL. CI and runtime results must be checked on the current PR head before calling this source implementation tested.

Implementation follow-up: the importer is available through `mgx/import_mt5_account_snapshots.py` and validates a complete JSONL batch before ingesting it. It rejects files above 64 MiB, lines above 1 MiB and batches above the configured row limit rather than silently truncating them. Account/terminal idempotency scope is represented by a SHA-256 digest; the original opaque fingerprint and terminal ID remain in the journal payload. Multi-account receipts deliberately report checkpoint `0` because one scalar checkpoint cannot safely represent multiple independent account streams. The receipt's source ID is deterministic for the file batch when the file contains multiple snapshots. These are source-level safeguards; no live producer or authenticated transport exists.


## 2026-12-10 — MT5 account identity and local Gateway architecture decision

Added `docs/MGX_MT5_IDENTITY_AND_LOCAL_GATEWAY_DESIGN.md` as an explicit design gate:

- The EA must not generate the account fingerprint with an unkeyed hash or contain a reusable secret in its inputs/source/files.
- A future local Gateway owns a device-scoped HMAC-SHA-256 key protected by Windows DPAPI; raw login is transient input to local fingerprint derivation only.
- The proposed EA boundary is an owner-SID-restricted Windows named pipe with process and owner-approved terminal binding, fresh challenge, replay protection, bounded messages and audit events.
- This is a proposed architecture only. MQL5 named-pipe compatibility, process binding and Windows ACL behavior have not been verified in MetaEditor/runtime.
- V1 JSONL remains UNVERIFIED. A future Core-verified attestation contract is required before any telemetry can be labeled authenticated.
- Missing Gateway, pairing, key, valid attestation, fresh nonce or monotonic sequence must fail closed. No fallback to plain files, unauthenticated localhost HTTP, or unkeyed hashes.
- No EA source, production key, Gateway, live transport, or order path was added by this design increment.

The Python CI run `48588887464` completed successfully, including the MGX MT5 EA source-safety contracts and the full listed Python test steps. The Windows engineering build run `48588807147` completed successfully, including launcher/updater source tests and artifact checksum verification. These results do not compile MQL5 or validate the proposed Gateway on a Windows terminal.


## 2026-12-10 — Account fingerprint primitive (not yet a Gateway)

- Added a pure HMAC-SHA-256 account fingerprint primitive in `apps/control_center/desktop/mt5_identity_primitives.py`.
- Canonical encoding is domain-separated and length-prefixed; broker-server spelling is preserved exactly, account login is accepted only as a 1–20 digit string, and Unicode control characters / oversized identifiers are rejected.
- Deterministic HMAC and input-validation tests are in `apps/control_center/tests/test_mt5_identity_primitives.py`.
- The Windows engineering workflow now runs the focused HMAC primitive test. The full Control Center suite also discovers it.
- This primitive does not generate or protect keys, read terminal data, authenticate a producer, or establish a Gateway. No DPAPI custody, owner pairing, named pipe, process/terminal binding, Core attestation verification, or EA exporter exists yet.
- Fingerprint keys must be purpose-specific and must not be reused as message-attestation keys. The deterministic test key is public fixture material only.
- Latest Python and Windows CI runs for these changes are in progress; no result is claimed yet.


## 2026-12-10 — Focused EA call-graph and legacy-path review

Reviewed the current `MGX_Risk_Manager.mq5` source around `OnTick`, `PlaceEntryUnderLock`, `PlaceEntry` and `ManagePositions`:

- `OnTick` refreshes local risk state and the panel, emits `MGX_COMMAND_CHANNEL_NOT_IMPLEMENTED` once, then returns. It does not call `GetSignal`, `PlaceEntry`, `ManagePositions` or `IsNewBar`.
- `PlaceEntryUnderLock` has an explicit `MGX_EXECUTION_BUILD_ENABLED=false` early return before broker order preparation/submission.
- `ManagePositions` has an explicit compile-constant guard and returns before reading or modifying positions.
- `PlaceEntry` remains in source and can reach `PlaceEntryUnderLock` if called by future code; it is currently unreachable from `OnTick`. This is dormant legacy code, not a Core adapter. It should be removed only in a dedicated cleanup after the full call graph and lifecycle dependencies are reviewed.
- `CTrade` buy/sell code and order lifecycle routines remain present in the source file. Their presence is not evidence of an active path or a working Core connection.
- Added source-regression tests to assert the `OnTick` no-op boundary and the independent execution guards on the dormant helpers. These tests are static source checks, not MQL5 compilation or terminal execution.

**Current integration state:** HMAC identity primitive + offline UNVERIFIED snapshot importer exist; Gateway, DPAPI key custody, EA exporter, authenticated transport, Core attestation verification and live receipt loop remain NOT IMPLEMENTED. No code change in this increment enables execution or changes the EA source.

**Verification boundary:** Python checks on the preceding HEAD `bebddb079195dfe27fafd4a79bbf8a8fabf1262e` succeeded. The tests added in this increment require a new CI run. MetaEditor compile and Windows terminal verification remain NOT RUN.

## 2026-12-10 — Bounded read-only MT5 telemetry payload contract

Added `mgx/contracts/mt5_telemetry_payload.py` and focused tests in `mgx/tests/test_mt5_telemetry_payload.py`. This is a Python validator module, not a JSON Schema entry, so the shared JSON Schema registry remains unchanged.

- The payload is a strict allowlist for one timestamped account snapshot, bounded position list (maximum 500), and bounded quote list (maximum 2,000).
- Account state carries balance/equity/margin/free margin, currency, leverage, margin model, trade mode and boolean terminal/account permission observations. These are observations only, not authorization.
- Position records are scoped by broker ticket and position identifier; quote records require finite positive bid/ask and reject crossed quotes. Duplicate identities/symbols are rejected.
- Numeric values must be finite and correctly typed; booleans are not accepted as numbers. Timestamps must be timezone-aware, fresh, and not materially future-dated.
- Exact field sets reject raw login/password, unexpected broker credentials, order requests, execution permission, and owner-approval fields. The payload does not contain a command type or an execution pathway.
- The validator is Core-side structural/freshness validation only. It does not authenticate the EA or Gateway, prove account/terminal identity, persist replay state, or elevate trust. The outer shared message envelope remains `UNVERIFIED` / `NOT_AUTHORIZED`.

**Integration boundary:** No MQL5 payload exporter, named-pipe transport, authenticated Gateway session, or live Core ingress/acknowledgement loop was added. This is the data contract and validator needed before connecting the existing EA. It does not make the EA integrated or change the execution locks.

**Verification:** Focused Python tests were added, but no CI run had yet been observed for the new commits at the time this note was authored. MetaEditor compilation and MT5 terminal testing remain NOT RUN.
