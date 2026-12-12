# ASI Core Architecture — v0.2

## Logical layers

1. **Constitution and Policy** — non-negotiable rules and fail-closed authorization primitives.
2. **Coordinator and Planner** — deterministic bounded planning and proposal aggregation; no autonomous execution.
3. **Evidence and Assessment** — provenance labels, timestamp/freshness checks, and evidence-coverage assessment; no semantic truth engine.
4. **Knowledge and Memory** — typed in-memory graph, append-only episodic/correction records, and read-only snapshots.
5. **Specialist Registry and Boundary** — allowlisted capabilities plus explicit scope/evidence grants; metadata checks only, not process isolation.
6. **MGX Read-Only Adapter** — signed packet validation, evidence-content binding, freshness checks, scoped grants, and optional durable replay reservations.
7. **Authentication and Key Lifecycle** — HMAC/Ed25519 proposal envelopes, optional SQLite nonce store, and local SQLite public-key registry with validity windows and revocation.
8. **Independent Review Council** — advisory multi-reviewer review that preserves disagreement and cannot authorize execution.
9. **MGX Gateway and Review Pipeline** — in-process signed receipt, offline CentralDossier export, authenticated ASI council review, and optional durable council journal.
10. **Evaluation and Promotion Gate** — fixture-based coverage benchmarks, regression checks, and human-review-only promotion assessment.
11. **Audit Storage** — thread-safe in-memory ledger and local SQLite key/council journals; no external audit anchor or managed backup.
12. **Human Authority Gateway** — not implemented. No approval or execution endpoint exists.

## Trust boundaries

- Specialist outputs are untrusted proposals, not commands.
- MGX packets are caller-supplied. The adapter accepts only explicit `FOREX` or `CRYPTO` asset classes, constrained symbol scopes, provenance-bearing evidence, and exact evidence grants. It does not retrieve or authenticate external market sources.
- The MGX export helper signs an actual CentralDossier together with caller-supplied evidence bodies. It is an offline serialization boundary, not a live MGX connector.
- Ed25519 signatures authenticate possession of a configured private key. They do not prove a human identity, employer, or independent organization. HMAC proves possession of a shared secret and has the same identity limitation.
- The SQLite key registry verifies its hash-linked lifecycle history and current public-key projection before provisioning, revocation, and key loading. Its admin authorization callback is caller-supplied. It has no authenticated admin service, private-key custody, rotation ceremony, external audit anchor, encryption, or backup.
- Nonce replay protection is process-local by default. Network intake and signed human-approval verification require a file-backed SQLite nonce store; temporary SQLite and unverified custom stores do not satisfy that requirement. A local SQLite file is not automatically encrypted, backed up, or recovered by this package.
- The MGX gateway is an in-process request/receipt protocol. Its signed receipt binds request metadata, status, timestamp, payload digest, and the non-authorizing state. `decision_state` is always `NOT_EVALUATED`.
- The MGX review pipeline authenticates MGX and reviewer envelopes, restricts reviewer evidence to the authenticated packet, preserves disagreement, and optionally writes the exact advisory outcome to the SQLite council journal. A successful pipeline means review processing completed; it does not mean the underlying claim is true.
- Council reviewer groups are configuration labels, not proof of distinct real-world people or organizations. Risk/compliance opinions are likewise advisory and do not authorize execution.
- The SQLite council journal validates record schema and the full hash chain before reads and appends. Hash chains and SQLite triggers detect many modifications, but they are not protection against a privileged attacker who can replace the whole database and recompute its hashes. There is no external anchor or backup guarantee.
- In-memory ledger, graph, episodic memory, and correction journal are not durable across process restart.
- Hypothesis assessment reports evidence coverage only; it does not establish truth, causality, or trading edge. Graph relations and contradiction detection are explicitly supplied and syntactic.
- Benchmarks measure agreement with locally authored fixtures, not factual truth, intelligence, or profitability. The promotion gate can only request human review; it cannot change models, prompts, policies, or releases.
- Specialist access grants do not sandbox Python or other processes. Timeouts, resource quotas, crash containment, monitoring, and kill-switch enforcement remain unimplemented.
- Model-generated text and retrieved content cannot modify policy or authorization state.
- Any future execution adapter must independently verify a human authorization for the exact action at the point of action.

## MGX integration contract

MGX remains a specialist finance-analysis engine. It may provide structured analysis, evidence references, uncertainty, and dispositions such as `WAIT` or `NO_TRADE`. It must not receive general ASI authority. Existing MGX risk/compliance vetoes and execution locks remain independent.

Implemented offline flow:

`CentralDossier + supplied evidence` → `Ed25519 signed packet` → `read-only MGX adapter` → `signed ASI receipt (NOT_EVALUATED)` → `authenticated ASI review council` → `optional SQLite council journal`.

No automatic transfer, live market/news feed, broker connection, MT5 command channel, network transport, persistent ASI service, semantic ASI verdict, or trade execution is included.

## Runtime target

The current deliverable is a deterministic Python library and GitHub CI validation. A persistent service, model runtime, mobile client, external connector, or execution adapter requires a separate design, security review, and explicit approval.
