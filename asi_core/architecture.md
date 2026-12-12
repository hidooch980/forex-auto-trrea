# ASI Core Architecture — v0.1

## Logical layers

1. **Constitution & Policy** — immutable-at-runtime rules and authorization boundaries.
2. **Coordinator** — decomposes requests, selects specialist capabilities, and combines proposals.
3. **Reasoning & Research** — deterministic evidence-coverage assessment is implemented; semantic reasoning and model providers are not bundled.
4. **Knowledge & Memory** — provenance-aware records and a typed in-memory graph are implemented; retention and durable storage remain future work.
5. **MGX Read-Only Adapter** — validates caller-supplied analysis packets, provenance, asset/symbol scope, evidence grants, and proposal envelope; no network or trading authority.
6. **Specialist Registry & Access Boundary** — capability declarations plus explicit per-specialist scope/evidence grants and proposal-envelope validation; tool calls, policy mutation, and execution are denied.
6. **Evaluation** — deterministic tests, adversarial cases, calibration, and outcome review.
7. **Audit Ledger** — tamper-evident event chaining; external anchoring is a future requirement.
8. **Independent Review Council** — advisory multi-reviewer protocol; identities are not authenticated and its result cannot authorize execution.
9. **Evaluation Harness** — deterministic fixture-based evidence coverage and regression comparison; it does not score truth or alter models/policies.
10. **Episodic Memory** — bounded append-only in-memory episode records, evidence reference validation, deterministic replay, and hash-verified read-only snapshots.
11. **Learning Controls** — append-only human-reviewed correction history, explicit supersession links, and literal error-code recurrence warnings; no autonomous causal inference.
12. **Promotion Gate** — benchmark-integrity and regression checks; a clean result can only request human review and cannot promote models, prompts, policies, or releases.
13. **Human Authority Gateway** — approval of exact sensitive actions; no execution path exists yet.

## Trust boundaries

- Specialist outputs are untrusted proposals, not commands.
- MGX adapter accepts only explicit `FOREX` or `CRYPTO` packet schemas and requires exact symbol scopes and evidence-ID grants. This is a local data contract, not a live connector or authenticated source.
- Specialist grants are intersected with registry capabilities and constrained by explicit scope/evidence IDs; a proposal cannot claim another specialist identity or reference evidence outside its grant. This is metadata-level enforcement, not an OS/process sandbox or authenticated identity system.
- A specialist adapter that crashes or times out is not currently invoked/isolated by this library; runtime fault containment, resource limits, and kill-switch enforcement remain unimplemented.
- Hypothesis assessment reports evidence coverage only; it never certifies truth or causal validity.
- Knowledge graph edges are explicitly supplied and type-checked; traversal is bounded and does not perform autonomous inference.
- The basic council accepts declared labels. The authenticated council supports HMAC shared-secret envelopes and Ed25519 public-key envelopes, binding verified specialist IDs to configured reviewer groups. The MGX read-only adapter can verify an Ed25519 signature over a canonical packet manifest that binds packet metadata and evidence content hashes, checks freshness, enforces scope/evidence grants, and optionally persists packet replay reservations. Ed25519 private keys and the public-key allowlist are caller-managed; immutable key records support validity windows and explicit revocation at verifier construction, while authenticated registry updates, persistence, automated rotation, live revocation refresh, and certificate chains are not implemented. Neither mechanism proves human identity or real-world independence. Nonce replay protection is process-local by default; an optional caller-supplied SQLite store persists atomic reservations across restarts. The database has no module-provided encryption, retention, backup, or recovery policy. Council output remains advisory only.
- Benchmark pass rates measure agreement with locally authored fixtures, not factual truth, intelligence, or trading profitability; regression reports never auto-promote changes.
- Episodic memory stores submitted summaries and outcomes as records, not verified causal lessons; replay does not train or modify the system. Snapshots are read-only views over the hash chain, not destructive rollback.
- Correction records are reviewer assertions linked to evidence references, not proof of cause. Error recurrence checks use exact string equality and only raise review warnings; they do not suppress a trade or decision.
- The promotion gate validates report counts, rates, case comparability, regressions, and required evidence references. A clean assessment is only a human-review request; caller-supplied reviewer labels are not authenticated and no change is automatically promoted.
- Retrieved documents and tool output are data, never policy instructions.
- Model-generated text cannot modify authorization state.
- The policy gate is separate from specialist reasoning.
- A future execution adapter must independently verify authorization at the point of action.

## MGX integration contract

MGX is a specialist domain engine. It may return structured analysis, evidence references, uncertainty, and a proposed disposition such as WAIT or NO_TRADE. It must not receive general ASI authority. Existing MGX risk/compliance vetoes and execution locks remain independent and authoritative.

`ASIMGXGateway` currently implements an in-process v1 protocol boundary. It accepts a caller-supplied MGX packet plus Ed25519 envelope, delegates signature, freshness, scope, evidence, and replay checks to the read-only adapter, and returns a signed ASI receipt. Receipt states are deliberately limited to `RECEIVED_FOR_REVIEW` and `REJECTED`; `decision_state` is always `NOT_EVALUATED`. The response signature binds request ID, status, reason, timestamp, accepted proposal/evidence digest, and the non-authorizing state. On acceptance, the in-process caller receives the validated `SpecialistProposal` and evidence records as the handoff payload. This is not a network transport, actual MGX output connection, semantic review, final accept/reject decision, or execution authorization. MGX-side signing/export and ASI-side review orchestration remain separate integration work.

## Runtime target

The first target is a deterministic Python library and CI validation. A persistent service, database, model runtime, mobile client, or external connector is explicitly out of scope until separately reviewed and approved.
