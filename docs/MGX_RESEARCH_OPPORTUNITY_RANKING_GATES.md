# MGX Research Opportunity Ranking Gates

## Purpose

This layer adds explicit research-context gates around the existing MIEDS
opportunity scanner. It is not a second scoring engine and does not replace
MIEDS risk, prop, source-health, session, trigger, lifecycle, or audit controls.

## Required context before ranking

Each opportunity must have a typed context containing:

- Multi-timeframe state exactly `VALIDATED`.
- News state `ASSESSED` or explicit `NO_MATCHING_NEWS`. Blocked, unknown,
  unmapped, or unassessed news remains in WAIT.
- Six explicitly supplied cost components: spread, commission, swap, funding,
  slippage, and market impact.
- A declared three-letter cost currency and cost basis so amounts are not
  silently compared across unlike units.
- Observation timestamps for every supporting and contradictory evidence ID.

Missing cost fields or timestamps do not receive defaults. Negative, non-finite,
boolean, or unknown cost components are invalid input. Future evidence is
rejected; stale evidence waits.

## Ranking semantics

After these gates pass, the adapter delegates to the canonical MIEDS scanner,
which still checks opportunity freshness, data verdict, expiry, risk/prop gates,
source health, session state, material conflicts, trigger confirmation, and
the existing baseline score.

The six cost values are completeness gates only in this version. They are not
converted into score points or used to estimate net expectancy. The existing
MIEDS score remains an unvalidated baseline, not a calibrated probability or
performance claim. No numeric confidence is created here.

## Authority boundary

A ranked item is only `CANDIDATE_FOR_HUMAN_REVIEW`. The report always sets
`human_review_required=True` and `execution_allowed=False`. No broker adapter,
order route, autonomous action, provider, scheduler, or persistent runtime is
added. Risk and prop vetoes remain authoritative.
