# MGX Structural Hypothesis Generator

## Purpose
The new structural_hypothesis module adds deterministic, research-only candidate hypotheses from confirmed swing breaks and opposing-origin candles using the existing market_structure implementation.

## Input contract
- Caller-supplied chronological UTC OHLC candles.
- Explicit instrument, timeframe, dataset ID and SHA-256 dataset revision.
- Nonempty source IDs and persisted evidence record IDs.
- Optional inclusive as_of_index to enforce point-in-time analysis.

The module validates provenance identifiers and dataset-hash shape, but does not independently authenticate the source journal. Production callers must construct inputs from an accepted persisted GFIMAC snapshot and retain exact dataset-to-record lineage.

## Output
Each hypothesis contains direction bias, structure lifecycle status, origin/displacement timestamps, price zone, source/evidence references, deterministic structure identity, and opposing-structure references when present. Invalidated structures remain visible as invalidated research records rather than being silently promoted.

## Hard boundaries
- No fabricated data, entry trigger, entry/stop/target plan, score, probability, position sizing or risk/prop approval.
- No BUY/SELL order instruction. BUY/SELL is only a directional label for a structure hypothesis.
- is_trade_signal=false, execution_allowed=false, human_review_required=true.
- A structural hypothesis is not evidence of a predictive edge; independent historical validation, full costs, frozen holdout and walk-forward testing remain required.
- OHLC cannot model tick path, order flow, depth, liquidity or actual broker fills.
- Counter-structure references are not proof that no opposing evidence exists; missing evidence remains unknown.

## Next integration boundary
A caller may attach a hypothesis to the existing persisted-evidence intake and MIEDS opportunity assembly only after verifying that all referenced records are in the same accepted point-in-time snapshot. The analyst must still provide a separate validated trigger, entry map and required gates. This module does not bypass those requirements.
