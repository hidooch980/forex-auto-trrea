"""XAUUSD M5 research-only pattern recognition and a local candlestick report."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from html import escape
import json
import math
from pathlib import Path
import statistics
import sys

from crisis_replay import _bytes, _number, _unique, _utc


@dataclass(frozen=True)
class Bar:
    close_utc: datetime
    open: float
    high: float
    low: float
    close: float


_MODEL_NAMES = {
    "RANGE_BREAKOUT": "شکست محدوده",
    "TREND_PULLBACK": "پول‌بک در روند",
    "RANGE_REENTRY": "بازگشت به محدوده",
}
_FRAME = timedelta(minutes=5)
_FIELDS = {"symbol", "timeframe", "as_of_utc", "window_status", "news_status", "cost_usd_per_oz", "bars"}


def scan(case, *, historical_news_unverified=False):
    """Research scanning. The explicit historical bypass never authorizes execution."""
    if not isinstance(case, dict) or set(case) != _FIELDS:
        raise ValueError("invalid XAUUSD snapshot schema")
    if case["symbol"] != "XAUUSD" or case["timeframe"] != "M5":
        raise ValueError("research is limited to the exact XAUUSD symbol and M5")
    now = _utc(case["as_of_utc"])
    if case["window_status"] not in ("OPEN", "CLOSED", "UNKNOWN") or case["news_status"] not in (
            "CLEAR", "BLOCKED", "UNKNOWN"):
        raise ValueError("explicit window and news status required")
    raw = case["bars"]
    if not isinstance(raw, list) or not 21 <= len(raw) <= 1000:
        raise ValueError("21–1000 completed M5 bars are required")
    bars = []
    for row in raw:
        if not isinstance(row, dict) or set(row) != {"close_utc", "open", "high", "low", "close"}:
            raise ValueError("invalid bar schema")
        stamp = _utc(row["close_utc"])
        if stamp > now or stamp.second or stamp.minute % 5 or (
                bars and stamp - bars[-1].close_utc != _FRAME):
            raise ValueError("bars must be closed, UTC-aligned and consecutive")
        prices = [row[k] for k in ("open", "high", "low", "close")]
        if not all(type(v) in (float, int) for v in prices):
            raise ValueError("OHLC must be numeric")
        o, h, l, c = (_number(v, "gold price", 0.01, 1_000_000) for v in prices)
        if l > min(o,c) or h < max(o,c):
            raise ValueError("inconsistent OHLC")
        bars.append(Bar(stamp, o, h, l, c))
    bars = bars[-21:]
    history, current = bars[:-1], bars[-1]
    atr = statistics.mean(max(b.high-b.low, abs(b.high-prev.close), abs(b.low-prev.close))
                          for prev, b in zip(history[-15:-1], history[-14:], strict=True))
    lower = min(b.low for b in history[-12:])
    upper = max(b.high for b in history[-12:])
    recent_mean = statistics.mean(b.close for b in history[-5:])
    prior_mean = statistics.mean(b.close for b in history[:5])
    trend = recent_mean-prior_mean
    compression = max(b.high for b in history[-6:])-min(b.low for b in history[-6:])
    costs = case["cost_usd_per_oz"]
    if costs is not None and type(costs) not in (int,float):
        raise ValueError("cost must be numeric or unknown")
    cost = None if costs is None else _number(costs,"roundtrip cost (USD per oz)",0,1e6)
    reasons = []
    if now-current.close_utc >= _FRAME:
        reasons.append("STALE_BARS")
    if case["window_status"] != "OPEN":
        reasons.append("SESSION_CLOSED_OR_UNKNOWN")
    if case["news_status"] == "BLOCKED" or (case["news_status"] == "UNKNOWN"
                                            and historical_news_unverified is not True):
        reasons.append("NEWS_BLOCKED_OR_UNKNOWN")
    if atr <= 0 or cost is None or cost > 0.20*atr:
        reasons.append("EXCESSIVE_OR_UNKNOWN_COST_OR_FLAT_VOLATILITY")
    candidates = []
    def mark(name, direction, level):
        candidates.append({"id": name, "direction": direction, "reference_level": round(level,5),
                           "detected_on_closed_bar_utc": current.close_utc.strftime("%Y-%m-%dT%H:%M:%SZ")})
    if not reasons:
        if compression <= 3.0*atr:
            if current.close > upper+0.1*atr:
                mark("RANGE_BREAKOUT","UP",upper)
            elif current.close < lower-0.1*atr:
                mark("RANGE_BREAKOUT","DOWN",lower)
        if trend >= 1.4*atr and current.low <= recent_mean < current.close and (
                current.close > current.open and current.close <= upper):
            mark("TREND_PULLBACK","UP",recent_mean)
        elif trend <= -1.4*atr and current.high >= recent_mean > current.close and (
                current.close < current.open and current.close >= lower):
            mark("TREND_PULLBACK","DOWN",recent_mean)
        if abs(trend) <= 0.6*atr and upper-lower >= 3*atr:
            if current.low < lower < current.close <= lower+0.4*(upper-lower) and current.close > current.open:
                mark("RANGE_REENTRY","UP",lower)
            elif current.high > upper > current.close >= upper-0.4*(upper-lower) and current.close < current.open:
                mark("RANGE_REENTRY","DOWN",upper)
    if not candidates and not reasons:
        reasons.append("NO_PATTERN_CONFIRMED")
    return bars, {"schema":"mgx-xauusd-chart-research-v1","symbol":"XAUUSD","timeframe":"M5",
                  "price_unit":"USD_PER_TROY_OZ","latest_closed_bar_utc":current.close_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
                  "range_support":lower,"range_resistance":upper,"pullback_reference":recent_mean,
                  "previous_atr":atr,"assumed_roundtrip_cost":cost,
                  "candidate_patterns":candidates,"no_trade_baseline":{"candidate_count":0},
                  "status":"RESEARCH_CANDIDATES_ONLY" if candidates else "NO_TRADE",
                  "reasons":reasons,"execution_allowed":False,"promotion_allowed":False}


def _chart(bars, result):
    width, height, bottom = 700, 340, 292
    lower, upper = min(b.low for b in bars), max(b.high for b in bars)
    span = max(upper-lower,0.01)
    def x(i): return 29 + i*(width-115)/20
    def y(price): return 21 + (upper-price)*247/span
    out = [f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="نمودار کندلی XAUUSD مصنوعی">']
    for i in range(5):
        level = lower+(upper-lower)*i/4
        yy = y(level)
        out.append(f'<path d="M22 {yy:.2f}H624" stroke="#293d58"/><text x="635" y="{yy+4:.2f}" fill="#b9c9de">{level:.2f}</text>')
    for tag, key, color in (("R","range_resistance","#ffc470"),("S","range_support","#64b9ff"),
                            ("P","pullback_reference","#b396f6")):
        yy = y(result[key])
        out.append(f'<path d="M22 {yy:.2f}H624" stroke="{color}" stroke-width="1.5" stroke-dasharray="6 4"/>'
                   f'<text x="6" y="{yy+4:.2f}" fill="{color}">{tag}</text>')
    for i,b in enumerate(bars):
        color = "#47ddbf" if b.close >= b.open else "#fa8292"
        xp, top = x(i), min(y(b.open),y(b.close))
        out.append(f'<path d="M{xp:.2f} {y(b.high):.2f}V{y(b.low):.2f}" stroke="{color}" stroke-width="1.7"/>'
                   f'<rect x="{xp-6:.2f}" y="{top:.2f}" width="12" height="{max(2,abs(y(b.open)-y(b.close))):.2f}" fill="{color}" rx="2"/>')
        if i%5==0:
            out.append(f'<text x="{xp:.2f}" y="{bottom}" text-anchor="middle" fill="#b9c9de">{b.close_utc:%H:%M}</text>')
    xp = x(20)
    mark = "#47ddbf" if result["candidate_patterns"] else "#ffc470"
    out.append(f'<circle cx="{xp:.2f}" cy="{y(bars[-1].close):.2f}" r="9" fill="none" stroke="{mark}" stroke-width="2.5"/>')
    out.append('<text x="22" y="321" fill="#b9c9de">UTC  •  XAUUSD  •  M5</text></svg>')
    return "".join(out)


def synthetic_report(raw):
    fixture = json.loads(raw, object_pairs_hook=_unique)
    if not isinstance(fixture, dict) or set(fixture) != {"provenance","cases"} or (
            fixture["provenance"] != "SYNTHETIC_FIXTURE" or not isinstance(fixture["cases"], list)
            or not 1 <= len(fixture["cases"]) <= 12):
        raise ValueError("the illustrated report requires explicitly synthetic fixtures")
    regions = []
    results = []
    for n, case in enumerate(fixture["cases"], 1):
        bars, result = scan(case)
        results.append(result)
        title = "، ".join(_MODEL_NAMES[c["id"]] for c in result["candidate_patterns"]) or "عدم معامله"
        annotation = "، ".join(
            f"{_MODEL_NAMES[c['id']]}: جهت {'صعودی' if c['direction']=='UP' else 'نزولی'}، سطح {c['reference_level']:.2f}"
            for c in result["candidate_patterns"]) or "در این نمونه الگویی برای بررسی تأیید نشد."
        if result["reasons"]:
            messages = {"STALE_BARS":"کندل‌ها قدیمی‌اند.","SESSION_CLOSED_OR_UNKNOWN":"پنجرهٔ زمانی مجاز نیست یا نامشخص است.",
                        "NEWS_BLOCKED_OR_UNKNOWN":"وضعیت خبر نامشخص یا مسدود است.",
                        "EXCESSIVE_OR_UNKNOWN_COST_OR_FLAT_VOLATILITY":"هزینه نامشخص یا زیاد است، یا نوسان کافی نیست.",
                        "NO_PATTERN_CONFIRMED":"شرط‌های هیچ الگو کامل نشد."}
            annotation = " ".join(messages[r] for r in result["reasons"])
        regions.append(f'<article><p class="meta">سناریوی ساختگی {n}</p><h2>{escape(title)}</h2>'
                       + _chart(bars,result) + f'<p>{escape(annotation)}</p></article>')
    html = '''<!doctype html><html lang="fa" dir="rtl"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>دیدبان طلا | ASI</title><style>
*{box-sizing:border-box}body{margin:0 auto;padding:24px;max-width:1260px;background:#0b1525;color:#eff6ff;font:16px/1.7 Tahoma,Arial,sans-serif}
h1,h2,p{margin:0 0 7px}h1{font-size:clamp(24px,5vw,39px)}h2{font-size:21px}
header{margin-bottom:20px}.meta{color:#55dfc8;font-size:13px;font-weight:bold}
main{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,410px),1fr));gap:15px}
article{background:#15243a;border:1px solid #293d59;border-radius:20px;padding:15px}
svg{display:block;width:100%;height:auto;background:#0c182b;border-radius:12px;direction:ltr}
svg text{font:13px Arial,sans-serif}.legend{margin-top:12px;color:#c5d3e5}
</style><header><p class="meta">MGX ASI • آزمایشگاه آفلاین</p><h1>شناسایی الگوهای طلا در برابر دلار</h1>
<p>همهٔ کندل‌ها ساختگی‌اند. این صفحه دادهٔ بازار، سیگنال قابل معامله یا رتبه‌بندی نمی‌دهد.</p>
<p class="legend">R: مقاومت؛ S: حمایت؛ P: مرجع پول‌بک. دایره روی آخرین کندل بسته‌شده است.</p></header><main>'''
    return html + "".join(regions) + '</main></html>\n', results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", type=Path, required=True)
    parser.add_argument("--html", type=Path, required=True)
    args = parser.parse_args()
    try:
        page, results = synthetic_report(_bytes(args.fixture))
        # Never overwrite an existing report or the input fixture.
        with args.html.open("x", encoding="utf-8") as stream:
            stream.write(page)
        print(json.dumps(results, ensure_ascii=False, indent=2, allow_nan=False))
        return 0
    except (ValueError,TypeError,OSError) as exc:
        print(f"Gold report rejected: {exc}",file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
