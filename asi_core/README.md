# ASI Core — Research Foundation

**Status:** source-level research foundation. This project is not a demonstrated Artificial General Intelligence or Artificial Superintelligence.

ASI Core is a deterministic orchestration and governance scaffold intended to receive proposals from specialist systems such as MGX. It deliberately separates analysis, review, authorization, and execution.

## Design principles

1. Evidence before claims: distinguish observations, derived values, assumptions, unknowns, and conflicts.
2. Human authority: sensitive, external, irreversible, and financial actions are not executable in this foundation.
3. Deny by default: there is no trade, money-movement, publication, deployment, or credential-changing adapter.
4. Specialist boundaries: specialists submit bounded proposals; they do not inherit central authority.
5. Auditability: local journals are append-only through their public API and hash-linked, with explicit limitations.
6. Reproducibility: deterministic library code and CI tests.
7. No hosted dependencies: no hosted runtime, external API, background agent, or managed database is included. SQLite files are created locally only when a caller explicitly supplies a path.

## Implemented source modules

- `constitution.md`, `architecture.md`, `threat-model.md`, and `roadmap.md`: rules, trust boundaries, threats, and acceptance gates.
- `src/asi_core/policy.py`: fail-closed action policy; even a human-approved sensitive action remains denied because no approval gateway or executor exists.
- `src/asi_core/registry.py` and `specialist_boundary.py`: capability allowlists, explicit scope/evidence grants, and proposal-envelope validation. This is metadata validation, not an OS/process sandbox.
- `src/asi_core/planner.py`: bounded deterministic dependency ordering; it does not execute plans.
- `src/asi_core/evidence.py` and `reasoning.py`: provenance labels, timestamp/freshness checks, and evidence-coverage assessment. No source retrieval, semantic truth test, or model reasoning is included.
- `src/asi_core/knowledge_graph.py` and `conflicts.py`: typed in-memory graph and syntactic disagreement preservation; no autonomous inference.
- `src/asi_core/ledger.py`: thread-safe in-memory hash-linked ledger; not durable across process restart.
- `src/asi_core/council.py`, `authenticated_council.py`, and `ed25519_council.py`: advisory review, evidence-reference checks, distinct configured reviewer groups, and conflict preservation. Reviewer group labels do not prove real-world independence.
- `src/asi_core/proposal_auth.py` and `ed25519_auth.py`: HMAC shared-secret and Ed25519 public-key proposal authentication, respectively. Neither establishes a person's identity.
- `src/asi_core/durable_replay.py`: optional SQLite atomic nonce reservation for callers that supply a local database path.
- `src/asi_core/key_registry.py`: local SQLite public-key lifecycle registry with append-only hash-linked events, validity windows, and live revocation lookup. Administrative authorization is caller-injected; administrator identity, private-key custody, rotation ceremony, and external audit anchoring are not provided.
- `src/asi_core/mgx_adapter.py`: read-only validation of caller-supplied FOREX/CRYPTO packets, Ed25519 signature binding over packet metadata and evidence-content hashes, freshness/future-skew checks, scoped evidence grants, and optional durable replay rejection.
- `src/asi_core/mgx_export.py`: producer-side helper that serializes an actual MGX CentralDossier plus caller-supplied evidence bodies into a signed packet. It does not fetch or fabricate evidence.
- `src/asi_core/mgx_gateway.py`: in-process authenticated MGX request and signed ASI receipt. Receipt state is always `NOT_EVALUATED`; it never authorizes execution.
- `src/asi_core/mgx_review_pipeline.py`: signed MGX packet → authenticated ASI reviewer council → durable SQLite council journal.
- `src/asi_core/mgx_network.py` and `mtls_transport.py`: bounded HTTPS/mTLS request-response transport, client-certificate pinning at the server, strict JSON wire schemas, signed MGX/reviewer envelopes, durable replay requirements, and a server-side council handler. This is a callable service primitive, not an installed daemon, scheduler, persistent service manager, or live market-data collector.
- `src/asi_core/structured_semantics.py`: deterministic logical contradiction checks over caller-normalized, evidence-backed assertions and explicit validity windows. It is not natural-language reasoning, an independent truth oracle, or a calibrated model.
- `src/asi_core/worker_runtime.py`: allowlisted subprocess runner, POSIX CPU/address-space/file-size/file-descriptor/core limits, bounded captured output, timeouts, process-group termination, and a one-way kill switch. Hard resource-limit mode refuses non-POSIX platforms; this is not a filesystem/network sandbox, and Windows Job Objects/Android process isolation are not implemented.
- `src/asi_core/human_approval.py`: single-use Ed25519 approval signatures bound to an exact action digest, target, role, request ID, and expiry. It verifies approval only; it does not execute actions. The configured approver ID/role map and key custody remain caller-managed, so it is not yet a production identity provider or authenticated admin console.
- `src/asi_core/sqlite_backup.py`: AES-256-GCM encrypted SQLite online snapshots and authenticated atomic restore with integrity checks and size bounds. Encryption keys are injected by the caller and must be kept in an OS/hardware secret store; backup scheduling, off-device copies, key recovery, retention, and disaster-recovery drills are not included.
- `src/asi_core/council_journal.py`: local append-only SQLite council-outcome journal with schema validation, hash-chain checks, restart persistence, idempotency, and fail-closed reads/writes.
- `src/asi_core/episodic_memory.py` and `learning_controls.py`: bounded in-memory episode history, evidence references, snapshots, append-only reviewer corrections, and exact-string recurrence warnings. These do not train or modify a model.
- `src/asi_core/evaluation.py` and `promotion_gate.py`: fixture-agreement benchmarks, regression checks, and human-review-only promotion assessments. No automatic model, prompt, policy, or release promotion exists.
- `tests/`: deterministic unit, regression, concurrency, replay, and offline MGX integration tests.

## Run tests

From this directory:

```bash
python -m pip install .
PYTHONPATH=src python -m unittest discover -s tests -v
```

## Verified boundary and limitations

- The MGX end-to-end tests use locally supplied fixtures. A bounded HTTPS/mTLS transport and receiver handler now exist, but no production MGX producer call site, approved endpoint/certificates, live market/news feed, broker connection, MT5 command channel, automatic polling, daemon, or always-on service has been configured or verified.
- Network transfer is request-response only: it does not itself keep either process alive, retry, schedule collection, or create a persistent connection between two running cores.
- The ASI gateway returns a signed receipt but does not itself perform semantic ASI evaluation. The council is an authenticated advisory protocol, not a truth oracle.
- Ed25519 authenticates possession of a configured private key, not a human or organization. Private keys remain caller-managed. The SQLite key registry stores public keys only; the authorization callback is supplied by the caller and is not an authenticated admin service.
- SQLite nonce and council journals persist only when the caller provides and protects a local database file. The package does not encrypt, back up, replicate, externally anchor, or guarantee recovery of those files. Retention and deletion controls are not yet implemented.
- The in-memory ledger, graph, episodic memory, and correction journal are not durable across process restarts.
- Specialist access checks are not a process sandbox. Runtime isolation, timeouts, resource quotas, monitoring, and a kill switch remain unimplemented.
- Benchmark scores measure agreement with authored fixtures, not truth, intelligence, or trading profitability. No model weights, training pipeline, semantic calibration, or autonomous learning are included.
- Reviewer identity/group configuration is supplied by the caller. It does not prove that reviewers are distinct people, systems, or organizations.
- A signed human-approval verification primitive exists, but authenticated real-world identity, administrator lifecycle, secure private-key custody/rotation, approval UI, durable approval audit journal, and a consuming action gateway are not yet integrated. Approval verification never executes an action.
- The worker runner is POSIX-only for hard resource limits. Windows Job Objects/AppContainer, Android sandboxing, filesystem/network restrictions, service supervision, and device-level kill-switch validation remain open.
- Encrypted SQLite backup/restore primitives exist, but no key vault, automated backup policy, external backup destination, recovery key escrow, or independently witnessed restore drill is configured.
- Passing CI establishes only that the checked source and tests pass in the GitHub-hosted CI environment. It does not establish Android-device testing, Windows-device testing, production operation, or ASI capability.

## Production blockers

Before any persistent operational deployment: complete independent security review; authenticate human/admin identities; define private-key custody and rotation; sandbox specialist processes; add resource/time limits and kill switch; define protected backup, retention, recovery, and external audit anchoring; connect only approved live data sources; implement exact-action human approval; and test the full system in its intended runtime. None of those blockers is silently considered complete by this scaffold.
