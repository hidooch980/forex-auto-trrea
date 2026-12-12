# Initial Threat Model

**Assessment level:** source review and automated regression tests only. This is not a penetration test or production security certification.

## Assets
- Policy and authorization rules
- User data, credentials, and private research
- Evidence provenance and audit history
- Specialist integrity (including MGX risk controls)
- Signing keys and public-key lifecycle state
- Build and release integrity

## Threats and mitigations

| Threat | Implemented mitigation | Residual risk |
|---|---|---|
| Prompt injection in retrieved content | External content is treated as untrusted data; no tool execution path is included | Future adapters require isolation and prompt-injection testing |
| Specialist proposes unauthorized action | Capability/scope/evidence grants; policy gate denies sensitive execution | Grants are metadata checks, not process sandboxing or authenticated identity |
| Model fabricates evidence | Provenance labels, required references, freshness checks, signed evidence-content hashes at MGX packet boundary | No source retrieval, external source authentication, or semantic truth verification |
| Policy bypass by self-modification | No runtime policy mutation or executor; changes remain source-controlled | Repository permissions and branch protection are not verified here |
| Ledger alteration | Hash-linked in-memory ledger; SQLite append-only triggers and full-chain verification for key/council journals | No external hash anchor; privileged whole-file replacement and recomputed chains are not prevented |
| Secret leakage | No private keys or live secrets are stored by the library; CI uses read-only repository permissions and checkout credentials are not persisted | Secret scanning, key custody, logging review, and repository-level protections still need independent verification |
| Fail-open behavior | Malformed input, missing evidence, invalid clocks, invalid journals, and replay-store failures fail closed; concurrency tests exercise duplicate writes/replay | Not every fault mode has been injected; runtime process failures and power-loss recovery are not verified |
| Forged or replayed specialist proposals and MGX packets | HMAC/Ed25519 envelopes; signed MGX manifest binds metadata and evidence hashes; optional SQLite nonce store; live key-registry revocation lookup | Human/org identity, admin authentication, private-key custody, rotation, certificate chains, network transport security, and replay-store backup remain unimplemented |
| Corrupt or inconsistent audit records | Council journal validates schema and chain before read/write; key registry validates event chain and key/timestamp projection transactionally | No external checkpoint, backup/restore test, or recovery guarantee |
| Resource exhaustion | Input sizes and counts are bounded at proposal, packet, evidence, and traversal boundaries | No process quotas, global rate limits, timeouts, monitoring, or kill switch |

## Required before any production runtime
- Independent security review and threat-model refresh
- Authenticated human and administrator identity
- Sandboxing for all untrusted tools and specialist adapters
- Resource budgets, timeouts, crash containment, monitoring, and kill switch
- Durable, access-controlled storage with encryption where appropriate
- Tested backup, restore, retention, export, and deletion procedures
- External signed audit checkpoints
- Adversarial and fault-injection testing, including power-loss recovery
- Human approval UX for exact actions
- Supply-chain, dependency, and release provenance verification
- Live data-source authenticity and broker integration review, if separately authorized

This document is an initial defensive design review, not a penetration-test report.
