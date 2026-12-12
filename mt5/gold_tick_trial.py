"""Frozen offline XAUUSD quote replay; no order submission or strategy promotion."""
from __future__ import annotations

import argparse
from bisect import bisect_left
from collections import Counter, defaultdict
import csv
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import gzip
import hashlib
import json
import math
from pathlib import Path
import sys

from gold_research import scan

MS_MIN = 60_000
MS_HOUR = 60 * MS_MIN
DAY = 24 * MS_HOUR
WARM_H, START_H, END_H = 10, 12, 16
ENTRY_DELAY_MS, ENTRY_WAIT_MS = 250, 5000
MAX_HOLD_MS, MAX_GAP_MS = 15 * MS_MIN, 30_000
SELECTION = tuple(date(2025,5,n) for n in range(12,17))
EVALUATION = tuple(date(2025,5,n) for n in range(19,24))
CANDIDATES = ("RANGE_BREAKOUT", "TREND_PULLBACK", "RANGE_REENTRY")
COSTS = {"baseline": (0.03,0.04), "stress": (0.15,0.08)}
MIN_TRADES, MIN_ACTIVE_DAYS = 10, 3
ARCHIVE_COMMIT = "6d70a6ebb132080b6adaedbc2a1d6f5d2f9771d1"
ARCHIVES = {
    "XAUUSD_2025_w19.csv.gz": "1998d546c81a2a4143fd83abf880e1c8c3fb0901e070e8341d380a1df07f37b8",
    "XAUUSD_2025_w20.csv.gz": "21887ae25c23dc66749dfc2259f2f7e3aed4469fbb37efeb5e01cd567ac92b18",
    "XAUUSD_2025_w21.csv.gz": "0cbeecb3e4c8ee1ca080c946e44aecc554ff47db2dafb9263eb33970ff59514e",
}


@dataclass(frozen=True)
class Quote:
    ms: int
    bid: float
    ask: float


def digest(path):
    if path.stat().st_size > 64*1024*1024:
        raise ValueError("quote archive over size cap")
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read_quotes(path, *, dates=None):
    out = defaultdict(list)
    wanted = {d.isoformat():d for d in ((*SELECTION,*EVALUATION) if dates is None else dates)}
    n = 0
    with gzip.open(path,"rt",encoding="utf-8-sig",newline="") as stream:
        reader = csv.DictReader(stream)
        headers = reader.fieldnames or []
        keys = [k for k in ("timestamp_utc","timestamp","time") if k in headers]
        if len(set(headers)) != len(headers) or len(keys)!=1 or not {"ask","bid"}.issubset(headers):
            raise ValueError("expected timestamp, bid and ask columns")
        key = keys[0]
        for n,row in enumerate(reader,1):
            if n>5_000_000:
                raise ValueError("archive has too many rows")
            stamp = row[key]
            if stamp is None:
                raise ValueError("missing timestamp")
            d = wanted.get(stamp[:10])
            if d is None:
                continue
            t = datetime.fromisoformat(stamp)
            # Archive contract: naive timestamp fields are explicitly documented as UTC.
            if t.utcoffset() not in (None,timedelta(0)):
                raise ValueError("archive timestamps must be UTC")
            ms = (t.hour*3600+t.minute*60+t.second)*1000+t.microsecond//1000
            if not (WARM_H*MS_HOUR-60_000 <= ms < END_H*MS_HOUR+60_000):
                continue
            bid,ask=float(row["bid"]),float(row["ask"])
            if not 1000 <= bid <= ask <= 6000 or not math.isfinite(ask):
                raise ValueError("invalid or crossed XAUUSD quote")
            if out[d] and ms < out[d][-1].ms:
                raise ValueError("quote clock is not monotonic")
            out[d].append(Quote(ms,bid,ask))
    return dict(out),n


def closed_bars(quotes, day):
    base=datetime.combine(day,datetime.min.time(),tzinfo=timezone.utc)
    series={}
    for q in quotes:
        slot=(q.ms//(5*MS_MIN)+1)*5*MS_MIN
        mid=(q.bid+q.ask)/2
        if slot not in series:
            series[slot]=dict(close_utc=(base+timedelta(milliseconds=slot)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                              open=mid,high=mid,low=mid,close=mid)
        else:
            row=series[slot]
            row.update(high=max(row["high"],mid),low=min(row["low"],mid),close=mid)
    return series


def quote_trade(quotes,times,signal,direction,atr,slip,fee):
    i=bisect_left(times,signal+ENTRY_DELAY_MS)
    if i>=len(times) or times[i]>signal+ENTRY_WAIT_MS:
        return None
    opened=quotes[i]
    if opened.ask-opened.bid+2*slip+fee > 0.20*atr:
        return None
    entry=opened.ask+slip if direction=="UP" else opened.bid-slip
    deadline=min(opened.ms+MAX_HOLD_MS,END_H*MS_HOUR)
    for j in range(i+1,len(quotes)):
        q=quotes[j]
        if q.ms-times[j-1]>MAX_GAP_MS:
            raise ValueError("unsupported intratrade quote gap")
        exit_price=q.bid-slip if direction=="UP" else q.ask+slip
        move=(exit_price-entry)*(1 if direction=="UP" else -1)
        if q.ms>=deadline or move<=-atr or move>=1.5*atr:
            reason="TIME" if q.ms>=deadline else "STOP" if move<=-atr else "TARGET"
            return q.ms,move-fee,reason
    raise ValueError("no quote before exit evidence ends")


def evaluate_session(quotes,day,slip,fee,selected=None):
    if not quotes or quotes[0].ms>WARM_H*MS_HOUR or quotes[-1].ms<END_H*MS_HOUR:
        raise ValueError(f"{day}: incomplete quote session")
    times=[q.ms for q in quotes]
    if any(b-a>MAX_GAP_MS for a,b in zip(times,times[1:])):
        raise ValueError(f"{day}: quote session exceeds allowed gap")
    bars=closed_bars(quotes,day)
    deals=defaultdict(list)
    locked_until=defaultdict(int)
    detected=Counter()
    for cut in range(START_H*MS_HOUR,END_H*MS_HOUR-MAX_HOLD_MS-ENTRY_WAIT_MS+1,5*MS_MIN):
        slots=range(cut-20*5*MS_MIN,cut+1,5*MS_MIN)
        if not all(s in bars for s in slots):
            raise ValueError(f"{day}: missing closed M5 bar in the evaluation window")
        k=bisect_left(times,cut)-1
        if k<0 or cut-times[k]>10_000:
            continue
        pre=quotes[k]
        data=[bars[s] for s in slots]
        case=dict(symbol="XAUUSD",timeframe="M5",as_of_utc=data[-1]["close_utc"],window_status="OPEN",
                  news_status="UNKNOWN",cost_usd_per_oz=pre.ask-pre.bid+2*slip+fee,bars=data)
        _,result=scan(case,historical_news_unverified=True)
        for choice in result["candidate_patterns"]:
            sid=choice["id"]
            if selected is not None and sid!=selected:
                continue
            detected[sid]+=1
            if cut<=locked_until[sid]:
                continue
            simulated=quote_trade(quotes,times,cut,choice["direction"],result["previous_atr"],slip,fee)
            if simulated:
                close,pnl,reason=simulated
                locked_until[sid]=close
                deals[sid].append((day.isoformat(),close,pnl,reason))
    return deals,detected


def summarize(rows, detections):
    rows.sort()
    running=peak=drawdown=0.0
    for _,_,pnl,_ in rows:
        running+=pnl
        peak=max(peak,running)
        drawdown=max(drawdown,peak-running)
    return {"pattern_detections":detections,"simulated_trades":len(rows),
            "active_days":len({r[0] for r in rows}),
            "net_usd_per_one_oz": round(math.fsum(r[2] for r in rows),6),
            "max_realized_drawdown_usd_per_one_oz": round(drawdown,6),
            "exit_reasons":dict(Counter(r[3] for r in rows))}


def phase(all_quotes,dates,selected=None):
    result={}
    for scenario,(slip,fee) in COSTS.items():
        stats=defaultdict(list)
        count=Counter()
        for d in dates:
            rows,detected=evaluate_session(all_quotes[d],d,slip,fee,selected)
            count.update(detected)
            for sid,part in rows.items():
                stats[sid].extend(part)
        result[scenario]={sid:summarize(stats[sid],count[sid]) for sid in (
            (selected,) if selected is not None else CANDIDATES)}
    return result


def eligible(out,sid):
    return all(r["simulated_trades"]>=MIN_TRADES and r["active_days"]>=MIN_ACTIVE_DAYS
               and r["net_usd_per_one_oz"]>0 for r in (out["baseline"][sid],out["stress"][sid]))


def historical_trial(paths,source_commit,*,expected_hashes=None):
    if len(paths)!=3 or len(set(paths))!=3:
        raise ValueError("provide three distinct frozen weekly archives")
    if expected_hashes is not None and set(expected_hashes)!={p.name for p in paths}:
        raise ValueError("archive names do not match frozen source")
    quotes={}
    files=[]
    for path in sorted(paths,key=lambda p:p.name):
        hash1=digest(path)
        if expected_hashes is not None and expected_hashes[path.name]!=hash1:
            raise ValueError("archive digest does not match frozen source")
        captured,n=read_quotes(path)
        if hash1!=digest(path) or set(quotes).intersection(captured) or not captured:
            raise ValueError("input changed, overlaps another archive or has no required session")
        files.append({"file":path.name,"sha256":hash1,"archive_rows":n})
        quotes.update(captured)
    if set(quotes)!=set((*SELECTION,*EVALUATION)):
        raise ValueError("required session archives are incomplete")
    observed=phase(quotes,SELECTION)
    viable=[sid for sid in CANDIDATES if eligible(observed,sid)]
    report={"schema":"mgx-xauusd-frozen-quote-trial-v1","source_kind":"THIRD_PARTY_DUKASCOPY_ARCHIVE_MIRROR",
            "source_commit":source_commit,"direct_origin_verified":False,
            "news_filter_verified":False,"archives":files,
            "selection_dates":[d.isoformat() for d in SELECTION],
            "evaluation_dates":[d.isoformat() for d in EVALUATION],
            "quotes_in_warmup_and_test_sessions":{d.isoformat():len(qs) for d,qs in sorted(quotes.items())},
            "selection":observed,"holdout":None,"selected_for_holdout":None,
            "status":"NO_TRADE","reason":"NO_CANDIDATE_MEETS_PROFIT_AND_SAMPLE_FLOORS",
            "no_trade_baseline":{"simulated_trades":0,"net_usd_per_one_oz":0},
            "cost_assumptions_usd_per_oz":{k:{"slippage_each_side":v[0],"roundtrip_fee":v[1]}
                                              for k,v in COSTS.items()},
            "min_trades_per_candidate":MIN_TRADES,"min_active_days":MIN_ACTIVE_DAYS,
            "execution_allowed":False,"promotion_allowed":False}
    if not viable:
        return report
    best=max(observed["stress"][s]["net_usd_per_one_oz"] for s in viable)
    lead=[s for s in viable if observed["stress"][s]["net_usd_per_one_oz"]==best]
    if len(lead)!=1:
        report["reason"]="AMBIGUOUS_TIE"
        return report
    chosen=lead[0]
    measured=phase(quotes,EVALUATION,chosen)
    report.update(selected_for_holdout=chosen,holdout=measured,reason="HOLDOUT_VETO_NO_FALLBACK")
    if eligible(measured,chosen):
        report.update(status="RESEARCH_REVIEW_REQUIRED",reason="HOLDOUT_MET_FLOORS_NOT_AUTHORIZED")
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archives",nargs=3,type=Path,required=True)
    parser.add_argument("--source-commit",required=True)
    args=parser.parse_args()
    if args.source_commit != ARCHIVE_COMMIT:
        parser.error("this frozen trial requires the documented archive revision")
    try:
        report=historical_trial(args.archives,args.source_commit,expected_hashes=ARCHIVES)
        print(json.dumps(report,indent=2,sort_keys=True,allow_nan=False))
        return 0
    except (ValueError,TypeError,OSError,csv.Error) as exc:
        print(f"Trial rejected: {exc}",file=sys.stderr)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
