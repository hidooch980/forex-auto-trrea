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

The low-level function checks exact candle-to-manifest equality, unique record IDs, source/evidence membership, and recomputes the canonical dataset SHA-256. Each hypothesis now cites only its exact origin, broken swing, swing-confirmation and displacement candle records; unrelated candles are not presented as supporting evidence.

### Preferred persisted-snapshot API
Use `generate_structural_hypotheses_from_snapshot(snapshot)` for the integrated path. It derives candles and the manifest from one `PersistedEvidenceSnapshot`, and fails closed unless the snapshot is ready, the fusion is valid and warning/conflict/rejection-free, all records are accepted and scope-matched, timestamps are unique and not after the cutoff, timeframe is consistent, source revisions/health metadata are complete, and record/source manifests are unique. The returned report and hypotheses preserve `asset_class` and `market_scope`.

The snapshot adapter validates the supplied snapshot contract; it does not independently authenticate a caller-constructed snapshot object or anchor the SQLite journal externally. `RECENT_SUCCESS_REPORTED` remains a registry-reported health state, not a live network probe. The canonical SHA-256 detects content changes within the derived snapshot projection but is not a provider signature or external immutable anchor.

## Output
Each hypothesis contains direction bias, structure lifecycle status, origin/displacement timestamps, price zone, source/evidence references, deterministic structure identity, and opposing-structure references when present. Invalidated structures remain visible as invalidated research records rather than being silently promoted.

## Hard boundaries
- No fabricated data, entry trigger, entry/stop/target plan, score, probability, position sizing or risk/prop approval.
- No BUY/SELL order instruction. BUY/SELL is only a directional label for a structure hypothesis.
- is_trade_signal=false, execution_allowed=false, human_review_required=true.
- A structural hypothesis is not evidence of a predictive edge; independent historical validation, full costs, frozen holdout and walk-forward testing remain required.
- OHLC cannot model tick path, order flow, depth, liquidity or actual broker fills.
- Counter-structure references are not proof that no opposing evidence exists; missing evidence remains unknown.
- The low-level manifest API can still be supplied fabricated but internally consistent data. Prefer the persisted-snapshot API; even it cannot authenticate a caller-forged snapshot object or replace an externally anchored journal.

## Integration boundary
The snapshot adapter now binds structural hypotheses to the same accepted point-in-time GFIMAC snapshot contract used by the technical hypothesis generator. Downstream MIEDS opportunity assembly still requires its separate validated trigger, entry map, news/cost evidence and account-risk gates. Structural hypotheses do not bypass those requirements.
