# MGX Production Readiness Gate

**Status:** Source and CI verified at code baseline `8e374c1e9258a0a8b375cc7831731531e1d7c184`; external operational gates remain blocked.  
**Purpose:** Prevent operational gaps from being represented as production-ready.

## Latest verified repository evidence

The current branch CI evidence was observed on commit `8e374c1e9258a0a8b375cc7831731531e1d7c184`:

- Python checks: passed. The run included the broker directory tests (21 passed), the main MGX test suite (114 passed, 29 skipped, 27 subtests passed), and the listed risk, portfolio, journal, chart, MIEDS, account-survival, and broker tests.
- MGX Registry Tests: passed.
- MT5 EA Source Validation: passed. This is source-contract validation and packaging, not MetaEditor compilation or terminal execution.
- Windows Engineering Build: passed. The artifact is explicitly an unsigned engineering artifact; it is not a signed installer or device-tested release.
- Android APK: debug APK build and release-variant compilation passed. The `signed-release` job was skipped on this non-tag event; no signed production APK was produced.
- The separate Broker Intelligence workflow reported failure with zero jobs. Its two broker test groups did run successfully inside the main Python checks, so the no-job workflow result remains a workflow/check-suite anomaly rather than a broker test failure.

These results establish CI verification only. They do not establish live service availability, deployment, production signing, or real-device operation.

## Explicit unresolved security and operational blockers

- Windows Gateway challenge fields include `owner_sid` and `process_image_identity`, but the repository-side protocol primitive does not itself prove those values came from the Windows operating system. Production use requires an OS-bound host implementation and adversarial tests against caller spoofing.
- The independent risk gate requires a trusted role/identity-bound signature verifier. That verifier is still an injected dependency, and the gate is not integrated as an operational approval path in the central orchestrator.
- The central orchestrator currently hard-codes `independent_review_complete=False`; it always returns `execution_allowed=False` and `command=None`.
- The local SQLite journal has append-only triggers and a verifiable hash chain, but privileged replacement of the database file remains possible. An independently protected external checkpoint and restore drill are still required.
- The production-readiness assessor is an evidence validator, not a live probe. It does not authenticate data providers, broker accounts, MT5 terminals, identity providers, or external backups.

## Required external gates

The readiness assessor requires explicit evidence for all of the following:

1. Authenticated live market-data provider.
2. Persistent scheduler/runtime with monitored retries and recovery.
3. Broker account snapshot adapter with account identity and freshness controls.
4. Trusted identity, MFA, scoped approvals and independent veto identity.
5. External backup target plus independently protected hash anchor.
6. MetaEditor compilation and real MT5 terminal/device tests.
7. Market-data backtester with realistic fills, spread, commission, swap, funding, slippage and market impact.
8. Operational control-center workflows and monitoring.

## Assessment semantics

The function mgx.production_readiness.assess_production_readiness() accepts typed evidence rows with a gate name, verification flag, evidence reference, verification timestamp and optional expiry.

- Missing, unverified, malformed, future-dated or expired evidence blocks readiness.
- Duplicate gate evidence is rejected.
- Complete evidence yields only READY_FOR_INDEPENDENT_REVIEW.
- The assessor always returns production_authorized=False and execution_allowed=False.
- A caller-provided evidence reference is not independently authenticated. This module does not probe a provider, inspect a broker account, validate an MT5 terminal, verify a digital signature or grant owner approval.

## Operational acceptance requirements

Before any gate can be considered externally satisfied, an independent reviewer must inspect the referenced artifact and confirm its provenance, scope, timestamp and reproducibility. For live providers and broker adapters, require authenticated read-only probes and failure/recovery tests. For MT5, retain compiler output and terminal logs from the exact release artifact. For backups, perform a restore drill to a separate destination and verify the external hash anchor.

## Current known posture

This repository's CI can test source contracts but cannot establish a continuously running service. No live market provider, broker account connection, external backup service, trusted identity provider, MT5 terminal, or production scheduler is implied by a passing CI run. Live order execution remains disabled.
