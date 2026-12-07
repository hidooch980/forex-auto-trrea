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
| CI supply chain | Main workflows pin actions to immutable full commit SHAs and disable persisted checkout credentials. PR #103 commits a 21-package Linux x86_64 / CPython 3.11 SHA-256 wheel lock; CI downloads with hashes, compares the wheelhouse to the committed lock, and installs with --require-hashes. | Add artifact provenance and a separately reviewed cross-platform lock if CI expands beyond the pinned runner platform. |
| External bridge proposals | Legacy PR #1 and PR #6 contain a fixed external MT5 destination and account/market data payload; they are not part of main and must not be merged as-is. | Rebuild only with explicit endpoint allow-listing, TLS verification, data minimization, credential protection, replay protection, authenticated identity, audit and explicit user approval. |
| Android release controls | Protected environment reviewers, environment signing secrets/fingerprint, and restricted `v*` tag creation are not configured or independently verified. | Configure and verify `mgx-production-release`, required reviewers, environment-only secrets, certificate fingerprint variable, and tag ruleset before any signed release. |
| Android dependency integrity | Main verifies the official Gradle 8.9 binary distribution SHA-256. PR #103 generates a candidate Gradle verification file; PR #104 adds a fail-closed structural validator in CI (component uniqueness, nonempty artifact lists, exactly one valid SHA-256 per artifact, and metadata verification enabled). Strict dependency verification is not yet enforced. | Independently review and commit the candidate metadata, then run debug and signed-release builds with `--dependency-verification=strict`; retain first-download provenance limitations. |
| Independent review | No independent security/risk reviewer has signed off the complete EA, storage and CI threat model. | Independent review with findings and closure evidence. |

## Non-negotiable Stage A rules

- No live broker order submission, position modification or EA-driven close action.
- No network egress or external account-data transmission.
- Fail closed on missing, stale, malformed, contradictory or unauthenticated evidence.
- Do not silently initialize or lower historical risk state after missing/corrupt state.
- Keep PRs in Draft until exact-head CI and diff review pass. Do not merge automatically.
- Treat source-level tests as source evidence only, not compiled terminal verification.

## Current PR state — refreshed after PR #92 merge

- PR #91: superseded; do not merge.
- PR #92: merged into main as `88575c88125f52d004ecec8fddb3e06f7b111e81`.
- Exact merge-commit workflows: Python checks passed; MT5 EA source validation passed; Android Debug APK build and artifact upload passed; signed release was skipped by design. No signed APK was published.
- The merged revision has not been compiled by MetaEditor and has not passed Strategy Tester or broker demo. No live broker integration is enabled.
- Release environment secrets/reviewers, tag protections and branch protection are not independently verified. Do not publish a signed release until these controls are configured and verified.
- Python dependency pins are exact versions but not hash-locked. Android Gradle distribution checksum and dependency verification remain separate work items.

## PR #91 security hardening carried forward to v4

- Android release workflow: debug/release permissions are separated; stable annotated SemVer tags must be reachable from main; signing secrets are environment-scoped and signer certificate SHA-256 must match the protected environment value. Missing configuration fails closed.
- CI: PR #103 adds a 21-package Linux x86_64 / CPython 3.11 SHA-256 lock and installs with `--require-hashes --only-binary=:all:`. Dependabot checks pip, Actions and Gradle without auto-merge.
- MT5 risk state: durable snapshot recovery validates identity and risk inputs; corrupt or incomplete lock state fails closed; daily-lock state without a day marker remains latched until validated rollover. Local checksum is non-cryptographic and does not provide authenticity or anti-rollback.
- Regression coverage added for release workflow controls, supply-chain pins, risk lock recovery and market-data validation. PR #103 is the current Stage A follow-up; its exact-head CI is pending.
- This ledger does not claim that GitHub environment secrets/reviewers, tag rulesets, branch protection, Gradle verification, MetaEditor compilation, terminal runtime tests, Strategy Tester, broker demo, or independent security review are complete.


## Stage A supply-chain follow-up — PR #103

- Python CI dependencies: 21 exact package versions are pinned with SHA-256 wheel hashes for Linux x86_64 / CPython 3.11. CI verifies the downloaded wheelhouse against the committed lock and installs with `--require-hashes --only-binary=:all:`. The lock is scoped to the current CI runner platform.
- Android CI: the official Gradle 8.9 binary distribution SHA-256 is checked before execution. CI also generates a candidate Gradle dependency verification metadata artifact for review; the metadata is not yet committed or enforced in strict mode.
- No Android signed release is authorized. No live trading, broker execution, or external account-data transmission is enabled.

- Main commit `17834d1ca35c1f35fdce6e600faf296155e72669` now contains the official Gradle 8.9 distribution checksum verification. PR #103 preserves that implementation and adds candidate dependency-verification metadata generation.


## Stage A Gradle metadata audit follow-up — PR #104

- Adds a standard-library XML validator for Gradle dependency verification metadata.
- CI now rejects malformed XML, an unexpected root, missing configuration, disabled metadata verification, duplicate component coordinates, empty component artifact lists, missing artifact names, zero or multiple SHA-256 entries, and malformed digests.
- The validator reports component, artifact and checksum totals before the candidate is uploaded.
- This is structural validation only. It does not authenticate the first download of dependencies and does not replace independent metadata review.
- Strict Gradle dependency verification remains a separate gate until the candidate file is committed and both debug and signed-release build commands enforce strict mode.
