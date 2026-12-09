# MGX DQ-03 / DQ-04 / DQ-06 Evidence Contract

**Status: contract and acceptance procedure only — none of these three gates is promoted to PASS by this document.**  
**Baseline:** `main` at `4935da4a2be647228518e9825801a9ee2c50db10` (2026-12-09).  
**Operating constraints:** offline/manual intake only; no paid feed, network polling, scraper, hosting, fabricated values, or execution authority.

This document closes ambiguity in what evidence is required. It does not manufacture the missing operator or publisher evidence.

## DQ-03 — expected market coverage, sessions, maintenance and holidays

### Existing capability

- `mgx/session_calendar.py` evaluates operator-defined weekday/time windows using IANA time zones.
- It handles overnight sessions and rejects ambiguous/nonexistent DST boundaries unless the operator supplies the correct fold.
- `mgx/data_quality.py` detects cadence gaps but explicitly requires the caller to account for sessions, holidays and DST.
- These components do not provide an authoritative global FX holiday calendar, broker trading hours, maintenance schedule, or proof that a declared schedule is complete.

### Required coverage manifest

One manifest must be supplied for each broker/server + symbol (or explicitly declared symbol class) + timeframe + effective-date interval. Required fields:

| Field | Requirement |
|---|---|
| `manifest_id` | Stable unique operator-generated ID |
| `broker_server_id` | Exact operator-observed MT5 server label; not authenticated identity |
| `symbol` | Exact broker symbol, including suffix/prefix |
| `timeframe` | One of the supported OHLC timeframes |
| `effective_from_utc`, `effective_until_utc` | Timezone-aware UTC interval, non-empty |
| `timezone_name` | IANA timezone; no fixed-offset substitute |
| `session_definition_version` | Version of the exact session definitions used |
| `session_windows` | Explicit weekday/open/close local-time definitions |
| `holiday_dates` | Explicit dates with a source/evidence reference; empty means none declared, not proof of no holidays |
| `maintenance_windows` | Explicit UTC intervals or an explicit `UNKNOWN` state |
| `expected_bar_cadence_seconds` | Positive integer for the selected timeframe |
| `coverage_owner` | Operator/reviewer identifier |
| `declared_at_utc` | UTC declaration time |
| `evidence_refs` | Local evidence references for broker schedule and holiday source |

### Acceptance rules

1. A schedule is not broker-verified merely because it uses a valid IANA timezone.
2. Missing holiday or maintenance evidence must be represented as `UNKNOWN`, never silently interpreted as continuous trading.
3. Session boundaries that encounter DST ambiguity/nonexistence remain invalid until explicit operator resolution.
4. Expected candle gaps inside declared closed windows may be classified as expected closures; gaps outside them remain reviewable anomalies.
5. The schedule must be versioned. A changed broker schedule, DST rule evidence, symbol specification or holiday source requires a new version.
6. Coverage is `OPERATOR_DECLARED_UNVERIFIED` until the schedule is compared with broker-published terms and observed terminal behavior. Only a documented review can promote it.
7. No synthetic bars may be inserted to make coverage appear complete.

**Current disposition:** DQ-03 remains OPEN. The code can evaluate explicit schedules, but no complete broker/server/symbol coverage manifests or reviewed holiday/maintenance evidence have been supplied.

## DQ-04 — publisher snapshot, revision and calendar completeness

### Existing capability

`mgx/economic_calendar.py` validates the event-row schema, timezone-aware timestamps, HTTPS source URLs, event IDs, observed-at time, revisions for rescheduled events, raw import SHA-256, stale calendar age and manually reviewed exact-host allowlists.

The parser cannot prove that the supplied rows are the publisher's complete calendar, authenticate a publisher, or establish that a publisher snapshot/version was captured without omission.

### Required snapshot envelope

Keep the existing event CSV schema stable. Store a separate envelope alongside each imported CSV:

| Field | Requirement |
|---|---|
| `snapshot_id` | Stable unique ID for this exact publisher snapshot |
| `source_id` | Must match the reviewed source registry |
| `publisher_name` | Publisher's displayed name |
| `publisher_snapshot_version` | Publisher version/revision if explicitly provided; otherwise `NOT_PUBLISHED` |
| `publisher_published_at_utc` | Publisher publication timestamp if supplied; otherwise `UNKNOWN` |
| `captured_at_utc` | Operator capture timestamp |
| `source_url` | Exact HTTPS page/file URL |
| `raw_sha256` | SHA-256 of exact source bytes, not a reserialized table |
| `reported_period_start_utc`, `reported_period_end_utc` | Explicit period the publisher says the snapshot covers |
| `expected_event_count` | Only if the publisher explicitly supplies a count |
| `imported_event_count` | Count parsed from the CSV |
| `pagination_or_page_count` | Captured page/file count where applicable; otherwise `UNKNOWN` |
| `revision_reference` | Publisher's revision/correction reference or `NONE_STATED` |
| `capture_method` | `MANUAL_DOWNLOAD` or `MANUAL_TRANSCRIPTION` |
| `operator_id` | Operator who captured and checked the file |
| `completeness_review` | `NOT_REVIEWED`, `MATCHED_TO_PUBLISHER`, or `INCOMPLETE_OR_CONFLICTED` |

### Acceptance rules

1. Do not equate imported row count with publisher completeness.
2. If the publisher does not publish a version, publication timestamp, expected count or pagination count, preserve `NOT_PUBLISHED`/`UNKNOWN`; do not infer them.
3. `MATCHED_TO_PUBLISHER` requires a recorded manual comparison of the exact source snapshot and imported rows, including pagination and revisions where applicable.
4. A changed publisher page or corrected release requires a new snapshot; never overwrite the prior raw bytes or hash.
5. An exact-host allowlist is a governance check, not publisher authentication.
6. A valid hash proves byte identity only; it does not prove origin, publication time or completeness.
7. Missing, stale, revised-but-unreconciled or incomplete snapshots must produce a WAIT/review disposition. They cannot clear MIEDS or grant execution permission.

**Current disposition:** DQ-04 remains OPEN. Existing CSV provenance is useful but lacks a separately reviewed publisher snapshot envelope and completeness evidence.

## DQ-06 — canonical currencies, instruments and broker symbol aliases

### Required distinction

MGX must distinguish:
- ISO 4217 alphabetic currency code;
- non-currency commodity/metal code used by a product (for example XAU or XAG);
- canonical FX pair (base + quote);
- broker-specific tradable symbol (which may contain suffixes/prefixes);
- exchange contract/instrument identifier.

A regex that accepts three-to-eight alphanumeric characters is syntax validation only. It is not proof that a code is a valid currency or that a broker symbol maps to the intended instrument.

### Required registries

**Currency registry** (versioned, controlled data):
- `currency_code`
- `code_type` (`ISO4217_CURRENCY`, `METAL_CODE`, or another explicitly reviewed type)
- `display_name`
- `valid_from`, `valid_until` where known
- `registry_version`
- `authority_reference`
- `review_status`

**Canonical instrument registry:**
- `instrument_id`
- `instrument_type` (`FX_SPOT`, `FX_FORWARD`, `FUTURE`, `OPTION`, etc.)
- `base_code`, `quote_code` for FX pairs
- `canonical_symbol`
- `contract_multiplier`, `price_scale`, `tick_size` only when supported by a primary contract specification
- `valid_from`, `valid_until`
- `registry_version`
- `authority_reference`
- `review_status`

**Broker alias mapping:**
- `broker_server_id`
- `exact_broker_symbol`
- `instrument_id`
- `broker_contract_spec_reference`
- `observed_at_utc`
- `operator_id`
- `mapping_status` (`UNVERIFIED`, `REVIEWED`, `REJECTED`)

### Acceptance rules

1. Never strip a broker suffix/prefix or infer a pair from a similar-looking symbol.
2. Unknown or ambiguous codes/symbols must be rejected or quarantined, not guessed.
3. Validate base and quote independently against the versioned registry; reject identical base/quote unless an instrument definition explicitly permits it.
4. Keep metals and other non-currency products distinct from ISO currency codes.
5. A broker alias is not accepted until checked against that broker server's symbol specification in MT5.
6. Contract multiplier, tick size, digits, profit currency and margin currency must come from the broker's actual specification; no defaults may be invented.
7. Historical mapping changes must be effective-dated. Do not rewrite prior records with a new alias.
8. Currency strength and cross-market calculations must disclose incomplete pair-universe coverage and must not silently treat missing pairs as zero.

**Current disposition:** DQ-06 remains OPEN. Existing modules perform basic string validation and currency exposure calculations, but a canonical, reviewed currency/instrument registry and broker-specific alias evidence are not yet established.

## Fail-closed integration requirements

Until the corresponding evidence exists:

- DQ-03 unknown schedule/holiday coverage => `COVERAGE_UNKNOWN` and data-quality WAIT.
- DQ-04 missing snapshot/completeness review => `CALENDAR_COMPLETENESS_UNKNOWN` and calendar WAIT.
- DQ-06 unknown/ambiguous currency or instrument mapping => `INSTRUMENT_MAPPING_UNKNOWN` and analysis quarantine.
- All three remain research/data-quality controls only; they do not enable trading.
- The global defaults remain `NO_TRADE` and `execution_allowed=false`.

## Work needed to close the gates

| Gate | Code/contract work | External evidence still required |
|---|---|---|
| DQ-03 | Coverage manifest schema, validator, diagnostics integration and tests | Broker-specific sessions, holiday/maintenance sources, operator review |
| DQ-04 | Snapshot-envelope schema, validator, importer linkage and tests | Exact publisher snapshot bytes, revision and completeness comparison |
| DQ-06 | Versioned currency/instrument registry, alias validator and tests | Authoritative registry snapshot and MT5 broker symbol specifications |

A gate may be marked PASS only when both the code checks and its required evidence are present. Documentation, CI, or a syntactically valid sample alone is not sufficient.


## Runtime enforcement amendment — PR #199 (2026-12-09)

- `CoverageManifest` now has an explicit `review_status` plus reviewer and review timestamp. A manifest defaults to `UNVERIFIED`; its `is_covered()` method returns false unless broker schedule, holiday evidence and maintenance state are explicitly reviewed.
- A reviewed coverage manifest requires a reviewer, UTC review timestamp, broker schedule evidence and holiday-calendar evidence. An empty holiday list must still have evidence that the holiday calendar was checked; empty no longer means verified no-holiday coverage.
- The persisted opportunity-ranking path now requires a typed `DQEvidenceContext` for every opportunity. Missing or invalid DQ evidence is rejected or routed to WAIT/INSUFFICIENT_DATA. A reviewed holiday or maintenance closure becomes NO_TRADE.
- The ranking audit event stores the exact coverage manifest, calendar snapshot and imported calendar bytes metadata, instrument registry snapshot/hash, currency registry entries, DQ status and exact broker identity for replay and review.
- The technical Account Survival → ranking path now requires the same DQ context; it cannot call persisted ranking without it.
- DQ-03/04/06 are still **not globally PASS**. Test fixtures prove software behavior only. Real broker schedule, holiday review, publisher comparison and exact broker symbol specifications still need operator-supplied evidence.
- PR #199 remains pending CI; no merge or demo readiness increase is claimed.
