"""Pre-registered M5 scalping signal rules for XAUUSD (shadow-only, no orders).

All times are MT5 server time stored as epoch seconds (as-if-UTC).
A signal is generated at the CLOSE of bar i; the simulated entry is the first
price at or after time[i] + 300 s (the open of bar i+1).
"""
from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

BAR_SECONDS = 300
PREREG_PATH = Path(__file__).with_name("preregistration.json")


def load_prereg(path: Path = PREREG_PATH) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


@dataclass(frozen=True)
class Bars:
    time: np.ndarray
    open: np.ndarray
    high: np.ndarray
    low: np.ndarray
    close: np.ndarray
    tick_volume: np.ndarray
    spread_points: np.ndarray

    def __len__(self) -> int:
        return len(self.time)


def load_bars(path) -> Bars:
    cols = {k: [] for k in ("t", "o", "h", "l", "c", "v", "s")}
    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            cols["t"].append(int(row["time_utc_epoch"]))
            cols["o"].append(float(row["open"]))
            cols["h"].append(float(row["high"]))
            cols["l"].append(float(row["low"]))
            cols["c"].append(float(row["close"]))
            cols["v"].append(float(row["tick_volume"]))
            cols["s"].append(float(row["spread_points"]))
    a = {k: np.asarray(v) for k, v in cols.items()}
    return Bars(a["t"].astype(np.int64), a["o"], a["h"], a["l"], a["c"], a["v"], a["s"])


@dataclass(frozen=True)
class Signal:
    strategy: str
    bar_index: int
    signal_time: int  # close time of the signal bar (= entry reference time)
    side: int  # +1 long, -1 short
    stop_dist: float  # price units
    target_dist: float  # price units
    max_hold_s: int


def atr(b: Bars, n: int) -> np.ndarray:
    prev_c = np.concatenate(([b.close[0]], b.close[:-1]))
    tr = np.maximum(b.high - b.low, np.maximum(abs(b.high - prev_c), abs(b.low - prev_c)))
    out = np.full(len(tr), np.nan)
    if len(tr) >= n:
        cs = np.cumsum(tr)
        out[n - 1:] = (cs[n - 1:] - np.concatenate(([0.0], cs[:-n]))) / n
    return out


def rsi(c: np.ndarray, n: int) -> np.ndarray:
    d = np.diff(c, prepend=c[0])
    up, dn = np.where(d > 0, d, 0.0), np.where(d < 0, -d, 0.0)
    out = np.full(len(c), np.nan)
    if len(c) <= n:
        return out
    au, ad = up[1:n + 1].mean(), dn[1:n + 1].mean()
    for i in range(n, len(c)):
        if i > n:
            au = (au * (n - 1) + up[i]) / n
            ad = (ad * (n - 1) + dn[i]) / n
        out[i] = 100.0 if ad == 0 else 100.0 - 100.0 / (1.0 + au / ad)
    return out


def intraday_vwap(b: Bars) -> np.ndarray:
    day = b.time // 86400
    tp = (b.high + b.low + b.close) / 3.0
    v = np.maximum(b.tick_volume, 1.0)
    out = np.empty(len(b))
    num = den = 0.0
    for i in range(len(b)):
        if i == 0 or day[i] != day[i - 1]:
            num = den = 0.0
        num += tp[i] * v[i]
        den += v[i]
        out[i] = num / den
    return out


def regime_ratio(a: np.ndarray, lookback: int = 1440) -> np.ndarray:
    """ATR / median ATR of the previous lookback bars (no look-ahead)."""
    out = np.full(len(a), np.nan)
    step = 12  # recompute median once per hour of bars for speed; uses only past data
    med = np.nan
    for i in range(lookback, len(a)):
        if (i - lookback) % step == 0:
            w = a[i - lookback:i]
            w = w[~np.isnan(w)]
            med = np.median(w) if len(w) else np.nan
        out[i] = a[i] / med if med and not np.isnan(med) else np.nan
    return out


def _tod_min(t: np.ndarray) -> np.ndarray:
    return (t % 86400) // 60


def _common_ok(i, b, tod, reg, filters) -> bool:
    lo, hi = 0.6, 2.5
    cutoff = 22 * 60
    return (
        b.spread_points[i] <= filters["spread_cap_points"]
        and not np.isnan(reg[i]) and lo <= reg[i] <= hi
        and tod[i] + 5 <= cutoff
    )


def orb_signals(b: Bars, params: dict, filters: dict, a=None, reg=None) -> list[Signal]:
    a = atr(b, params["atr_period"]) if a is None else a
    reg = regime_ratio(a) if reg is None else reg
    tod = _tod_min(b.time)
    opens = [int(h) * 60 + int(m) for h, m in (s.split(":") for s in params["session_opens_server_hhmm"])]
    nr, nw = params["range_bars"], params["breakout_window_bars"]
    out: list[Signal] = []
    idx = np.nonzero(np.isin(tod, opens))[0]
    for j in idx:
        k_end = j + nr + nw
        if k_end > len(b) or b.time[j + nr - 1] - b.time[j] != (nr - 1) * BAR_SECONDS:
            continue
        rh, rl = b.high[j:j + nr].max(), b.low[j:j + nr].min()
        for k in range(j + nr, k_end):
            if b.time[k] // 86400 != b.time[j] // 86400 or np.isnan(a[k]):
                break
            buf = params["breakout_buffer_atr"] * a[k]
            side = 1 if b.close[k] > rh + buf else (-1 if b.close[k] < rl - buf else 0)
            if side == 0:
                continue
            if (rh - rl) <= params["max_range_atr"] * a[k] and _common_ok(k, b, tod, reg, filters):
                sd = params["stop_atr"] * a[k]
                out.append(Signal("orb", int(k), int(b.time[k] + BAR_SECONDS), side, float(sd),
                                  float(sd * params["target_r"]), params["max_hold_minutes"] * 60))
            break  # one breakout decision per session
    return out


def vwap_mr_signals(b: Bars, params: dict, filters: dict, a=None, reg=None) -> list[Signal]:
    a = atr(b, params["atr_period"]) if a is None else a
    reg = regime_ratio(a) if reg is None else reg
    r = rsi(b.close, params["rsi_period"])
    vw = intraday_vwap(b)
    tod = _tod_min(b.time)
    (h0, m0, h1, m1), = params["session_hours_server"]
    s0, s1 = h0 * 60 + m0, h1 * 60 + m1
    out: list[Signal] = []
    last = -10**9
    for i in range(len(b)):
        if not (s0 <= tod[i] < s1) or np.isnan(a[i]) or np.isnan(r[i]) or i - last < params["cooldown_bars"]:
            continue
        dev = b.close[i] - vw[i]
        side = 0
        if dev < -params["deviation_atr"] * a[i] and r[i] < params["rsi_low"]:
            side = 1
        elif dev > params["deviation_atr"] * a[i] and r[i] > params["rsi_high"]:
            side = -1
        if side and _common_ok(i, b, tod, reg, filters):
            out.append(Signal("vwap_mr", i, int(b.time[i] + BAR_SECONDS), side,
                              float(params["stop_atr"] * a[i]), float(abs(dev)), params["max_hold_minutes"] * 60))
            last = i
    return out


def all_signals(b: Bars, prereg: dict) -> dict[str, list[Signal]]:
    f = prereg["filters"]
    p = prereg["strategies"]
    a = atr(b, 14)
    reg = regime_ratio(a)
    return {"orb": orb_signals(b, p["orb"], f, a, reg), "vwap_mr": vwap_mr_signals(b, p["vwap_mr"], f, a, reg)}
