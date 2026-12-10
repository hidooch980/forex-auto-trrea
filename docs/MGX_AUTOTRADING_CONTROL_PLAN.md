# MGX Auto-Trading Control Plan

**Status: APPROVED AS A PRODUCT REQUIREMENT; NOT IMPLEMENTED AS AN ORDER PATH.**  
**Current release posture: READ-ONLY / EXECUTION DISABLED.**

## 1. Product decision

Add Auto Trading as a first-class capability inside **Meta MGX 5**, using the existing single MGX Core and the existing primary MT5 EA adapter. Do not create a second EA, a second decision engine, or a parallel trading core.

- **MGX Core** remains the only authority for research synthesis, decision proposals, account policy, risk permission, compliance veto, and order lifecycle state.
- **Meta MGX 5** is the owner-facing control center for monitoring, configuration, approval, pause, emergency stop, and audit review.
- **MT5 EA** remains a constrained terminal adapter. It reports broker/terminal facts and, only in a separately approved future release, consumes authenticated Core instructions.
- **Windows Gateway** is a transport/security boundary only; it must not make trading decisions or grant trading authority.

## 2. User-visible operating modes

The future control center may expose these explicit modes:

1. **MONITOR_ONLY** — read-only monitoring; no order submission.
2. **OWNER_APPROVAL** — Core may prepare a proposal; a specifically authenticated owner approval is required for each order or explicitly bounded batch.
3. **AUTO_DEMO** — automatic execution only on an explicitly bound broker demo account, after all release and account gates pass.
4. **AUTO_REAL** — disabled by default and unavailable until a separate live-trading release review and explicit per-account owner authorization.

A mode label is configuration intent, not proof that the mode is operational. The UI must show the verified runtime state separately.

## 3. Mandatory fail-closed authorization chain

An order may be considered only when every condition below is independently true:

- The Core decision is fresh, evidence-backed, conflict-checked, and bound to the exact instrument and account.
- The message is authenticated and integrity-protected; schema validity alone is never authority.
- Account, broker server, terminal instance, account type, and contract version match the owner-approved binding.
- Nonce, expiry, monotonic sequence, idempotency key, and persistent replay checks pass.
- Independent risk and compliance gates both approve; either may veto.
- Account/prop rules, daily loss, equity drawdown, aggregate risk, exposure, concentration, correlation, margin, spread, costs, session, and broker constraints pass.
- A durable order-intent record is committed before submission.
- The lifecycle reconciler can resolve accepted, rejected, partial-fill, timeout, disconnect, restart, and ambiguous broker outcomes without blind resubmission.
- The owner kill switch is healthy and no pause, stale-data, integrity, health, or emergency lock is active.

Any missing, stale, contradictory, unverifiable, or unavailable input results in **WAIT / NO TRADE**. There is no local EA strategy fallback.

## 4. Required safety controls

- Default all execution flags to false.
- No automatic mode may self-enable after install, update, restart, account change, or terminal discovery.
- Account authorization is per exact account + broker server + terminal identity; never infer permission from a matching login alone.
- AUTO_DEMO and AUTO_REAL require separate explicit owner authorization and separate release gates.
- Real-account activation must be a deliberate owner action after a clear risk disclosure; it cannot be bundled with an update or a general feature toggle.
- Emergency stop must block new entries immediately; behavior for existing positions must be separately configured, tested, and never falsely described as guaranteed liquidation.
- Audit every proposal, approval, veto, mode change, order intent, broker response, reconciliation, pause, and emergency-stop event.
- Secrets are provisioned by the owner through a secure local flow; never generate or commit production secrets.

## 5. Implementation stages and acceptance evidence

| Stage | Deliverable | Acceptance evidence | Current status |
|---|---|---|---|
| A0 | Product/authority contract | Reviewed plan and unchanged execution locks | Specified in this document |
| A1 | Secure Windows Gateway identity, key storage, ACL, authenticated bounded IPC | Windows CI tests for DPAPI, ACL/SID, process identity, atomicity, nonce/expiry/replay, crash recovery | Not implemented |
| A2 | Nonblocking EA telemetry client | Source tests plus Windows/MT5 bounded-I/O verification; telemetry only | Not implemented |
| A3 | Core-owned decision and authorization pipeline | Tests for evidence freshness, account binding, risk/compliance veto, owner approval, kill switch | Partial Core research exists; execution authorization not implemented |
| A4 | Order-intent and lifecycle reconciliation | Idempotent state machine and tests for partial fill, timeout, disconnect, restart, ambiguous response, duplicate prevention | Not implemented |
| A5 | Demo-only release | Exact MetaEditor compile, Strategy Tester evidence, broker demo forward tests, independent review | Not started; no orders permitted in current phase |
| A6 | Separate real-account release | New risk/security review, owner-signed per-account authorization, verified broker behavior and rollback/stop plan | Prohibited until separately approved |

No stage may be marked complete based only on documentation, schema validation, Python tests, or a Windows wrapper build.

## 6. Current hard locks

Keep these values unchanged until the relevant future release gates are satisfied:

- `MGX_EXECUTION_BUILD_ENABLED=false`
- `InpStartEnabled=false`
- `InpAllowNewEntries=false`
- `execution_allowed=false`

Do not add an executable order message type to the current read-only envelope or telemetry protocol. Do not add CSV, unauthenticated JSON, localhost HTTP, or shared-file polling as an authority channel.

## 7. Known blockers and risks

- No authenticated live Core↔EA transport is implemented.
- The current MT5 telemetry work is a payload validator, not a live exporter or transport.
- The EA currently reports `MGX_COMMAND_CHANNEL_NOT_IMPLEMENTED` and returns fail-closed; dormant legacy local strategy/order helpers must remain unreachable and be removed only after call-graph review and tests.
- Cross-terminal and cross-account portfolio exposure aggregation is not yet proven.
- Ambiguous broker-response reconciliation is incomplete.
- Exact MetaEditor compilation, Strategy Tester runs, and broker demo verification have not been performed on the current release.
- A successful Windows engineering build creates the control-center executable; it does not compile or validate MQL5.

## 8. Reporting rule

Every status report must distinguish **Specified**, **Source Implemented**, **CI Tested**, **MetaEditor Compiled**, **MT5 Tested**, **Demo Verified**, and **Production Verified**. Never convert one status into another. Overall MGX progress remains **UNASSESSED** until a weighted deliverable inventory and evidence are available.
