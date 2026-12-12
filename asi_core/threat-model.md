# Initial Threat Model

## Assets
- Policy and authorization rules
- User data, credentials, and private research
- Evidence provenance and audit history
- Specialist integrity (including MGX risk controls)
- Build and release integrity

## Threats and mitigations
| Threat | Initial mitigation | Residual risk |
|---|---|---|
| Prompt injection in retrieved content | Treat external content as untrusted data | Future adapters need isolation tests |
| Specialist proposes unauthorized action | Central policy gate; no execution adapter | Integration bugs remain possible |
| Model fabricates evidence | Require provenance labels and references | Semantic verification is not implemented |
| Policy bypass by self-modification | No runtime policy mutation; human-reviewed changes | Repository permissions remain relevant |
| Ledger alteration | Hash-linked records | No external anchor or durable storage |
| Secret leakage | No secrets in scaffold; CI secret scanning to be added | Repository-level controls not verified |
| Fail-open behavior | Sensitive actions default to deny | Additional fault-injection tests required |
| Forged or replayed specialist proposals and MGX packets | HMAC and Ed25519 authenticated council intake; signed MGX manifest binds metadata and evidence hashes; optional SQLite nonce store atomically rejects replay across restarts; ASI↔MGX in-process receipt is signed and explicitly non-authorizing | Private-key custody, authenticated key-registry updates, durable/live revocation, automated rotation, human/organization identity proof, network transport security, database encryption, retention, backup, and recovery remain unimplemented |

## Required before any production runtime
- Independent security review and threat-model refresh
- Authentication and authorization design
- Sandboxing for all untrusted tools and specialist adapters
- Durable, access-controlled storage and tested recovery
- External signed audit checkpoints
- Rate limits, budgets, timeouts, and kill switch
- Adversarial and fault-injection testing
- Human approval UX for exact actions
- Supply-chain and release provenance verification

This document is an initial design review, not a penetration-test report.
