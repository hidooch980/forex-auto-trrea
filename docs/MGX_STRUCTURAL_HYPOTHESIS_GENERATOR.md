# MGX Structural Hypothesis Generator

## Purpose
The new structural_hypothesis module adds deterministic, research-only candidate hypotheses from confirmed swing breaks and opposing-origin candles using the existing market_structure implementation.

## Input contract
- Caller-supplied chronological UTC OHLC candles.
- Explicit instrument, timeframe, dataset ID and SHA-256 dataset revision.
- Nonempty source IDs and one unique persisted record ID per candle.
- An ordered per-candle evidence manifest containing record ID, source ID, UTC timestamp and exact OHLCV values.
- dataset_hash must equal the recomputed SHA-256 of the canonical dataset identity and complete candle manifest.
- Optional inclusive as_of_index to enforce point-in-time analysis.

The module checks exact candle-to-manifest equality, unique record IDs, source/evidence membership, and recomputes the canonical dataset SHA-256. Output evidence references are limited to manifest records at or before the selected cutoff. This proves internal payload consistency only; it does not independently authenticate the manifest against SQLite, GFIMAC, a source registry or a provider. Production callers must build and verify the manifest from one accepted persisted GFIMAC snapshot.

## Output
Each hypothesis contains direction bias, structure lifecycle status, origin/displacement timestamps, price zone, source/evidence references, deterministic structure identity, and opposing-structure references when present. Invalidated structures remain visible as invalidated research records rather than being silently promoted.

## Hard boundaries
- No fabricated data, entry trigger, entry/stop/target plan, score, probability, position sizing or risk/prop approval.
- No BUY/SELL order instruction. BUY/SELL is only a directional label for a structure hypothesis.
- is_trade_signal=false, execution_allowed=false, human_review_required=true.
- A structural hypothesis is not evidence of a predictive edge; independent historical validation, full costs, frozen holdout and walk-forward testing remain required.
- OHLC cannot model tick path, order flow, depth, liquidity or actual broker fills.
- Counter-structure references are not proof that no opposing evidence exists; missing evidence remains unknown.
- A valid manifest hash is not a digital signature, provider attestation or external immutable anchor; caller-supplied fabricated manifests remain possible until the persisted-snapshot adapter is implemented.

## Next integration boundary
A caller may attach a hypothesis to the existing persisted-evidence intake and MIEDS opportunity assembly only after verifying that all referenced records are in the same accepted point-in-time snapshot. The analyst must still provide a separate validated trigger, entry map and required gates. This module does not bypass those requirements.
