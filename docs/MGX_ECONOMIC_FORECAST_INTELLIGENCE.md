# MGX Economic Forecast Intelligence — Architecture and Acceptance

**Owner:** Financial Intelligence Core (FIC)  
**Implementation:** `mgx/economic_forecast.py`  
**Calendar implementation:** `mgx/economic_calendar.py`  
**Posture:** research-only, point-in-time, `NO_TRADE`, execution disabled

## Research findings and source hierarchy

Economic calendars commonly distinguish the official released value (Actual), the prior-period value (Previous), survey consensus (Forecast), and a provider's own model projection. Trading Economics explicitly distinguishes consensus from its own model forecast and documents revised previous values, source attribution, importance and update timestamps. These are different evidence classes and must never be collapsed into one number.

The Philadelphia Fed's Livingston Survey publishes mean, median and individual economist forecasts plus dispersion measures. It is a useful model for retaining forecast distribution and sample coverage rather than displaying a naked point estimate. Central-bank projections (for example, FOMC Summary of Economic Projections) are official conditional policy projections, not a market-consensus survey. They must be labeled separately.

Official statistical agencies and central banks remain the authority for actual releases. Forecasts are expectations from surveys, providers, central-bank projection rounds or MGX models; they are not official actual data.

Source research:
- Trading Economics calendar schema: https://docs.tradingeconomics.com/economic_calendar/schema/
- Trading Economics API calendar methodology and point-in-time support: https://tradingeconomics.com/calendar/api
- Philadelphia Fed Livingston Survey and forecast distributions: https://www.philadelphiafed.org/surveys-and-data/real-time-data-research/livingston-survey
- Congressional Research Service, Economic Forecasts and Projections: https://www.everycrsreport.com/files/2026-06-11_R47295_1ef13b73d1d829ca186d168855b735fc34e9964d.html
- Bank of Canada Staff Working Paper 2024-12 describes macro news surprise as official first release minus pre-release survey expectation, and standardizes by historical variability: https://www.bankofcanada.ca/wp-content/uploads/2024/04/swp2024-12.pdf

No paid provider, key, API, subscription or recurring cost is approved or configured by this work. Trading Economics is documented as a potential provider contract only; its live API is not activated. Free official forecast surveys and central-bank projections are separate source classes and often do not cover every high-frequency release.

## Canonical evidence model

### Event and schedule
- Stable event ID, country, currency, indicator series ID, event category and impact.
- Scheduled UTC timestamp plus timing precision (exact / estimated / date-only).
- Publisher timezone and local display conversion are presentation fields only.
- Status: scheduled, released, postponed/rescheduled or cancelled.
- Source ID, official publisher URL, source update timestamp, import timestamp and raw SHA-256.
- Reference period, unit, seasonal adjustment, annualization and transformation.

### Forecast snapshots (immutable point-in-time records)
Every forecast is a separate observation, not an overwrite of the event:
- provider ID/name and forecast kind: CONSENSUS, PROVIDER_MODEL, CENTRAL_BANK, MGX_INTERNAL;
- numeric value, unit, target/reference period and captured-at UTC;
- sample size, median/mean, low/high range or dispersion where supplied;
- source URL, source update timestamp, collection timestamp and raw hash;
- revision/vintage ID and status.
A forecast must be captured before the event's actual release. After release it is frozen for that event vintage. New forecast observations create new snapshots, never overwrite the earlier pre-release value.

### Official actual and revisions
- Actual value, official publisher/source URL, first publication timestamp and release vintage.
- Previous value as it was known before release, revised previous value and revision identifier are separate fields.
- Never substitute a revised value for the first print in event-surprise research.
- Missing is null/unknown, never zero.
- Actual and forecast must match series, unit, transformation, seasonal adjustment and reference period before comparison.

## Forecast intelligence calculations

1. **Consensus:** median (and mean only when provider methodology is known) across unique provider forecasts for the same event, series, unit, period and point-in-time cutoff.
2. **Dispersion:** provider count, minimum/maximum, range and provider-reported distribution. Low sample count is explicitly marked; do not imply statistical confidence from a few vendors.
3. **Raw surprise:** first official actual minus the frozen pre-release forecast. Direction is only arithmetic above/below/in-line; it is not automatically bullish/bearish for the currency.
4. **Standardized surprise:** raw surprise compared with historical surprises for the same series and unit using prior observations only. Requires a minimum history; zero variance or insufficient sample returns unavailable.
5. **Forecast accuracy:** MAE, RMSE and mean error/bias by provider, series and unit. Do not mix providers, units, transformations, seasonal adjustments or target periods. Scores are descriptive until walk-forward/out-of-sample validation and adequate sample count.
6. **Revisions:** track forecast revisions before release and actual/previous revisions after release. Preserve point-in-time snapshots for honest backtests.
7. **MGX model forecasts:** remain a separate forecast kind with model/version hash, feature cutoff, training window, target horizon and out-of-sample metrics. They are not consensus and are disabled until independently validated.

## Integration into MGX

- Economic Calendar Engine provides schedule, status and event metadata.
- Economic Forecast Intelligence provides snapshots, consensus, dispersion, surprise and provider accuracy.
- News Intelligence provides narrative context with its own source/time provenance.
- FIC composes these inputs into a timestamped macro dossier.
- Market Regime and per-symbol councils receive only events mapped to the symbol's currencies and valid point-in-time evidence.
- Risk Guardian and independent Prop Compliance Gate retain veto authority; configured broker/prop restrictions override generic calendar windows.
- MIEDS requires source provenance, freshness, mapping and evidence integrity; an offline import cannot mark a source healthy.
- EA receives no automatic execution permission from calendar or forecast outputs.

## Current implementation boundary

Implemented in this change:
- strict offline CSV event intake, UTC normalization, event-risk windows and stale fail-closed dispositions;
- forecast snapshot validation, pre-release timestamp enforcement, source provenance, range/sample validation;
- same-event/unit/period consensus summary, actual-minus-forecast surprise, prior-history standardized surprise;
- provider/series/unit-separated MAE, RMSE and bias metrics;
- FIC architecture registration and CI test suites.

Not implemented or not verified:
- live provider ingestion, API polling, subscriptions or scheduler;
- automatic mapping of every global release to all MGX symbols;
- complete historical point-in-time forecast and first-print database;
- MGX predictive models, training, calibration or walk-forward performance;
- desktop notifications, MT5 integration, or EA event enforcement;
- provider licensing/redistribution rights or source authenticity for manually supplied CSV.

Until those gates are satisfied, the data are unverified research inputs and the system stays `NO_TRADE`.
