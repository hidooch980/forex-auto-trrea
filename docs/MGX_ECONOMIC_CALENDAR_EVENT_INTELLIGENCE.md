# MGX Economic Calendar & Event Intelligence

**Canonical implementation:** `mgx/economic_calendar.py`  
**Architecture owner:** MGX Financial Intelligence Core (FIC)  
**Execution posture:** offline research input only; `NO_TRADE`; execution disabled

## Scope

This component is the economic-calendar capability already reserved inside FIC. It is not a second news system. It consumes operator-supplied CSV from a source reviewed outside MGX and evaluates deterministic currency-specific event windows.

It currently does **not** download, scrape, poll, subscribe to, or authenticate any live economic-calendar provider. It does not create alerts or run a background scheduler. The sample file is a schema example, not real calendar data.

## CSV contract

Required columns:

- `event_id`: stable unique event identifier within one import
- `source_id`, `source_name`, `source_url`: source provenance; URL must be HTTPS
- `country`: ISO-3166 alpha-2 or `GLOBAL`
- `currency`: semicolon-separated codes such as `USD;EUR`
- `event_name`, `impact`: provider/editor event label and LOW/MEDIUM/HIGH/CRITICAL
- `release_at_utc`, `observed_at_utc`: timezone-aware ISO timestamps
- `status`: SCHEDULED, RELEASED, CANCELLED, or RESCHEDULED

Optional columns: `previous`, `forecast`, `actual`, `unit`, `revision`.

All times are normalized to UTC. The importer rejects duplicate IDs, missing/unknown columns, non-HTTPS provenance, invalid country/currency/impact/status, timezone-naive timestamps, non-finite numeric values, observations later than the import time, actual values on non-released events, and rescheduled events without a revision marker.

Actual-minus-forecast surprise is computed only when both values are present, in the publisher-supplied unit. It is not a forecast of currency direction or market impact. No cross-provider unit normalization is attempted.

## Risk windows

Default deterministic windows:
- HIGH/CRITICAL: 60 minutes before through 30 minutes after release
- MEDIUM: 15 minutes before through 10 minutes after release
- LOW: no automatic window

Boundaries are inclusive. Currency filtering is explicit. Cancelled events are excluded. Stale calendar imports return `WAIT_CALENDAR_STALE`; scheduled/rescheduled events whose release time has passed return `WAIT_EVENT_STATUS_STALE`. A high-impact event in-window returns `WAIT_HIGH_IMPACT_EVENT`; medium returns `CAUTION_MEDIUM_IMPACT_EVENT`.

These are conservative research dispositions, not a complete broker/prop-firm news restriction engine. Prop rules can impose longer or different windows and remain independently authoritative. Missing, stale, unverified, or conflicting data must not be interpreted as a safe window.

## Integration and limits

- Registered in the canonical 16-engine architecture under FIC; existing `modules/news_ai` remains the news analysis owner.
- Event metadata can be supplied to symbol research only when currency mapping and point-in-time cutoffs are explicit.
- A calendar import is `UNVERIFIED_IMPORT`; the module does not register source-health success, clear MIEDS, or persist records automatically.
- A raw CSV hash proves byte identity, not publisher authenticity or completeness.
- No named-source guarantee is implied by a user-supplied URL.
- No trade signal, price direction, probability, or execution authority is emitted.
- Local Windows/MT5 runtime, live provider access, official-source verification, notifications, and prop-rule-specific calendar enforcement remain separate acceptance gates.

## Tests

`python -m unittest mgx.tests.test_economic_calendar -v`

Tests cover provenance, CSV schema, UTC normalization, numeric finiteness, actual/forecast surprise, duplicate IDs, stale imports, stale scheduled events, currency filters, cancelled events, inclusive risk windows, and fail-closed dispositions.
