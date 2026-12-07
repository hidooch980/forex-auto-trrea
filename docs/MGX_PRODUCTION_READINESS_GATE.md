# MGX Production Readiness Gate

**Status:** Source and CI verified at code baseline `fa3ed5047a329c6140db9de900ecda2939be8837`; external operational gates remain blocked.  
**Purpose:** Prevent operational gaps from being represented as production-ready.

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
