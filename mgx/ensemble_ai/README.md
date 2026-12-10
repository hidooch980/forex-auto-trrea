# Forex AI Hybrid Scalper — Ensemble Brain v1

Standalone offline research/training scaffold for an MLP + LSTM + XGBoost ensemble with a manual retraining and review workflow.
**Not connected to the canonical MGXCore, EA or a live trading system.** The MT5 adapter is read-only; order execution is deliberately not implemented. Model outputs are experimental research artifacts and cannot authorize trades.

## Design
- Three classifiers estimate `down / flat / up` probabilities.
- A validation-only soft-voting layer combines their probabilities.
- Walk-forward evaluation uses chronological splits; no random shuffling.
- The training command writes a candidate model atomically. `weekly_retrain.py` is a manual checklist only; it is not a scheduler. Promotion validates metrics, schema and SHA-256 hashes, and requires a trusted application-supplied approval verifier; no built-in verifier or automatic promotion is provided.
- Model artifacts are versioned and accompanied by metrics and feature schema.
- Risk checks are separate from model inference.
- MT5 integration is read-only and rejects trade requests.

## Install
Python 3.11+ required by the repository package metadata.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
```

## Data contract
CSV columns: `time, symbol, timeframe, open, high, low, close, tick_volume, spread` (volume/spread are optional).
The pipeline requires one symbol and one timeframe per CSV, explicit timezone-aware bar timestamps, unique completed-bar times, positive finite OHLC values and consistent candle ranges. It computes backward-looking numeric features from the supplied bars; mixed-symbol datasets are rejected.

## Run
```bash
python -m src.train --csv data/EURUSD_M15.csv --out artifacts
python -m src.evaluate --csv data/EURUSD_M15_LATER_HOLDOUT.csv --model-dir artifacts/candidate
python -m src.weekly_retrain
```

No sample market dataset is bundled. Supply a licensed, broker-quality historical dataset and a separate later holdout file. Include realistic commissions, swaps, spread and slippage in any subsequent strategy validation; the classifier scaffold alone does not model all trading costs.
Labels are generated from a future horizon in `src/data.py`; features must be strictly backward-looking.

## Weekly deployment protocol
1. Freeze a timestamped data snapshot.
2. Run training and walk-forward evaluation.
3. Compare candidate against active model on an untouched, later holdout snapshot; the training split purges the forward-label horizon at train/validation boundaries.
4. Reject if data checks, calibration, drawdown, turnover or performance gates fail. The bundled synthetic sample is never suitable for model promotion.
5. Promote candidate atomically; retain previous version for rollback.
6. Run shadow/paper mode on MT5 demo before considering any execution integration.

## MT5
`src/mt5_readonly.py` only reads terminal/account/market data and requests MT5 bar position 1 onward, excluding the still-forming candle. It never calls `order_send`.
Live execution is out of scope for this scaffold and must be implemented separately with explicit safeguards, broker-specific symbol/volume checks, idempotency, stop-loss validation and demo sign-off.

## Important
ML probabilities are not calibrated guarantees. Avoid leakage, survivorship bias and overfitting.
Backtests should include realistic trading costs and use walk-forward/out-of-sample periods.
