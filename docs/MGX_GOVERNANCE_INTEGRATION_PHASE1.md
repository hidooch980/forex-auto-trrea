# MGX governance integration — phase 1

**Status:** stronger policy primitive implemented and unit-tested; application-wide integration remains open.
**Scope:** research-only. Live orders are unconditionally denied by this foundation.

## Authorization contract

Sensitive actions are:
- external publication;
- paid subscription;
- sensitive account connection;
- risk-limit change.

Each requires action-scoped approval evidence with approval ID, approver ID, UTC issue time and UTC expiry time. The evidence must match the requested action exactly and must be verified by a trusted server-side verifier supplied by the application boundary.

The guard denies when:
- approval is absent or has the wrong type;
- the approval action scope differs;
- approval timestamps are missing, malformed, non-UTC, future-dated or expired;
- the verifier is absent, rejects the record or raises an exception;
- action type or authorization context is unknown.

Live orders are denied unconditionally because the order path is not implemented in this foundation. A boolean flag cannot enable it.

## Security limitation

The verifier callback is a trust boundary. It must authenticate a server-issued approval (for example, through a protected approval store and signed/authorized actor identity). A client-provided object, boolean, or self-asserted approver ID is not sufficient. The current repository changes do not prove that every pre-existing UI, API, worker, scheduler or broker path calls this guard.

## Required integration audit

- [ ] Inventory every action that can publish externally, spend money, connect sensitive accounts, change risk limits, or send an order.
- [ ] Add a server-side policy check immediately before each side effect.
- [ ] Ensure UI visibility is not treated as authorization.
- [ ] Ensure workers and scheduled jobs use the same policy boundary.
- [ ] Ensure broker adapters cannot bypass the deny path.
- [ ] Add negative tests for direct API calls, forged approvals, replay, expiry, race conditions and restart.
- [ ] Record actor, approval ID, action, scope, timestamp, decision and reason in append-only audit storage.
- [ ] Verify that live order methods remain unavailable/denied in all environments.

## Acceptance

A policy unit test passing is not application-wide security evidence. Completion requires an inventory of actual side-effect paths, integration tests against each path, and independent review. Until then, the governance primitive is marked implemented, while full integration remains blocked/open.
