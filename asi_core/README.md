# ASI Core — Research Foundation

**Status:** research scaffold, not an Artificial General Intelligence or Artificial Superintelligence claim.

ASI Core is an isolated, testable orchestration foundation intended to host specialist systems such as MGX without giving the central coordinator authority to bypass their safety controls.

## Design principles

1. Evidence before claims: distinguish observed facts, assumptions, and unknowns.
2. Human authority: sensitive, external, irreversible, and financial actions require explicit human approval.
3. Deny by default: no execution adapter is included in this foundation.
4. Specialist isolation: specialists propose analyses; they do not inherit central authority.
5. Auditable memory: records are append-only through the public API and linked by hashes.
6. Reproducibility: deterministic core, standard-library runtime, automated tests.
7. No hidden services: this scaffold has no hosted runtime, database, external API, or background agent.

## Implemented modules

- `constitution.md`: non-negotiable system rules.
- `architecture.md`: components and trust boundaries.
- `threat-model.md`: initial defensive threat model.
- `roadmap.md`: staged implementation and evidence gates.
- `src/asi_core/ledger.py`: in-memory hash-linked ledger with defensive copies.
- `src/asi_core/registry.py`: explicit specialist capability allowlist.
- `src/asi_core/specialist_boundary.py`: explicit per-specialist capability, scope, and evidence-reference grants; proposal-envelope validation; all tool, policy-mutation, and execution requests denied.
- `src/asi_core/mgx_adapter.py`: read-only MGX analysis-packet contract and validation; accepts only caller-supplied, provenance-bearing FOREX/CRYPTO packets within explicit symbol/evidence grants; duplicate packet IDs are rejected within the adapter process lifetime.
- `src/asi_core/evidence.py`: provenance-bearing evidence records and explicit freshness checks.
- `src/asi_core/reasoning.py`: evidence-bounded hypothesis assessment; assumptions, missing records, and stale evidence are never promoted to facts.
- `src/asi_core/knowledge_graph.py`: typed in-memory graph with allowlisted node/relation types and bounded deterministic traversal.
- `src/asi_core/council.py`: advisory independent-review protocol that preserves disagreement and checks evidence references.
- `src/asi_core/proposal_auth.py`, `authenticated_intake.py`, and `durable_replay.py`: HMAC shared-secret proposal authentication, optional SQLite atomic nonce reservations across restarts, configured specialist grouping, and evidence-reference validation.
- `src/asi_core/ed25519_auth.py`, `ed25519_intake.py`, and `ed25519_council.py`: Ed25519 asymmetric signing/verification, public-key allowlisting, evidence-checked intake, and authenticated advisory council review with conflict preservation; optional SQLite replay protection is supported.
- `src/asi_core/mgx_adapter.py`: read-only MGX packet ingestion with Ed25519 signature binding over a canonical manifest (including evidence content hashes), timestamp freshness/future-skew checks, scoped evidence grants, and optional durable packet replay rejection. The MGX producer-side signer/export wiring is still an external integration task.
- `src/asi_core/authenticated_council.py`: authenticated multi-specialist review intake; rejects invalid/unmapped reviewers, enforces distinct configured groups and quorum, preserves conflicts, and never authorizes execution.
- `src/asi_core/evaluation.py`: deterministic benchmark runner and case-level regression comparison; scores fixture agreement, not truth.
- `src/asi_core/episodic_memory.py`: bounded append-only in-memory episodes, evidence-reference checks, filtered replay, and verifiable read-only snapshots.
- `src/asi_core/learning_controls.py`: append-only human-reviewed correction journal, explicit supersession links, and exact-string recurrence warnings.
- `src/asi_core/promotion_gate.py`: benchmark integrity and regression checks that can only create a human-review proposal; never performs model/prompt/policy promotion.
- `src/asi_core/planner.py`: bounded deterministic dependency planner.
- `src/asi_core/conflicts.py`: disagreement preservation and conflict detection.
- `src/asi_core/policy.py`: fail-closed action policy.
- `tests`: deterministic unit and regression tests.

## Run tests

From this directory:

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

## Current limitations

This is a source-level foundation only. It is not continuously running, self-learning, connected to live data, or validated as ASI. The ledger, knowledge graph, and episodic memory are in-process data structures, not durable storage. Episodic snapshots expose historical read views; they do not erase or roll back the append-only history. The reasoning engine evaluates evidence coverage and freshness; it does not interpret semantics, rank truth, or call a model. The evidence contract does not retrieve or authenticate external sources. The registry does not sandbox specialist code; it only declares capabilities. The specialist access boundary checks declared grants and proposal envelopes but does not sandbox Python execution, authenticate specialist identity, or execute tool calls. The MGX adapter is a packet validator/translator: signed intake verifies the MGX Ed25519 envelope, binds packet metadata and evidence-content hashes, checks freshness, and enforces scoped grants; it still does not connect to the MGX repository, fetch live data, or connect to a broker. `ASIMGXGateway` is an in-process request/receipt protocol: it authenticates a caller-supplied MGX packet, hands the validated proposal and evidence records to its caller, and returns an Ed25519-signed receipt (`RECEIVED_FOR_REVIEW` or `REJECTED`) whose manifest binds the accepted payload digest. The receipt explicitly says `NOT_EVALUATED` and never authorizes execution. No network transport, persistent service, actual MGX producer export, ASI semantic review, or MT5 command channel is implemented. Its replay cache is in-memory only and resets on process restart; it is not durable replay protection. A passing fixture test is not a live MGX integration. The planner produces a bounded plan but does not execute it. Conflict detection is syntactic and does not establish which claim is true. The knowledge graph validates declared links but does not infer relationships or establish truth. Ed25519 signatures authenticate possession of the configured private key and permit verification with a public key; they do not prove a human identity or organization. Private keys are caller-managed and not persisted by this package. The current Ed25519 council uses caller-managed private keys and a caller-supplied public-key allowlist. Key records can enforce timezone-aware not-before/expiry windows and explicit revocation at verifier construction. Registry persistence, authenticated key updates, automated rotation, certificate chains, and live revocation refresh are not implemented. Configured reviewer groups are still metadata and do not prove organizational independence. The legacy `review_claim` API accepts caller-supplied identity/group labels. `review_authenticated_claim` verifies HMAC envelopes and maps specialist IDs to configured groups, but shared-secret possession does not prove a human identity or real-world organizational independence. Replay protection is process-local by default; callers can inject `SQLiteNonceStore` to persist atomic nonce reservations across restarts. The SQLite file is not encrypted or backed up by this module, and retention/deletion policy is not implemented. Neither council path authorizes execution. The benchmark measures agreement with authored fixtures only; it is not a truth, intelligence, or financial-performance score. No result automatically changes a model, prompt, policy, or release. A clean promotion assessment is only `HUMAN_REVIEW_REQUIRED`; reviewer IDs are caller-supplied labels, not authenticated identities, and no promotion mechanism exists. Memory records store supplied outcomes and failure reasons; they do not establish causal correctness. Correction labels are human-supplied review states, not independently verified causal findings. Repeated-error warnings use exact string matching only; they do not infer semantic similarity or block decisions. Replay is a deterministic record lookup, not autonomous learning. No model weights, training pipeline, external tools, or execution connectors are included.
