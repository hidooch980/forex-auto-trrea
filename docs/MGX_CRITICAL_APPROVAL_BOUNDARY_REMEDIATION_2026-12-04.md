# MGX Critical Approval Boundary Remediation — 2026-12-04

## Scope

This change closes two unsafe software-contract behaviors in the research foundation. It does not create an authentication provider or a production approval service.

## CRIT-AUTH-01 — Caller-asserted approval boolean

Previous behavior accepted `trusted_approval_verified=True` from the caller. A request-controlled boolean is not proof of identity, signature validity, approval scope, expiry, or one-time use.

Remediation:
- Removed caller-supplied approval booleans from `authorize`.
- All owner-gated actions now fail closed with `trusted_identity_and_approval_adapter_not_integrated`.
- Research approval is denied by the generic policy function.
- Live orders remain unconditionally denied.
- Added tests covering publishing, account connection, risk-limit changes, paid services and policy changes.

## CRIT-REG-02 — Self-asserted reviewer role

Previous behavior accepted a free-form `reviewer_role` string and could transition a decision to `APPROVED` when the string claimed `OWNER_FINAL_REVIEW`. The registry has no authenticated principal source.

Remediation:
- The registry now rejects every `APPROVED` outcome until an authenticated owner workflow is integrated.
- Reviewer identity and role fields remain audit claims only; they are not authentication or authorization evidence.
- Tests verify a self-asserted owner role cannot approve and that non-terminal review state still replays correctly.

## Explicitly not solved

- No identity provider, MFA, signed approval token, nonce store, expiry enforcement service, or authenticated API principal has been integrated.
- The policy primitive is not yet wired into every API, worker, dashboard, export, broker adapter or terminal boundary.
- The local hash-chained ledger is not production-immutable storage.
- No live order path is authorized.

## Acceptance gates before sensitive workflows

1. Authenticate a principal server-side; never trust role or identity fields from a request body.
2. Verify signed, action-scoped approval artifacts with subject, environment/account, symbol, side, quantity/risk ceiling, expiry and unique nonce.
3. Consume approval nonces atomically in durable storage to prevent replay.
4. Enforce policy at every API/worker/tool/terminal boundary with deny-by-default integration tests.
5. Keep veto authority independent and non-overridable.
6. Obtain owner approval before enabling paid services, public publishing, broker account connection or risk-limit changes.
7. Keep live orders disabled until a separate execution authorization and terminal-side verification design is independently audited.

## Status

The two unsafe acceptance paths are now fail-closed at the library-contract level. Production authentication and end-to-end integration remain blocked and are not claimed complete.
