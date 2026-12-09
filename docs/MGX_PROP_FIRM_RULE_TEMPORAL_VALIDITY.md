# MGX — Offline Prop-Rule Temporal Validity

## Purpose
The temporal module assesses manually imported snapshot chronology using an explicit UTC assessment time. It does not fetch or poll sources, interpret legal applicability, activate a rule, or enable execution.

## Assessment statuses
- INITIAL_SNAPSHOT_REQUIRES_REVIEW: no prior snapshot supplied.
- CURRENT_UNCHANGED: candidate version and hash equal the current snapshot.
- NOT_YET_EFFECTIVE: candidate effective date is later than assessment time.
- SCHEDULED_SUCCESSOR_NOT_YET_EFFECTIVE: later-effective successor imported but not yet effective.
- EFFECTIVE_SUCCESSOR_PENDING_REVIEW: later effective date has arrived, but human review remains mandatory.
- RETROACTIVE_EFFECTIVE_DATE_CONFLICT: candidate effective date precedes current snapshot.
- SAME_EFFECTIVE_DATE_CONFLICT: different documents claim the same effective date.
- INVALID_FUTURE_RETRIEVAL / INVALID_FUTURE_CURRENT_RETRIEVAL: retrieval timestamp is later than explicit assessment time.

## Pairwise conflict scan
The conflict scan detects different hashes reusing a version or claiming the same effective date within the exact same firm/product/phase. Different phases are never compared.

## Expiry limitation
The existing mgx.prop-rule-document.v1 schema has no expiry or superseded-at field. The engine therefore reports NOT_DEFINED_BY_SOURCE_SCHEMA and does not invent an expiry date or automatically mark a document expired. A future schema extension requires an explicit source-backed field and migration review.

## Commands
    python -m mgx.prop_firm_rule_temporal assess --candidate candidate.json --current current.json --as-of-utc 2026-12-09T12:00:00Z
    python -m mgx.prop_firm_rule_temporal conflicts --snapshots imported-snapshots.json

## Safety
Reports are local JSON and always set rules_activated=false and execution_allowed=false. Timestamps are caller-supplied for deterministic replay, not trusted timestamps. Source authenticity, completeness, legal interpretation and reviewer identity remain unverified. Tests use synthetic fixtures only.
