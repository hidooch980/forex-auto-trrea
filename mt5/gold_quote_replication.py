"""Replicate frozen XAUUSD quote replay on twenty new weekdays; no live hooks."""
from __future__ import annotations

import argparse
import csv
from datetime import date,timedelta
from pathlib import Path
import json
import sys

from gold_tick_trial import (ARCHIVE_COMMIT,CANDIDATES,COSTS,MIN_ACTIVE_DAYS,
                             MIN_TRADES,digest,eligible,phase,read_quotes)

ARCHIVES = {
    "XAUUSD_2025_w27.csv.gz": "5de9c9ee3d121ba41802e8017f36c641991ca8102b67a452f5d60479046536ba",
    "XAUUSD_2025_w28.csv.gz": "34bbae8bd81327f2d82af9e1679b86e15c80bac6139430b246f074d5661a1cd0",
    "XAUUSD_2025_w29.csv.gz": "f54f8eff3c590b28b07e315e640644ab57fef9a5de7a60ae9596d96546cb6026",
    "XAUUSD_2025_w30.csv.gz": "2aefc7097e1cec1810c2a0484cd3596abebc89369d9dd3c107a0df0b8d0fa86e",
    "XAUUSD_2025_w31.csv.gz": "0e8bb9de64d00397bd717c2ba2f28bcd1c208f3f71ad013d1253916d0408fbe1",
}
LOCAL_PLAN_DIGEST = "4a99b9f19cd97e8e7f62fe974e977f881c58ca53366e772c815ffd637ba85938"
BASE_REPLAY_COMMIT = "e6d217c7e6d47b371131f5d1662b8c434962d915"


def _weekday_span(start,end):
    return tuple(d for i in range((end-start).days+1)
                 if (d:=start+timedelta(days=i)).weekday()<5)


SELECTION = _weekday_span(date(2025,7,7),date(2025,7,18))
HOLDOUT = _weekday_span(date(2025,7,21),date(2025,8,1))
DATES = (*SELECTION,*HOLDOUT)


def _load_archives(paths):
    if len(paths)!=len(ARCHIVES) or {p.name for p in paths}!=set(ARCHIVES):
        raise ValueError("supply exactly the five pinned weekly archives")
    quotes,details={},[]
    for path in sorted(paths,key=lambda p:p.name):
        pinned=ARCHIVES[path.name]
        if digest(path)!=pinned:
            raise ValueError("archive digest mismatch")
        found,total_rows=read_quotes(path,dates=DATES)
        if digest(path)!=pinned or set(quotes).intersection(found) or not found:
            raise ValueError("archive changed, overlaps another file, or is empty for the selected dates")
        quotes.update(found)
        details.append({"file":path.name,"sha256":pinned,"archive_rows":total_rows})
    if set(quotes)!=set(DATES):
        raise ValueError("selected dates are missing from the archives")
    return quotes,details


def replicate(paths):
    quotes,details=_load_archives(paths)
    counts=lambda dates: {day.isoformat():len(quotes[day]) for day in dates}
    report={"schema":"mgx-xauusd-frozen-quote-replication-v1","market":"XAUUSD",
            "source_kind":"THIRD_PARTY_DUKASCOPY_ARCHIVE_MIRROR","source_commit":ARCHIVE_COMMIT,
            "original_replay_commit":BASE_REPLAY_COMMIT,"locally_frozen_plan_sha256":LOCAL_PLAN_DIGEST,
            "independent_preregistration_verified":False,"direct_origin_verified":False,
            "news_filter_verified":False,"archives":details,
            "selection_dates":[d.isoformat() for d in SELECTION],"holdout_dates":[d.isoformat() for d in HOLDOUT],
            "selection_quote_rows_read":counts(SELECTION),"holdout_quote_rows_read_not_a_score":counts(HOLDOUT),
            "cost_assumptions_usd_per_oz":{k:{"slippage_each_side":v[0],"roundtrip_fee":v[1]}
                                              for k,v in COSTS.items()},
            "min_trades_per_candidate_and_cost_regime":MIN_TRADES,"min_active_days":MIN_ACTIVE_DAYS,
            "selection":None,"holdout":None,"selected_for_holdout":None,
            "no_trade_baseline":{"simulated_trades":0,"net_usd_per_one_oz":0},
            "status":"NO_TRADE","reason":None,"data_quality_issue":None,
            "execution_allowed":False,"promotion_allowed":False}
    try:
        report["selection"]=observed=phase(quotes,SELECTION)
    except ValueError as exc:
        report.update(reason="SELECTION_DATA_QUALITY_GATE",data_quality_issue=str(exc))
        return report
    viable=[sid for sid in CANDIDATES if eligible(observed,sid)]
    if not viable:
        report["reason"]="NO_CANDIDATE_MEETS_PROFIT_AND_SAMPLE_FLOORS"
        return report
    top=max(observed["stress"][sid]["net_usd_per_one_oz"] for sid in viable)
    lead=[sid for sid in viable if observed["stress"][sid]["net_usd_per_one_oz"]==top]
    if len(lead)!=1:
        report["reason"]="AMBIGUOUS_TIE"
        return report
    chosen=lead[0]
    report["selected_for_holdout"]=chosen
    try:
        report["holdout"]=holdout=phase(quotes,HOLDOUT,chosen)
    except ValueError as exc:
        report.update(reason="HOLDOUT_DATA_QUALITY_GATE",data_quality_issue=str(exc))
        return report
    if eligible(holdout,chosen):
        report.update(status="RESEARCH_REVIEW_REQUIRED",reason="HOLDOUT_MET_FLOORS_NOT_AUTHORIZED")
    else:
        report["reason"]="HOLDOUT_VETO_NO_FALLBACK"
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archives",nargs=len(ARCHIVES),type=Path,required=True)
    args=parser.parse_args()
    try:
        result=replicate(args.archives)
        print(json.dumps(result,indent=2,sort_keys=True,allow_nan=False))
        return 0
    except (ValueError,TypeError,OSError,csv.Error) as exc:
        print(f"Replication rejected: {exc}",file=sys.stderr)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
