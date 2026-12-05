# MGX News Evidence Mapping Hardening

## Explicit symbol attribution

A news/economic record must explicitly declare a non-empty `affected_symbols` list. The board does not default a missing mapping to the requested instrument. This prevents a generic or unmapped headline from being presented as instrument-specific evidence.

## Scope integrity

Every news record must match the requested persisted snapshot's:
- symbol,
- asset class,
- market scope.

The news snapshot and OHLC snapshot must also share the same exact UTC as-of cutoff. Record publication time must match its canonical event time, and future records are rejected.

## Interpretation boundary

The mapping establishes only that the source explicitly associates the item with an instrument. It does not establish direction, causality, expected price impact, sentiment, or a trading opportunity. Event impact labels remain source-provided classifications and require analyst review.
