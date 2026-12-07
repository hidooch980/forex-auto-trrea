# MGX Security Completion Ledger — 2026-12-07

## Scope and assurance level

This ledger records source-level security work for Stage A (offline/research-only). It does not certify production security, broker execution safety, profitability, or compiled MQL5 behavior. A passing GitHub Actions run validates the tested source on that commit only.

## Implemented and merged / under review

### Stage A execution hard lock (PR #79 — merged to main as `279e33ad392e4ffa50fe7d7111d70e0581e744d3`)
- Compile-time `MGX_EXECUTION_BUILD_ENABLED=false` gate.
- New broker order submission is denied at the entry boundary.
- Position modification and EA close controls are blocked in Stage A.
- Panel reports execution/position actions as locked.
- Source tests assert the gate precedes all known CTrade mutation calls.
- This remains a source-level guarantee until MetaEditor compilation and terminal behavior are independently verified.

### Input and privacy hardening (base schema controls on main; additional row-shape/privacy hardening in PR #89)
- CSV headers must contain required columns, may contain only the optional legacy `broker_server` field, and may not contain duplicate names.
- Unknown fields (including account/identity fields) are rejected before rows are processed.
- Rejected rows persist only a fixed rejection subject, reason, and stable row digest; untrusted source identity fields are not copied into journal payloads or subject IDs.
- Rows with extra or missing CSV cells are rejected; extra-cell content is represented only by a digest for idempotency.
- Midpoint arithmetic uses a difference-based form to avoid intermediate overflow for large finite quotes.
- Broker-server identity is restricted to a conservative safe-character set to reject formula/control injection.
- Regression tests cover unknown sensitive columns, duplicate headers, raw-row minimization, spreadsheet-formula-like identity values, and all EA trade mutation call sites.

## Known security blockers — not represented as fixed

| Area | Current evidence | Required closure evidence |
|---|---|---|
| Durable risk-state authenticity | Snapshot checksum is a custom non-cryptographic checksum. It detects accidental corruption but does not authenticate data against a local attacker who can edit the file and recompute the checksum. | OS-backed protected key or independently authenticated signature/MAC, plus threat-model review and tamper tests. Do not claim tamper-proof storage before this exists. |
| Anti-rollback | Snapshot is local; no independent monotonic counter or external immutable anchor exists. | Protected monotonic state or separately controlled external anchor, restore/rollback tests. |
| Local file protection | Risk snapshots and audit files are local terminal files. Their confidentiality and access control depend on the host OS/user profile. | Documented restrictive OS ACLs, encryption-at-rest decision, backup/restore and multi-user tests. |
| MT5 compilation/runtime | No MetaEditor compile, EX5 artifact, terminal restart, Strategy Tester or broker demo test has been completed. | Exact-source MetaEditor compile with zero errors, artifact hash/manifest, terminal tests and demo forward validation. |
| CI supply chain | Workflow dependencies include mutable action tags and unpinned Python package installation. | Pin actions to verified full commit SHAs; use a reviewed, locked dependency set with hashes; validate least-privilege workflow permissions and artifact provenance. |
| External bridge proposals | Legacy PR #1 and PR #6 contain a fixed external MT5 destination and account/market data payload; they are not part of main and must not be merged as-is. | Rebuild only with explicit endpoint allow-listing, TLS verification, data minimization, credential protection, replay protection, authenticated identity, audit and explicit user approval. |
| Independent review | No independent security/risk reviewer has signed off the complete EA, storage and CI threat model. | Independent review with findings and closure evidence. |

## CI and release workflow hardening now present on main

- Primary Python, Registry, Broker Intelligence and MT5 source workflows use immutable full-SHA action references and disable persisted checkout credentials.
- Android signed-release workflow is being hardened to require an annotated SemVer tag reachable from main, a protected `mgx-production-release` environment, environment-scoped signing secrets, and a matching APK signer certificate SHA-256 fingerprint.
- Python CI dependencies are pinned by exact versions and installed with binary-only resolution; this is not yet a hash-verified `--require-hashes` lock.
- Dependabot update checks are configured for Python, GitHub Actions and Android Gradle; updates do not auto-merge.

## Non-negotiable Stage A rules

- No live broker order submission, position modification or EA-driven close action.
- No network egress or external account-data transmission.
- Fail closed on missing, stale, malformed, contradictory or unauthenticated evidence.
- Do not silently initialize or lower historical risk state after missing/corrupt state.
- Keep PRs in Draft until exact-head CI and diff review pass. Do not merge automatically.
- Treat source-level tests as source evidence only, not compiled terminal verification.

## Current PR state at audit time

- PR #79: merged to main; source-level execution hard lock is now in main.
- PR #80: original stacked branch closed as superseded; its initial schema/privacy changes are present in main at `fb188774bd9999b556e8e95e798568eed41fafab`.
- PR #89: merged to main as `db0deaa5ae1822b6cae469e14822d2ec631718b4`; exact-head Python, Registry and Broker Intelligence workflows passed.
- PR #90: immutable action pins and checkout credential hardening merged to main as `7a0fdbba300f655fb0e6a791c1ddf4bad5d9985c`; Python, Registry, Broker Intelligence and MT5 source workflows passed.
- PR #91: Android release-environment, Python dependency pinning, Dependabot, and additional MT5 risk-state/input validation are under exact-head CI review.
- These source controls are not a substitute for compiled terminal and demo validation.
