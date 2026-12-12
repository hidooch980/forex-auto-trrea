# ASI Core Roadmap

Progress is tracked by acceptance evidence, not by an invented percentage.

## Phase 0 — Foundation
- [x] Isolated branch and source tree
- [x] Constitution and initial architecture
- [x] Fail-closed policy primitive
- [x] Specialist proposal contract
- [x] Hash-linked in-memory evidence ledger
- [x] Deterministic unit tests and CI workflow
- [x] Defensive input validation across evidence, proposals, councils, graph, planner, and evaluation reports
- [x] Thread-safe in-memory ledger, episodic memory, correction journal, and promotion assessment mutation
- [x] SQLite council-journal schema validation on append/read, full-chain verification, and corruption fail-closed tests
- [x] ASI Core CI passed on commit `78165a2a84994e0b56b3c5857be498e2f2c99cc3` (Python 3.11/3.12 matrix and unit-test jobs successful; one duplicate run remained queued at last status check)

## Phase 1 — Reliable cognition substrate
- [x] Bounded deterministic task planning (cycle, unknown dependency, and depth rejection)
- [x] Specialist registry with capability allowlists (declaration only; no code execution)
- [x] Explicit specialist grants intersected with registry capabilities; per-scope/evidence access checks and proposal-envelope validation (metadata-level only; not a runtime sandbox)
- [x] Allowlisted subprocess runner with disposable working directory, bounded output, POSIX CPU/address-space/file-size/open-file limits, timeout, process-tree termination, and one-way kill switch (not a filesystem/network sandbox)
- [ ] Windows Job Objects/AppContainer and Android-specific hard process isolation and quotas
- [x] Basic contradiction detection that preserves conflicting proposals
- [x] Evidence record contract with source, label, timezone-aware observation time, and freshness assessment (retrieval/authentication not implemented)
- [x] Evidence-bounded hypothesis assessment; missing, stale, future-dated, and assumption-only references are excluded
- [x] Typed in-memory knowledge graph with node/relation allowlists and bounded deterministic traversal
- [x] Advisory independent-review council with distinct reviewer-group labels, evidence-reference checks, conflict preservation, and no execution authority
- [x] Evidence-bounded structured semantic constraint checks for categorical and numeric assertions with temporal validity windows (not natural-language entailment or truth verification)
- [ ] Calibrated uncertainty propagation and semantic contradiction analysis
- [ ] Independent semantic evaluation against external ground truth and blinded expert-labelled benchmark sets
- [x] Deterministic evidence-coverage benchmark runner with case-level mismatch and regression reports (fixture agreement only)
- [ ] Independent external evaluation and benchmark governance (requires blinded expert-labelled ground truth; current tests validate logic and fixtures only)

## Phase 2 — Memory and learning controls
- [x] Bounded append-only in-memory episodic records with evidence-reference validation
- [x] Deterministic topic/tag/outcome replay
- [x] Hash-verified read-only snapshots for historical comparison (no destructive rollback)
- [x] Local SQLite advisory-council outcome journal with append-only triggers, schema validation on read/write, per-packet/claim idempotency, hash-chain verification, restart persistence, concurrency tests, and pipeline fail-closed on journal write failure (metadata/evidence references only; no encryption at rest, external anchor, automatic backup schedule, or operational recovery guarantee)
- [x] AES-256-GCM encrypted SQLite snapshot backup and integrity-checked atomic restore primitive (caller-injected 256-bit key; no key storage, scheduler, external copy, or recovery guarantee until operational drills)
- [ ] Durable encrypted memory adapter (only after storage approval)
- [ ] Retention, deletion, export, and provenance controls
- [x] Append-only human-reviewed correction journal with linked supersession records
- [x] Exact-code recurrence warnings (literal matching only; no causal inference)
- [ ] Retention, export, and deletion policy with user-controlled provenance
- [x] Offline benchmark comparison primitives; no automatic model or prompt updates
- [x] Benchmark-integrity and regression-gated promotion proposal (human review only; no promotion action)
- [x] Signed, expiring, role-bound, single-use human approval verification for an exact action digest (Ed25519 key-holder authentication only; no verified natural-person identity or action executor)
- [ ] Human-reviewed promotion of any model or prompt update
- [ ] Regression and catastrophic-forgetting checks
- [ ] Human-reviewed promotion of learned changes

## Phase 3 — Specialist integration
- [x] Read-only MGX analysis packet contract/validator with signed canonical manifest, evidence-content hashes, freshness/future-skew validation, scoped grants, and optional SQLite replay protection (offline caller-supplied packets; producer-side CentralDossier export/signing helper implemented, but no automatic live MGX interface or data feed)
- [x] In-process ASI↔MGX v1 authenticated request/receipt protocol with signed ASI receipt and explicit NOT_EVALUATED state (network transport exists separately; no live feed or execution authority)
- [x] Signed MGX packet → authenticated ASI advisory council pipeline with conflict preservation, reviewer evidence-bound checks, and durable journal; mTLS wire handler and signed packet sender implemented (no production endpoint, automatic service loop, or live market-data feed)
- [ ] MGX read-only analysis adapter connected to an actual MGX output interface (requires a running MGX service/feed and authorized transport endpoint)
- [x] Shared-secret HMAC proposal authentication with tamper detection and process-local nonce replay rejection (not public-key signatures or key management)
- [x] Optional SQLite-backed atomic nonce reservation survives process restart when the caller supplies a durable local database (no retention/deletion policy or backup guarantee)
- [x] Ed25519 asymmetric signing and verification primitive with public-key allowlisting and tamper detection (Ed25519 council integration implemented; operational identity governance and key custody remain incomplete)
- [x] Ed25519 key records enforce timezone-aware validity windows, future-issued envelope rejection, and explicit revocation
- [x] SQLite public-key registry with append-only hash-linked lifecycle events, transactional integrity checks, timestamp projection verification, caller-injected admin authorization, and live durable revocation (no authenticated admin identity, key rotation ceremony, secure DB backup, or external audit anchor)
- [x] Authenticated proposal intake binds verified specialist IDs to configured independence-group labels and checks evidence availability (does not prove real-world independence or authorize execution)
- [ ] Authenticated real-world specialist identities and signed proposal envelopes (cryptographic key authentication exists; Windows Credential Manager/Android Keystore-backed private-key providers, identity proofing, and rotation ceremony remain open)
- [x] Mutual-TLS JSON transport with CA validation, client-certificate fingerprint pinning, bounded payloads/concurrency, TLS handshake isolated from the accept loop, and MGX signed-review wire handler (tests cover a stalled TLS peer; no reconnect policy, persistent service supervisor, or production endpoint)
- [ ] Security and software-engineering specialists
- [x] Authenticated cross-specialist disagreement protocol (HMAC and Ed25519 envelope intake; quorum and distinct configured groups; advisory only, no execution authority; key lifecycle remains incomplete)
- [x] Independent risk/compliance veto integration tests and malformed-input validation (advisory gate; unauthenticated reviewer labels; no execution authority)
- [x] Offline MGX CentralDossier → signed ASI intake → conflict-preserving council → optional durable journal end-to-end fixture test (not a live service/feed)

## Phase 4 — Controlled runtime
- [ ] Runtime threat model and sandboxing
- [x] POSIX subprocess resource quotas and kill-switch termination (source and unit tests; hosted CI only)
- [ ] Windows Job Objects/AppContainer and Android process isolation; filesystem/network sandbox policies
- [ ] Cross-platform runtime monitoring and service-level kill switch (POSIX worker kill switch exists; no daemon/service supervisor or Windows/Android hard quotas)
- [x] Signed approval verification primitive for exact action digests, role, expiry, and durable anti-replay
- [ ] Production human approval gateway connected to authenticated human identity and an action executor (no action executor exists)
- [ ] Recovery and audit-anchor drills (backup/restore primitive exists; no scheduled, off-device backup or tested operational recovery yet)
- [ ] Independent security and operational review

## Explicitly not authorized
- Live trading or order execution
- Autonomous money movement
- Self-modifying policy or release controls
- Unapproved external APIs, hosting, databases, or paid services
- Claims of AGI/ASI capability without validated evidence
