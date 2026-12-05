# MGX Persisted Evidence Intake

## Purpose

`mgx.persisted_evidence_intake` is a bounded intake layer between the canonical
Phase 3 provider-batch journal and human-led research assembly. It selects only
persisted records matching an explicit symbol, asset class, market scope and
category set, then delegates freshness, source and contradiction assessment to
the existing GFIMAC implementation.

## Required gates

- The replay cutoff must be an explicit UTC timestamp.
- The store must provide its point-in-time source registry, health map and
  revision snapshot.
- Every selected source must be reviewed, have a source revision, and have
  `RECENT_SUCCESS_REPORTED` health at the requested cutoff.
- Every requested category must have a matching `FreshnessPolicy`.
- GFIMAC fusion must accept every selected record without warnings, rejection
  or unresolved conflicts before the result is labelled
  `READY_FOR_ANALYST_ASSEMBLY`.

## Dispositions

- `INSUFFICIENT_DATA`: no persisted record matches the requested market scope.
- `BLOCKED`: source/revision/health checks fail or one or more records are not
  accepted by fusion.
- `WAIT_REVIEW_REQUIRED`: fusion reports a contradiction or quality warning.
- `READY_FOR_ANALYST_ASSEMBLY`: every selected record is accepted without
  warnings or conflicts. This is not a trade signal and is not an automatic
  MIEDS opportunity.

## Boundaries

This component does not fetch providers, assert that a source is connected,
schedule ingestion, construct MIEDS Opportunity objects, create ResearchPacket
objects, call a broker, or submit orders. It does not claim that a source's
operator-reported health observation is cryptographic proof of a live provider.
The next integration step must explicitly map validated evidence into typed
MIEDS opportunity contracts and retain their independent strategy, account,
prop-rule, council and human-approval gates.

All reports require human review and set `execution_allowed=False`.
