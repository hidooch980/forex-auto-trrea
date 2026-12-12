import pandas as pd
import pytest

from src.data import load_frame, make_labels, purged_temporal_boundaries


def _write_csv(tmp_path, rows):
    path = tmp_path / "bars.csv"
    pd.DataFrame(rows).to_csv(path, index=False)
    return path


def _row(time="2026-12-01T10:00:00Z", symbol="EURUSD", **overrides):
    row = {
        "time": time, "symbol": symbol, "timeframe": "M15",
        "open": 1.1000, "high": 1.1020, "low": 1.0990, "close": 1.1010,
        "tick_volume": 100, "spread": 12,
    }
    row.update(overrides)
    return row


def test_load_frame_accepts_single_symbol_utc_bars(tmp_path):
    path = _write_csv(tmp_path, [
        _row(time="2026-12-01T10:01:00Z"),
        _row(time="2026-12-01T10:00:00Z"),
    ])
    frame = load_frame(path)
    assert frame["symbol"].nunique() == 1
    assert str(frame["time"].dt.tz) == "UTC"
    assert frame["time"].is_monotonic_increasing


def test_load_frame_rejects_mixed_symbols(tmp_path):
    path = _write_csv(tmp_path, [_row(), _row(time="2026-12-01T10:01:00Z", symbol="GBPUSD")])
    with pytest.raises(ValueError, match="Mixed symbols"):
        load_frame(path)


def test_load_frame_rejects_duplicate_bar_timestamps(tmp_path):
    path = _write_csv(tmp_path, [_row(), _row()])
    with pytest.raises(ValueError, match="Duplicate bar timestamps"):
        load_frame(path)


def test_load_frame_rejects_timezone_naive_timestamps(tmp_path):
    path = _write_csv(tmp_path, [_row(time="2026-12-01T10:00:00")])
    with pytest.raises(ValueError, match="explicit timezone"):
        load_frame(path)


def test_load_frame_rejects_invalid_candle_range(tmp_path):
    path = _write_csv(tmp_path, [_row(high=1.1005)])
    with pytest.raises(ValueError, match="Inconsistent OHLC"):
        load_frame(path)


def test_load_frame_rejects_non_finite_prices(tmp_path):
    path = _write_csv(tmp_path, [_row(close=float("inf"))])
    with pytest.raises(ValueError, match="Invalid numeric OHLC"):
        load_frame(path)


@pytest.mark.parametrize("horizon", [0, -1, True, 1.5])
def test_make_labels_rejects_invalid_horizon(horizon):
    with pytest.raises(ValueError, match="horizon"):
        make_labels(pd.DataFrame({"close": [1.0, 1.1, 1.2]}), horizon=horizon)


@pytest.mark.parametrize("threshold", [-0.1, float("nan"), float("inf"), True])
def test_make_labels_rejects_invalid_flat_threshold(threshold):
    with pytest.raises(ValueError, match="flat_threshold"):
        make_labels(pd.DataFrame({"close": [1.0, 1.1, 1.2]}), flat_threshold=threshold)


def test_purged_temporal_boundaries_leave_no_label_horizon_crossing():
    train_end, validation_start, validation_end, test_start, test_end = (
        purged_temporal_boundaries(2000, horizon=5)
    )
    assert train_end + 5 == validation_start
    assert validation_end + 5 == test_start
    assert test_end == 2000


@pytest.mark.parametrize("n_rows,horizon", [(10, 5), (0, 5), (100, 0), (True, 5)])
def test_purged_temporal_boundaries_reject_invalid_or_too_small_data(n_rows, horizon):
    with pytest.raises(ValueError):
        purged_temporal_boundaries(n_rows, horizon=horizon)


def test_load_frame_normalizes_valid_mixed_timezone_offsets(tmp_path):
    path = _write_csv(tmp_path, [
        _row(time="2026-12-01T10:00:00Z"),
        _row(time="2026-12-01T12:00:00+01:00"),
    ])
    frame = load_frame(path)
    assert str(frame["time"].dt.tz) == "UTC"
    assert frame["time"].iloc[1] - frame["time"].iloc[0] == pd.Timedelta(hours=1)


def test_load_frame_rejects_duplicate_instants_with_different_offsets(tmp_path):
    path = _write_csv(tmp_path, [
        _row(time="2026-12-01T10:00:00Z"),
        _row(time="2026-12-01T11:00:00+01:00"),
    ])
    with pytest.raises(ValueError, match="Duplicate bar timestamps"):
        load_frame(path)


@pytest.mark.parametrize("fraction", [True, float("nan"), 1.0, "0.7"])
def test_purged_temporal_boundaries_reject_invalid_fractions(fraction):
    with pytest.raises(ValueError, match="fractions"):
        purged_temporal_boundaries(2000, train_fraction=fraction)


def test_load_frame_rejects_mixed_timeframes(tmp_path):
    second = _row(time="2026-12-01T10:01:00Z")
    second["timeframe"] = "H1"
    path = _write_csv(tmp_path, [_row(), second])
    with pytest.raises(ValueError, match="Mixed timeframes"):
        load_frame(path)


def test_make_labels_marks_forward_horizon_as_unlabeled():
    frame = pd.DataFrame({"close": [100.0, 100.2, 100.4, 99.0, 98.0, 97.0]})
    labels = make_labels(frame, horizon=2, flat_threshold=0.001)
    assert labels.iloc[:4].notna().all()
    assert labels.iloc[-2:].isna().all()
    assert set(labels.iloc[:4].astype(int).tolist()).issubset({0, 1, 2})
