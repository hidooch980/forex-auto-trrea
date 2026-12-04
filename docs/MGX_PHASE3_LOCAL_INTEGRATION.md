# MGX Phase 3 — Local Integration & Durable Audit Boundary

## Scope

Phase 3 adds a local, offline persistence boundary for research and risk-service outputs. It is designed for the repository's GitHub-only development workflow and local operator environment; it does not introduce a hosted API, VPS, domain, remote database, paid provider, broker connection, or live execution.

Implementation:
- `mgx/phase3_runtime.py`: SQLite WAL journal, atomic append transactions, bounded pagination, canonical JSON, SHA-256 hash chaining, request idempotency, append-only SQL triggers and readiness reporting.
- `mgx/tests/test_phase3_runtime.py`: persistence, restart, idempotency, validation, tamper-resistance and fail-closed tests.
- `actor_ref` is audit attribution only. It is not authenticated identity and cannot approve an action.
- The journal accepts research/audit event types only. It has no order, execution, account-credential or approval event type.

## Service integration contract

The journal is the persistence adapter for outputs from the Phase 2 offline services:
1. asset lifecycle transitions;
2. portfolio exposure snapshots;
3. deterministic stress-test results;
4. execution-cost estimates;
5. model-risk lifecycle transitions (maximum state remains SHADOW_ONLY);
6. provenance-first research artifacts.

The `Phase3Journal.record_service_output` adapter accepts serialized results for all six Phase 2 service families (asset lifecycle, portfolio exposure, stress testing, execution cost, model risk and research library). Callers serialize the immutable service result into a finite JSON object and append it with a unique event ID and idempotency key. A repeated identical request returns the original event. Reuse of an idempotency key for different content is rejected. The control-center API now exposes authenticated, role-gated endpoints: `GET /api/mgx/readiness`, `GET /api/mgx/events` and `POST /api/mgx/service-outputs`. The write endpoint uses the existing local session and CSRF/role guard and records the local user ID as attribution. The control center now includes a read-only MGX ledger page showing journal readiness, chain validity, event payloads and event hashes; it never exposes a manual order action.

## Storage and security

- SQLite WAL and FULL synchronous mode are enabled for file-backed journals.
- Each append uses `BEGIN IMMEDIATE`, preventing concurrent writers from selecting the same sequence/head.
- Unique constraints protect event IDs, idempotency keys and event hashes.
- SQL triggers reject UPDATE and DELETE through ordinary SQL operations.
- Each event commits to the previous hash; verification recomputes the complete chain and request digest.
- The database file remains under local filesystem control. A privileged owner can replace or truncate it; production-grade immutability still requires protected backups, access controls and independently anchored signed checkpoints.
- The supplied actor reference is not proof of identity. The API write path is gated by the control center's existing local session, role and CSRF checks. MFA, a dedicated trusted identity provider, signed scoped owner-approval tokens, expiry, nonce/replay protection and independent veto integration remain unimplemented.

## Readiness and hard boundaries

The readiness endpoint reports authentication and signed approvals as `not_integrated`, remote DB and market data as `not_configured/not_connected`, broker account as `not_connected`, and order execution/live trading as disabled. No Phase 3 code changes that boundary.

## Verification

Run:
```bash
python -m unittest mgx.tests.test_phase3_runtime -v
python -m unittest discover -s mgx/tests -v
```

GitHub Actions is the authoritative CI evidence. Passing unit tests do not establish MetaEditor compilation, MT5 Strategy Tester results, demo-account behavior, authenticated production operations, or profitability.

## Remaining production gates

- Integrate authenticated identity (MFA, session revocation and role/tenant enforcement).
- Add signed, scoped, expiring owner approvals with atomic nonce/replay storage and independent risk veto.
- Connect actual Phase 2 producers directly to the journal and build durable read-side projections, without bypassing authority checks.
- Add protected backup/restore drills and external checkpoint anchoring.
- Run end-to-end API/UI restart, concurrency and recovery tests.
- Compile the EA in MetaEditor and validate in MT5 Strategy Tester and a demo account.
