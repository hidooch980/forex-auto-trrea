# MGX Phase 3 — Local Integration & Durable Audit Boundary

## Scope

Phase 3 adds a local, offline persistence boundary for research and risk-service outputs. It does not introduce a hosted API, VPS, domain, remote database, paid provider, broker connection, or live execution.

Implementation:
- `mgx/phase3_runtime.py`: SQLite WAL journal, atomic append transactions, bounded pagination, canonical JSON, SHA-256 hash chaining, request idempotency, append-only SQL triggers and readiness reporting.
- `mgx/phase2_journal_bridge.py`: typed adapter for actual immutable Phase 2 dataclass results. It normalizes enums/tuples into strict JSON and rejects arbitrary objects and non-finite values.
- `mgx/tests/test_phase3_runtime.py`: persistence, restart, idempotency, validation, tamper-resistance and fail-closed tests.
- `mgx/tests/test_phase2_journal_bridge.py`: all six Phase 2 result families, enum/tuple serialization, idempotency and rejection tests.
- `actor_ref` is audit attribution only. It is not authenticated identity and cannot approve an action.
- The journal accepts research/audit event types only. It has no order, execution, account-credential or approval event type.

## Phase 2 typed integration

Call `record_phase2_result(...)` after a Phase 2 service has returned its immutable result object. The bridge supports:
1. asset lifecycle transitions;
2. portfolio exposure summaries;
3. deterministic stress-test results;
4. execution-cost estimates;
5. model-risk lifecycle cards (the Phase 2 ceiling remains SHADOW_ONLY);
6. provenance-first research artifacts.

The bridge serializes dataclass fields recursively, converts enum values to their stable string values and tuples to JSON arrays. It requires a recognized service family and a dataclass result. The journal then enforces canonical finite JSON, atomic append, event uniqueness and idempotency. This is an explicit producer-side adapter, not an automatically scheduled worker or a claim that every existing Phase 2 call site has been rewired.

The control-center API exposes `GET /api/mgx/readiness`, `GET /api/mgx/events` and `POST /api/mgx/service-outputs`. The write endpoint uses the existing local session, role and CSRF guard and records local user attribution. The dashboard is read-only and has no manual order action.

## Storage and security

- SQLite WAL is enabled, and `synchronous=FULL` is applied on every database connection (the setting is connection-local).
- Readiness reports the journal as `degraded` when hash-chain verification fails; tampering and degraded readiness have dedicated tests.
- Each append uses `BEGIN IMMEDIATE`, preventing concurrent writers from selecting the same sequence/head.
- Unique constraints protect event IDs, idempotency keys and event hashes.
- SQL triggers reject UPDATE and DELETE through ordinary SQL operations.
- Each event commits to the previous hash; verification recomputes the complete chain and request digest.
- A privileged filesystem owner can still replace or truncate the database. Protected backups, access controls and independently anchored signed checkpoints are required for stronger production assurance.
- Actor attribution is not proof of identity. MFA, a dedicated trusted identity provider, signed scoped owner-approval tokens, expiry, nonce/replay protection and independent veto integration remain unimplemented.

## Readiness and hard boundaries

Authentication and signed approvals remain `not_integrated`; remote DB and market data remain `not_configured/not_connected`; broker account remains `not_connected`; order execution and live trading remain disabled.

## Verification

Run:
```bash
python -m unittest mgx.tests.test_phase3_runtime -v
python -m unittest mgx.tests.test_phase2_journal_bridge -v
python -m unittest discover -s mgx/tests -v
```

GitHub Actions is authoritative CI evidence. Passing unit tests do not establish MetaEditor compilation, MT5 Strategy Tester results, demo-account behavior, authenticated production operations or profitability.

## Remaining production gates

- Rewire each production Phase 2 producer call site to invoke the typed bridge and persist outputs in the same logical operation.
- Add authenticated identity (MFA, session revocation and role/tenant enforcement).
- Add signed, scoped, expiring owner approvals with atomic nonce/replay storage and independent risk veto.
- Add protected backup/restore drills and external checkpoint anchoring.
- Run end-to-end API/UI restart, concurrency and recovery tests.
- Compile the EA in MetaEditor and validate in MT5 Strategy Tester and a demo account.
