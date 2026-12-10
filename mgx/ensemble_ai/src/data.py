import numpy as np
import pandas as pd

META = {"time", "symbol", "open", "high", "low", "close", "tick_volume", "spread"}

def load_frame(path):
    df = pd.read_csv(path)
    required = {"time", "symbol", "timeframe", "open", "high", "low", "close"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"Missing columns: {sorted(missing)}")
    try:
        parsed_times = pd.to_datetime(df["time"], errors="coerce")
        if parsed_times.isna().any():
            raise ValueError("Invalid timestamps are not allowed")
        if parsed_times.dt.tz is None:
            raise ValueError("Timestamps must include an explicit timezone")
        df["time"] = parsed_times.dt.tz_convert("UTC")
    except (AttributeError, TypeError, ValueError) as exc:
        if isinstance(exc, ValueError) and str(exc) in {
            "Invalid timestamps are not allowed",
            "Timestamps must include an explicit timezone",
        }:
            raise
        raise ValueError("Timestamps must use one consistent explicit timezone") from exc
    symbols = df["symbol"]
    if symbols.isna().any() or (symbols.astype(str).str.strip() == "").any():
        raise ValueError("Null/empty symbol identity is not allowed")
    if symbols.nunique(dropna=False) != 1:
        raise ValueError("Mixed symbols require separate model datasets")
    timeframes = df["timeframe"]
    if timeframes.isna().any() or (timeframes.astype(str).str.strip() == "").any():
        raise ValueError("Null/empty timeframe identity is not allowed")
    if timeframes.nunique(dropna=False) != 1:
        raise ValueError("Mixed timeframes require separate model datasets")
    if df["time"].duplicated().any():
        raise ValueError("Duplicate bar timestamps are not allowed")
    df = df.sort_values("time", kind="stable").reset_index(drop=True)
    for column in ("open", "high", "low", "close"):
        df[column] = pd.to_numeric(df[column], errors="coerce")
        if df[column].isna().any() or not np.isfinite(df[column].to_numpy(dtype=float)).all():
            raise ValueError(f"Invalid numeric OHLC values in {column}")
    if (df[["open", "high", "low", "close"]] <= 0).any().any():
        raise ValueError("OHLC prices must be positive")
    invalid_range = (
        (df["high"] < df[["open", "close", "low"]].max(axis=1))
        | (df["low"] > df[["open", "close", "high"]].min(axis=1))
    )
    if invalid_range.any():
        raise ValueError("Inconsistent OHLC candle range")
    for column in ("tick_volume", "spread"):
        if column in df:
            df[column] = pd.to_numeric(df[column], errors="coerce")
            if (df[column].isna().any()
                    or not np.isfinite(df[column].to_numpy(dtype=float)).all()
                    or (df[column] < 0).any()):
                raise ValueError(f"Invalid non-negative numeric values in {column}")
    return df


def purged_temporal_boundaries(n_rows, horizon=5, train_fraction=0.70, validation_fraction=0.15):
    """Return chronological boundaries with a horizon-sized label-leakage purge."""
    if isinstance(n_rows, bool) or not isinstance(n_rows, int) or n_rows < 1:
        raise ValueError("n_rows must be a positive integer")
    if isinstance(horizon, bool) or not isinstance(horizon, int) or horizon < 1:
        raise ValueError("horizon must be a positive integer")
    fractions = (train_fraction, validation_fraction)
    if (any(isinstance(value, bool) or not isinstance(value, (int, float))
            or not np.isfinite(value) for value in fractions)
            or not 0 < train_fraction < 1
            or not 0 < validation_fraction < 1
            or train_fraction + validation_fraction >= 1):
        raise ValueError("temporal split fractions are invalid")
    train_boundary = int(n_rows * train_fraction)
    validation_boundary = int(n_rows * (train_fraction + validation_fraction))
    train_end = train_boundary - horizon
    validation_end = validation_boundary - horizon
    test_end = n_rows
    if train_end <= 0 or validation_end <= train_boundary or test_end <= validation_boundary:
        raise ValueError("Not enough rows for purged train/validation/test splits")
    return train_end, train_boundary, validation_end, validation_boundary, test_end


def make_features(df):
    """Backward-looking features only. Fit no scaler on future rows."""
    x = pd.DataFrame(index=df.index)
    close = df["close"].astype(float)
    ret = close.pct_change()
    for lag in (1, 2, 3, 5, 8, 13, 21):
        x[f"ret_{lag}"] = close.pct_change(lag)
    for w in (5, 10, 20, 50):
        x[f"vol_{w}"] = ret.rolling(w).std()
        x[f"mom_{w}"] = close / close.shift(w) - 1
        x[f"dist_sma_{w}"] = close / close.rolling(w).mean() - 1
    high_low = (df["high"] - df["low"]).astype(float)
    x["range_pct"] = high_low / close.replace(0, np.nan)
    x["body_pct"] = (df["close"] - df["open"]) / close.replace(0, np.nan)
    if "spread" in df:
        x["spread"] = df["spread"].astype(float)
    if "tick_volume" in df:
        x["log_tick_volume"] = np.log1p(df["tick_volume"].clip(lower=0))
    # cyclical time features, based on bar timestamp
    hour = df["time"].dt.hour
    dow = df["time"].dt.dayofweek
    x["hour_sin"] = np.sin(2*np.pi*hour/24)
    x["hour_cos"] = np.cos(2*np.pi*hour/24)
    x["dow_sin"] = np.sin(2*np.pi*dow/7)
    x["dow_cos"] = np.cos(2*np.pi*dow/7)
    return x.replace([np.inf, -np.inf], np.nan)

def make_labels(df, horizon=5, flat_threshold=0.001):
    if isinstance(horizon, bool) or not isinstance(horizon, int) or horizon < 1:
        raise ValueError("horizon must be a positive integer")
    if (isinstance(flat_threshold, bool) or not isinstance(flat_threshold, (int, float))
            or not np.isfinite(flat_threshold) or flat_threshold < 0):
        raise ValueError("flat_threshold must be a finite non-negative number")
    future_return = df["close"].shift(-horizon) / df["close"] - 1
    # 0=down, 1=flat, 2=up
    y = np.where(future_return < -flat_threshold, 0,
        np.where(future_return > flat_threshold, 2, 1))
    y = pd.Series(y, index=df.index, dtype="int64")
    y.iloc[-horizon:] = np.nan
    return y
