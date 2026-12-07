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

### Input and privacy hardening (PR #87 / PR #89 — merged)
- CSV headers must contain required columns, may contain only the optional legacy `broker_server` field, and may not contain duplicate names.
- Unknown fields (including account/identity fields) are rejected before rows are processed.
- Rejected rows persist only a fixed rejection subject, reason, and stable row digest; untrusted source identity fields are not copied into journal payloads or subject IDs.
- Rows with extra or missing CSV cells are rejected; extra-cell content is represented only by a digest for idempotency.
- Midpoint arithmetic uses a difference-based form to avoid intermediate overflow for large finite quotes.
- Broker-server identity is restricted to a conservative safe-character set to reject formula/control injection.
- Regression tests cover unknown sensitive columns, duplicate headers, malformed row shape, raw-row minimization, spreadsheet-formula-like identity values, midpoint overflow, and all EA trade mutation call sites.

## Known security blockers — not represented as fixed

| Area | Current evidence | Required closure evidence |
|---|---|---|
| Durable risk-state authenticity | Snapshot checksum is a custom non-cryptographic checksum. It detects accidental corruption but does not authenticate data against a local attacker who can edit the file and recompute the checksum. | OS-backed protected key or independently authenticated signature/MAC, plus threat-model review and tamper tests. Do not claim tamper-proof storage before this exists. |
| Anti-rollback | Snapshot is local; no independent monotonic counter or external immutable anchor exists. | Protected monotonic state or separately controlled external anchor, restore/rollback tests. |
| Local file protection | Risk snapshots and audit files are local terminal files. Their confidentiality and access control depend on the host OS/user profile. | Documented restrictive OS ACLs, encryption-at-rest decision, backup/restore and multi-user tests. |
| MT5 compilation/runtime | No MetaEditor compile, EX5 artifact, terminal restart, Strategy Tester or broker demo test has been completed. | Exact-source MetaEditor compile with zero errors, artifact hash/manifest, terminal tests and demo forward validation. |
| CI supply chain | Main workflows pin actions to immutable full commit SHAs and disable persisted checkout credentials. PR #101 carries a 21-package Linux x86_64 / CPython 3.11 SHA-256 wheel lock; CI downloads with hashes, compares the wheelhouse to the committed lock, and installs with --require-hashes. Exact-head CI passed. | Add artifact provenance and a separately reviewed cross-platform lock if CI expands beyond the pinned runner platform. |
| External bridge proposals | Legacy PR #1 and PR #6 contain a fixed external MT5 destination and account/market data payload; they are not part of main and must not be merged as-is. | Rebuild only with explicit endpoint allow-listing, TLS verification, data minimization, credential protection, replay protection, authenticated identity, audit and explicit user approval. |
| Android release controls | Protected environment reviewers, environment signing secrets/fingerprint, and restricted `v*` tag creation are not configured or independently verified. | Configure and verify `mgx-production-release`, required reviewers, environment-only secrets, certificate fingerprint variable, and tag ruleset before any signed release. |
| Android dependency integrity | PR #101 verifies Gradle 8.9 against the official SHA-256 before extraction; exact-head Android build passed. Gradle generated a candidate verification file with 234 components and 409 SHA-256 records; strict enforcement is not yet committed. | Review and commit the candidate metadata, then run all Android builds with --dependency-verification=strict. |
| Independent review | No independent security/risk reviewer has signed off the complete EA, storage and CI threat model. | Independent review with findings and closure evidence. |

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
- PR #87: initial CSV schema/privacy hardening merged to main as `fb188774bd9999b556e8e95e798568eed41fafab`.
- PR #89: malformed CSV row and rejected-identity hardening merged as `db0deaa5ae1822b6cae469e14822d2ec631718b4`; exact-head Python, Registry and Broker Intelligence checks passed.
- PR #90: immutable action pins and checkout credential hardening merged as `7a0fdbba300f655fb0e6a791c1ddf4bad5d9985c`; Python, Registry, Broker Intelligence and MT5 source validation passed.
- PR #91: superseded by PR #92; do not merge the stale, diverged branch.
- PR #92: merged into main on 2026-12-07 as `88575c88125f52d004ecec8fddb3e06f7b111e81`. The rebased Stage A release/security hardening is now on main. Post-merge Python checks completed 50/50 steps successfully; MT5 source validation succeeded; Android Debug APK build and artifact upload succeeded. Signed release was skipped by design.
- PR #92 merge does not verify repository environment reviewers, release secrets/fingerprint, tag protections, Gradle dependency verification metadata, or real terminal execution. These remain explicit external/next-stage gates.

## PR #91 security hardening carried forward to v4

- Android release workflow: debug/release permissions are separated; stable annotated SemVer tags must be reachable from main; signing secrets are environment-scoped and signer certificate SHA-256 must match the protected environment value. Missing configuration fails closed.
- CI: Python dependencies are pinned to exact versions and installed binary-only; this is not a hash-verified `--require-hashes` lock. Dependabot checks pip, Actions and Gradle without auto-merge.
- MT5 risk state: durable snapshot recovery validates identity and risk inputs; corrupt or incomplete lock state fails closed; daily-lock state without a day marker remains latched until validated rollover. Local checksum is non-cryptographic and does not provide authenticity or anti-rollback.
- Regression coverage added for release workflow controls, supply-chain pins, risk lock recovery and market-data validation. The predecessor branch passed exact-head Python CI; this v4 branch requires fresh exact-head checks.
- This ledger does not claim that GitHub environment secrets/reviewers, tag rulesets, branch protection, Gradle verification, MetaEditor compilation, terminal runtime tests, Strategy Tester, broker demo, or independent security review are complete.


## Stage A supply-chain hardening follow-up

- Branch `mgx/supply-chain-integrity-stage-a-v1` adds a pinned Gradle 8.9 distribution download and SHA-256 verification using the official Gradle release checksum. The checksum is sourced from the Gradle release-checksums reference; exact-head Android CI must still prove the download/build path.
- The branch also adds a deterministic wheelhouse-to-requirements hash-lock generator. CI now downloads the exact wheelhouse with --require-hashes, regenerates the canonical lock, compares it byte-for-byte with the committed lock, and installs using --require-hashes --only-binary=:all:. Exact-head Python checks passed. This lock is scoped to the current Ubuntu/Python 3.11 CI runner.
- No Android signed release is authorized. No live trading, broker execution, or external account-data transmission is enabled.

- Gradle metadata candidate structural audit: 234 components, 409 artifacts, 409 well-formed SHA-256 values, no duplicate components or empty component records; Gradle metadata verification is enabled and signature verification is disabled. This structural review does not independently authenticate first-download provenance. The file remains a CI artifact; strict dependency verification is not yet enabled.
