# MGX Phase 3 — Local Integration & Durable Audit Boundary

## Scope

Phase 3 adds a local, offline persistence boundary for research and risk-service outputs. It does not introduce a hosted API, VPS, domain, remote database, paid provider, broker connection, or live execution.

Implementation:
- `mgx/phase3_runtime.py`: SQLite WAL journal, atomic append transactions, bounded pagination, canonical JSON, SHA-256 hash chaining, request idempotency, append-only SQL triggers and readiness reporting.
- `mgx/phase3_backup.py`: consistent SQLite snapshot backups, integrity/trigger/hash-chain verification, and restore to a new path only; existing files are never overwritten.
- `mgx/phase2_journal_bridge.py`: typed adapter for actual immutable Phase 2 dataclass results. It normalizes enums/tuples into strict JSON and rejects arbitrary objects and non-finite values.
- `mgx/phase2_orchestrator.py`: explicit façade that invokes all six existing Phase 2 producer families and journals each actual typed return value.
- `mgx/tests/test_phase3_runtime.py`: persistence, restart, idempotency, validation, tamper-resistance and fail-closed tests.
- `mgx/tests/test_phase3_backup.py`: backup/restore round-trip, tamper rejection and no-overwrite protections.
- `mgx/tests/test_phase2_journal_bridge.py`: all six Phase 2 result families, enum/tuple serialization, idempotency and rejection tests.
- `mgx/tests/test_phase2_orchestrator.py`: end-to-end producer-to-journal coverage for all six Phase 2 families, idempotent retry, fail-closed invalid input and recovery after a simulated journal outage without recomputing the domain result.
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

The orchestrator invokes the existing Phase 2 domain producer, passes its actual immutable result to the typed bridge, and appends it to the journal. The bridge serializes dataclass fields recursively, converts enum values to stable strings and tuples to JSON arrays. The journal enforces canonical finite JSON, atomic append, event uniqueness and idempotency. This façade is covered end-to-end for all six producer families, but it is not an automatically scheduled worker and existing independent application call sites are not all rewired to use it. The domain operation and SQLite append are not a distributed transaction. If persistence fails after a producer returns, the orchestrator raises `Phase2PersistenceError` carrying the computed result and original context; callers can retry `persist_result(...)` without rerunning the domain operation.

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
python -m unittest mgx.tests.test_phase3_backup -v
python -m unittest mgx.tests.test_phase2_journal_bridge -v
python -m unittest mgx.tests.test_phase2_orchestrator -v
python -m unittest discover -s mgx/tests -v
```

GitHub Actions is authoritative CI evidence. Passing unit tests do not establish MetaEditor compilation, MT5 Strategy Tester results, demo-account behavior, authenticated production operations or profitability.

## Remaining production gates

- Route each independent application/service call site through the orchestrator and add recovery handling for the non-atomic domain-operation/journal boundary.
- Add authenticated identity (MFA, session revocation and role/tenant enforcement).
- Add signed, scoped, expiring owner approvals with atomic nonce/replay storage and independent risk veto.
- Run scheduled protected backup/restore drills and add external checkpoint anchoring. The local verified snapshot/restore primitives are implemented; off-device protection and operational drills remain outstanding.
- Run end-to-end API/UI restart, concurrency and recovery tests.
- Compile the EA in MetaEditor and validate in MT5 Strategy Tester and a demo account.
