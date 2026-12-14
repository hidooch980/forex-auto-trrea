"""Forward SHADOW runner for the frozen M5 XAUUSD vwap_mr scalper.

Shadow-only: this module reads market data from an already running MT5 terminal
through a fixed allowlist of read-only calls and simulates fills in memory. It has
no order path: it never sends, checks, modifies or closes anything. The signal
rules, filters, costs and risk model are the frozen ones in preregistration.json
(reused from strategy.py / sim.py unchanged).

Event ordering is tick driven so the live result is comparable with the offline
tick simulator: a signal made at the close of bar i is decided on the first tick at
or after bar close, the fill is ask+slippage (long) or bid-slippage (short) on that
tick, and exits are resolved tick by tick (SL / TP / 45 minute time exit).
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time
import datetime as dt
from dataclasses import asdict
from pathlib import Path

import numpy as np

from .sim import CONTRACT, Costs, Risk, Trade, lots_for, metrics
from .strategy import Bars, Signal, load_prereg, vwap_mr_signals

TEHRAN = dt.timezone(dt.timedelta(hours=3, minutes=30))
# The ONLY terminal calls this module may make. test_scalper_m5_shadow_live.py
# parses this file and fails if any other attribute of the terminal module is used.
ALLOWED_MT5_CALLS = frozenset({
    "initialize", "shutdown", "last_error", "version", "terminal_info", "account_info",
    "symbol_info", "symbol_info_tick", "copy_rates_from_pos", "copy_ticks_from",
    "TIMEFRAME_M5", "COPY_TICKS_ALL", "ACCOUNT_TRADE_MODE_DEMO",
})
RUN_DAYS = 14
BAR_S = 300
WINDOW_BARS = 3000
MAX_ENTRY_GAP_MS = 600_000  # same data-gap rule as sim.tick_fill (max_gap_s=600)
FORWARD_RULE = {"trades_min": 30, "profit_factor_min": 1.2, "expectancy_usd_min": 0.0, "max_dd_pct_max": 5.0}


def forward_verdict(m: dict, rule: dict = FORWARD_RULE) -> str:
    """Pre-registered forward rule on the base-cost book (see SCALPER_M5_VWAP_MR_FORWARD_SHADOW.md)."""
    pf = m["profit_factor"]
    if m["trades"] < rule["trades_min"]:
        return "INCONCLUSIVE_TOO_FEW_TRADES (not a PASS)"
    ok = (pf is not None and pf >= rule["profit_factor_min"] and m["expectancy_usd"] >= rule["expectancy_usd_min"]
          and m["max_dd_pct"] <= rule["max_dd_pct_max"])
    return "PASS" if ok else "FAIL"


def iso_server(epoch_s: float) -> str:
    return dt.datetime.fromtimestamp(epoch_s, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + " (server)"


def tehran_now() -> str:
    return dt.datetime.now(TEHRAN).strftime("%Y-%m-%d %H:%M:%S") + " +03:30"


def tehran_from_unix(ts: float) -> str:
    return dt.datetime.fromtimestamp(ts, TEHRAN).strftime("%Y-%m-%d %H:%M:%S") + " +03:30"


class Book:
    """One simulated demo account (one cost scenario). Mirrors sim.run_portfolio."""

    def __init__(self, name: str, slippage_points: float, risk: Risk = Risk(), commission: float = 20.0):
        self.name, self.risk = name, risk
        self.costs = Costs(commission, slippage_points)
        self.eq = self.peak = risk.start_equity
        self.day = None
        self.day_start, self.day_pnl = self.eq, 0.0
        self.halted = False
        self.open: dict | None = None
        self.trades: list[Trade] = []

    def to_dict(self) -> dict:
        return {"name": self.name, "slip": self.costs.slippage_points, "eq": self.eq, "peak": self.peak,
                "day": self.day, "day_start": self.day_start, "day_pnl": self.day_pnl, "halted": self.halted,
                "open": self.open, "trades": [asdict(t) for t in self.trades]}

    @classmethod
    def from_dict(cls, d: dict) -> "Book":
        b = cls(d["name"], d["slip"])
        b.eq, b.peak, b.day, b.day_start, b.day_pnl = d["eq"], d["peak"], d["day"], d["day_start"], d["day_pnl"]
        b.halted, b.open = d["halted"], d["open"]
        b.trades = [Trade(**t) for t in d["trades"]]
        return b

    def step_exit(self, t_ms: int, bid: float, ask: float):
        o = self.open
        if o is None:
            return None
        side, px = o["side"], (bid if o["side"] > 0 else ask)
        slip = self.costs.slippage_points * 0.01
        sl, tp = o["sl"], o["tp"]
        hit_sl = px <= sl if side > 0 else px >= sl
        hit_tp = px >= tp if side > 0 else px <= tp
        if hit_sl or hit_tp:
            reason = "SL" if hit_sl else "TP"
        elif t_ms >= o["deadline_ms"]:
            reason = "TIME"
        else:
            return None
        exit_px = px - side * slip
        lots, entry = o["lots"], o["entry"]
        gross = side * (exit_px - entry) * CONTRACT * lots
        pnl = gross - self.costs.commission(lots, entry) - self.costs.commission(lots, exit_px)
        self.eq += pnl
        self.peak = max(self.peak, self.eq)
        self.day_pnl += pnl
        tr = Trade(o["strategy"], side, o["signal_time"], o["entry_ms"], t_ms, entry, exit_px, lots, pnl, reason)
        self.trades.append(tr)
        self.open = None
        return tr

    def decide(self, sig: Signal, t_ms: int, bid: float, ask: float, allow_entries: bool = True) -> tuple[str, dict | None]:
        d = sig.signal_time // 86400
        if d != self.day:
            self.day, self.day_start, self.day_pnl = d, self.eq, 0.0
        if not allow_entries:
            return "SKIP_AFTER_END", None
        if self.open is not None:
            return "SKIP_BUSY", None
        if self.day_pnl <= -self.risk.daily_loss_lock_pct / 100.0 * self.day_start:
            return "SKIP_DAILY_LOSS_LOCK", None
        if self.halted or self.eq <= self.peak * (1 - self.risk.max_dd_lock_pct / 100.0):
            self.halted = True
            return "SKIP_MAX_DD_LOCK", None
        lots = lots_for(self.eq, sig.stop_dist, self.risk)
        if lots < 0.01:
            return "SKIP_LOTS_TOO_SMALL", None
        if t_ms - sig.signal_time * 1000 > MAX_ENTRY_GAP_MS:
            return "SKIP_NO_TICK_DATA", None
        slip = self.costs.slippage_points * 0.01
        fill = ask + slip if sig.side > 0 else bid - slip
        self.open = {"strategy": sig.strategy, "side": sig.side, "signal_time": sig.signal_time, "entry_ms": t_ms,
                     "entry": fill, "lots": lots, "sl": fill - sig.side * sig.stop_dist,
                     "tp": fill + sig.side * sig.target_dist, "deadline_ms": t_ms + sig.max_hold_s * 1000,
                     "entry_bid": bid, "entry_ask": ask}
        return "TAKEN", self.open


class Engine:
    """Tick-driven shadow engine over one or more books. No I/O, no terminal access."""

    def __init__(self, books: list[Book], pending: list[Signal] | None = None):
        self.books = books
        self.pending: list[Signal] = list(pending or [])
        self.events: list[dict] = []

    def add_signals(self, sigs):
        self.pending.extend(sigs)
        self.pending.sort(key=lambda s: s.signal_time)

    def on_tick(self, t_ms: int, bid: float, ask: float, allow_entries: bool = True):
        for b in self.books:
            tr = b.step_exit(t_ms, bid, ask)
            if tr is not None:
                self.events.append({"type": "trade_close", "book": b.name, "trade": asdict(tr), "hold_s": tr.hold_s,
                                    "equity": round(b.eq, 2)})
        while self.pending and self.pending[0].signal_time * 1000 <= t_ms:
            s = self.pending.pop(0)
            dec = {}
            for b in self.books:
                outcome, o = b.decide(s, t_ms, bid, ask, allow_entries)
                dec[b.name] = outcome
                if o is not None:
                    self.events.append({"type": "trade_open", "book": b.name, "open": dict(o)})
            self.events.append({"type": "signal", "signal": asdict(s), "decision_tick_ms": t_ms, "bid": bid, "ask": ask,
                                "spread_points": round((ask - bid) / 0.01, 1), "decisions": dec})

    def drain(self) -> list[dict]:
        ev, self.events = self.events, []
        return ev


def bars_from_rates(r) -> Bars:
    return Bars(r["time"].astype(np.int64), r["open"].astype(float), r["high"].astype(float), r["low"].astype(float),
                r["close"].astype(float), r["tick_volume"].astype(float), r["spread"].astype(float))


def new_signals(bars: Bars, prereg: dict, after_bar_time: int) -> list[Signal]:
    sigs = vwap_mr_signals(bars, prereg["strategies"]["vwap_mr"], prereg["filters"])
    return [s for s in sigs if int(bars.time[s.bar_index]) > after_bar_time]


def summarize(books: list[Book]) -> dict:
    out = {}
    for b in books:
        m = metrics(b.trades)
        out[b.name] = {"metrics": m, "equity": round(b.eq, 2), "open_trade": b.open is not None, "halted": b.halted}
    out["base"]["forward_verdict"] = forward_verdict(out["base"]["metrics"])
    return out


def daily_rows(trades: list[Trade], start_equity: float = 10000.0) -> list[dict]:
    rows, by_day = [], {}
    for t in trades:
        by_day.setdefault(t.exit_time_ms // 86_400_000, []).append(t)
    cum: list[Trade] = []
    for d in sorted(by_day):
        day = by_day[d]
        cum += day
        m_day, m_cum = metrics(day, start_equity), metrics(cum, start_equity)
        rows.append({"server_date": dt.datetime.fromtimestamp(d * 86400, dt.timezone.utc).strftime("%Y-%m-%d"),
                     "trades": m_day["trades"], "win_pct": m_day["win_rate_pct"], "pf": m_day["profit_factor"],
                     "net_usd": m_day["net_usd"], "cum_trades": m_cum["trades"], "cum_win_pct": m_cum["win_rate_pct"],
                     "cum_pf": m_cum["profit_factor"], "cum_net_usd": m_cum["net_usd"], "cum_max_dd_pct": m_cum["max_dd_pct"]})
    return rows


def _atomic_write(path: Path, text: str):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


class Out:
    def __init__(self, folder: Path):
        self.dir = folder
        folder.mkdir(parents=True, exist_ok=True)

    def jsonl(self, name: str, rec: dict):
        with open(self.dir / name, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, separators=(",", ":")) + "\n")

    def log(self, msg: str):
        line = f"{tehran_now()} | {msg}"
        with open(self.dir / "runner.log", "a", encoding="utf-8") as f:
            f.write(line + "\n")
        print(line, flush=True)

    def trade_csv(self, book: str, rec: dict):
        p = self.dir / ("trades.csv" if book == "base" else f"trades_{book}.csv")
        new = not p.exists()
        with open(p, "a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rec))
            if new:
                w.writeheader()
            w.writerow(rec)

    def write_summaries(self, books: list[Book], state: dict):
        s = summarize(books)
        s["window"] = {k: state[k] for k in ("start_utc", "end_utc", "start_tehran", "end_tehran")}
        s["updated_tehran"] = tehran_now()
        _atomic_write(self.dir / "summary.json", json.dumps(s, indent=2))
        for b in books:
            rows = daily_rows(b.trades)
            fn = "daily_summary.csv" if b.name == "base" else f"daily_summary_{b.name}.csv"
            if rows:
                with open(self.dir / (fn + ".tmp"), "w", newline="", encoding="utf-8") as f:
                    w = csv.DictWriter(f, fieldnames=list(rows[0]))
                    w.writeheader()
                    w.writerows(rows)
                os.replace(self.dir / (fn + ".tmp"), self.dir / fn)
        m = s["base"]["metrics"]
        line = (f"base: trades={m['trades']} win_pct={m['win_rate_pct']} PF={m['profit_factor']} net_usd={m['net_usd']} "
                f"maxDD_pct={m['max_dd_pct']} equity_usd={s['base']['equity']} verdict_if_stopped_now={s['base']['forward_verdict']} "
                f"| updated {s['updated_tehran']}")
        _atomic_write(self.dir / "summary.txt", line + "\n")
        return s


def trade_record(book: str, tr: dict, offset_s: int | None) -> dict:
    def t(ms):
        s = ms / 1000.0
        return iso_server(s), (tehran_from_unix(s - offset_s) if offset_s is not None else "")
    ent, ex = t(tr["entry_time_ms"]), t(tr["exit_time_ms"])
    return {"book": book, "strategy": tr["strategy"], "side": "LONG" if tr["side"] > 0 else "SHORT",
            "entry_server": ent[0], "entry_tehran_est": ent[1], "exit_server": ex[0], "exit_tehran_est": ex[1],
            "entry": round(tr["entry"], 3), "exit": round(tr["exit"], 3), "lots": tr["lots"],
            "pnl_usd": round(tr["pnl"], 2), "reason": tr["reason"], "hold_s": round((tr["exit_time_ms"] - tr["entry_time_ms"]) / 1000, 1)}


def _lock(path: Path):
    f = open(path, "a+")
    try:
        if os.name == "nt":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return None
    return f


def _terminal_running() -> bool:
    if os.name != "nt":
        return True
    import subprocess
    r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq terminal64.exe", "/NH"], capture_output=True, text=True)
    return "terminal64.exe" in r.stdout


def run(args) -> int:
    out = Out(Path(args.out))
    lock = _lock(out.dir / "runner.lock")
    if lock is None:
        print("another instance holds the lock; exiting")
        return 0
    if (out.dir / "DONE").exists():
        out.log("DONE flag present; forward run already finished; exiting")
        return 0
    if not _terminal_running():
        out.log("ABORT: terminal64.exe is not running (this runner never launches MT5)")
        return 3
    import MetaTrader5 as mt5  # imported here so tests and the offline package never need it
    prereg = load_prereg()
    if not mt5.initialize(path=args.terminal):
        out.log(f"ABORT: attach failed {mt5.last_error()}")
        return 3
    try:
        return _run_attached(mt5, args, out, prereg)
    finally:
        mt5.shutdown()  # detaches this Python client only; the terminal keeps running


def _check_account(mt5, args, out: Out) -> bool:
    ai, ti = mt5.account_info(), mt5.terminal_info()
    if ai is None or ti is None:
        out.log("account/terminal info unavailable")
        return False
    if ai.login != args.expect_login or ai.trade_mode != mt5.ACCOUNT_TRADE_MODE_DEMO:
        out.log(f"ABORT: account mismatch login={ai.login} trade_mode={ai.trade_mode} server={ai.server} "
                f"(expected demo login {args.expect_login})")
        return False
    return True


def _run_attached(mt5, args, out: Out, prereg: dict) -> int:
    if not _check_account(mt5, args, out):
        return 4
    ai = mt5.account_info()
    sym = args.symbol
    si = mt5.symbol_info(sym)
    if si is None or not si.visible:
        out.log(f"ABORT: {sym} missing or not in Market Watch (this runner does not change Market Watch)")
        return 5
    state_path = out.dir / "state.json"
    tk = mt5.symbol_info_tick(sym)
    rates = mt5.copy_rates_from_pos(sym, mt5.TIMEFRAME_M5, 0, WINDOW_BARS)
    if tk is None or rates is None or len(rates) < 1600:
        out.log(f"ABORT: not enough data tick={tk is not None} bars={0 if rates is None else len(rates)}")
        return 5
    if state_path.exists():
        st = json.loads(state_path.read_text(encoding="utf-8"))
        books = [Book.from_dict(d) for d in st["books"]]
        eng = Engine(books, [Signal(**s) for s in st["pending"]])
        out.log(f"RESUME start={st['start_tehran']} end={st['end_tehran']} trades={len(books[0].trades)}")
    else:
        now = time.time()
        diff = tk.time - now
        off = int(round(diff / 3600.0)) * 3600 if abs(diff - round(diff / 3600.0) * 3600) < 300 else None
        st = {"start_unix": now, "end_unix": now + RUN_DAYS * 86400,
              "start_utc": dt.datetime.fromtimestamp(now, dt.timezone.utc).isoformat(timespec="seconds"),
              "end_utc": dt.datetime.fromtimestamp(now + RUN_DAYS * 86400, dt.timezone.utc).isoformat(timespec="seconds"),
              "start_tehran": tehran_from_unix(now), "end_tehran": tehran_from_unix(now + RUN_DAYS * 86400),
              "last_msc": int(tk.time_msc), "seen_at_msc": 1, "last_bar_time": int(rates[-2]["time"]),
              "server_offset_s": off, "login": int(ai.login), "server": ai.server, "symbol": sym}
        books = [Book("base", 5.0), Book("stress", 10.0)]
        eng = Engine(books)
        out.log(f"START account={ai.login} server={ai.server} demo=True symbol={sym} start={st['start_tehran']} "
                f"end={st['end_tehran']} server_offset_s={off} first_tick_server={iso_server(tk.time_msc / 1000)} "
                f"bid={tk.bid} ask={tk.ask} last_closed_bar={iso_server(st['last_bar_time'])}")
        out.jsonl("events.jsonl", {"type": "start", "tehran": tehran_now(), **{k: st[k] for k in ("start_utc", "end_utc", "start_tehran", "end_tehran", "login", "server", "symbol")}})
    off_s = st.get("server_offset_s")
    save = lambda: _atomic_write(state_path, json.dumps({**st, "books": [b.to_dict() for b in books],
                                                           "pending": [asdict(s) for s in eng.pending]}))
    save()
    out.write_summaries(books, st)
    last_hb = last_acct = last_sum = 0.0
    n_ticks = 0
    while True:
        now = time.time()
        allow = now < st["end_unix"]
        if not allow and all(b.open is None for b in books):
            s = out.write_summaries(books, st)
            final = {"finished_tehran": tehran_now(), "forward_rule": FORWARD_RULE, "summary": s,
                     "note": "Forward test of FROZEN rules; base costs decide, stress is informational."}
            _atomic_write(out.dir / "final_report.json", json.dumps(final, indent=2))
            (out.dir / "DONE").write_text(tehran_now() + "\n")
            out.log(f"FINISHED verdict={s['base']['forward_verdict']} base={s['base']['metrics']}")
            save()
            return 0
        if now - last_acct > 60:
            last_acct = now
            if not _check_account(mt5, args, out):
                save()
                return 4
        rates = mt5.copy_rates_from_pos(sym, mt5.TIMEFRAME_M5, 0, WINDOW_BARS)
        if rates is None or len(rates) < 1600:
            out.log(f"WARN rates unavailable {mt5.last_error()}")
            time.sleep(5)
            continue
        forming = int(rates[-1]["time"])
        closed_t = int(rates[-2]["time"])
        if closed_t > st["last_bar_time"]:
            sigs = new_signals(bars_from_rates(rates[:-1]), prereg, st["last_bar_time"])
            st["last_bar_time"] = closed_t
            eng.add_signals(sigs)
            out.log(f"BAR closed {iso_server(closed_t)} new_signals={len(sigs)}")
        cutoff_ms = (forming + BAR_S) * 1000  # ticks at/after this wait until that bar is registered
        while True:
            frm = dt.datetime.fromtimestamp(max(st["last_msc"] / 1000.0 - 1.0, 0), dt.timezone.utc)
            ticks = mt5.copy_ticks_from(sym, frm, 100000, mt5.COPY_TICKS_ALL)
            if ticks is None or len(ticks) == 0:
                break
            msc = ticks["time_msc"].astype(np.int64)
            take = np.nonzero((msc >= st["last_msc"]) & (msc < cutoff_ms))[0]
            skip_equal = st["seen_at_msc"]
            progressed = 0
            for i in take:
                t = int(msc[i])
                bid, ask = float(ticks["bid"][i]), float(ticks["ask"][i])
                if bid <= 0 or ask <= 0:
                    continue
                if t == st["last_msc"] and skip_equal > 0:
                    skip_equal -= 1
                    continue
                if t == st["last_msc"]:
                    st["seen_at_msc"] += 1
                else:
                    st["last_msc"], st["seen_at_msc"] = t, 1
                eng.on_tick(t, bid, ask, allow_entries=time.time() < st["end_unix"])
                n_ticks += 1
                progressed += 1
            if len(ticks) < 100000 or progressed == 0:
                break
        for ev in eng.drain():
            ev["tehran_logged"] = tehran_now()
            if ev["type"] == "trade_close":
                ev["record"] = trade_record(ev["book"], ev["trade"], off_s)
                out.trade_csv(ev["book"], ev["record"])
                out.log(f"TRADE_CLOSE book={ev['book']} {ev['record']['side']} lots={ev['record']['lots']} "
                        f"pnl={ev['record']['pnl_usd']} {ev['record']['reason']} exit_server={ev['record']['exit_server']}")
            elif ev["type"] == "trade_open":
                o = ev["open"]
                if ev["book"] == "base":
                    out.log(f"TRADE_OPEN base {'LONG' if o['side'] > 0 else 'SHORT'} lots={o['lots']} entry={o['entry']:.2f} "
                            f"sl={o['sl']:.2f} tp={o['tp']:.2f} server={iso_server(o['entry_ms'] / 1000)}")
            else:
                out.log(f"SIGNAL {'LONG' if ev['signal']['side'] > 0 else 'SHORT'} bar_close={iso_server(ev['signal']['signal_time'])} "
                        f"decisions={ev['decisions']}")
            out.jsonl("events.jsonl", ev)
            if ev["type"] == "signal":
                out.jsonl("signals.jsonl", ev)
            if ev["type"] == "trade_close":
                out.write_summaries(books, st)
        save()
        if now - last_sum > 600:
            last_sum = now
            out.write_summaries(books, st)
        if now - last_hb > 60:
            last_hb = now
            t2 = mt5.symbol_info_tick(sym)
            hb = {"tehran": tehran_now(), "unix": now, "ticks_processed_since_start_of_process": n_ticks,
                  "last_tick_server": iso_server(st["last_msc"] / 1000), "forming_bar_server": iso_server(forming),
                  "bid": getattr(t2, "bid", None), "ask": getattr(t2, "ask", None),
                  "base_trades": len(books[0].trades), "base_equity": round(books[0].eq, 2),
                  "open_trade": books[0].open is not None, "pending_signals": len(eng.pending), "allow_entries": allow}
            _atomic_write(out.dir / "heartbeat.json", json.dumps(hb))
            out.log("HEARTBEAT " + json.dumps(hb))
        time.sleep(1.0)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", required=True)
    ap.add_argument("--symbol", default="XAUUSD")
    ap.add_argument("--terminal", default=r"C:\Program Files\MetaTrader 5\terminal64.exe")
    ap.add_argument("--expect-login", type=int, default=67322490)
    return run(ap.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
