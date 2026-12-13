"""Research-only XAUUSD adverse-feed drill, with an externally verifiable decision trace."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
from pathlib import Path
import re
import sys

from crisis_replay import _bytes, _unique, _utc
from gold_research import scan

RUN_ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
DIGEST = re.compile(r"[a-f0-9]{64}")
GENESIS = "0"*64
FRAME = timedelta(minutes=5)
RECOVERY_BARS = 2
TRACE_LIMIT = 5000
BODY_KEYS = {"observed_at_utc","latest_bar_utc","evidence_sha256","state","verdict",
             "reason_codes","research_pattern_ids","execution_allowed","promotion_allowed"}


def _canon(obj):
    return json.dumps(obj,sort_keys=True,ensure_ascii=True,allow_nan=False,
                      separators=(",",":")).encode("ascii")


def _digest(obj):
    return hashlib.sha256(_canon(obj)).hexdigest()


def _iso(stamp):
    return stamp.strftime("%Y-%m-%dT%H:%M:%SZ") if stamp is not None else None


class DecisionTrace:
    """A local writer generates candidate checkpoints, never trusted checkpoints."""

    def __init__(self,run_id):
        if not isinstance(run_id,str) or not RUN_ID.fullmatch(run_id):
            raise ValueError("invalid run identifier")
        self.run_id = run_id
        self._rows=[]
        self._last=GENESIS

    def append(self,body):
        if not isinstance(body,dict) or set(body)!=BODY_KEYS or body["execution_allowed"] is not False or (
                body["promotion_allowed"] is not False):
            raise ValueError("invalid research trace record")
        if len(self._rows)>=TRACE_LIMIT:
            raise ValueError("decision trace exceeded record limit")
        row={"run_id":self.run_id,"sequence":len(self._rows)+1,"previous_sha256":self._last,
             "decision":body}
        head=_digest(row)
        row["record_sha256"]=head
        # Freeze caller-owned lists and nested values before retaining them.
        self._rows.append(json.loads(_canon(row)))
        self._last=head
        return head

    def snapshot(self):
        return json.loads(_canon(self._rows))

    def checkpoint_candidate(self):
        return {"run_id":self.run_id,"count":len(self._rows),"head_sha256":self._last}


def verify_trace(rows,trusted_head,expected_run):
    """Check full snapshot against an expected head obtained from outside the writer."""
    if not isinstance(expected_run,str) or not RUN_ID.fullmatch(expected_run):
        raise ValueError("invalid expected run")
    if (not isinstance(trusted_head,dict) or set(trusted_head)!={"run_id","count","head_sha256"}
            or trusted_head["run_id"]!=expected_run or type(trusted_head["count"]) is not int
            or not 1<=trusted_head["count"]<=TRACE_LIMIT or not isinstance(trusted_head["head_sha256"],str)
            or not DIGEST.fullmatch(trusted_head["head_sha256"])):
        raise ValueError("independently retained checkpoint required")
    if not isinstance(rows,list) or len(rows)!=trusted_head["count"]:
        raise ValueError("trace record count does not match retained checkpoint")
    previous=GENESIS
    for sequence,row in enumerate(rows,1):
        if (not isinstance(row,dict) or set(row)!={"run_id","sequence","previous_sha256","decision","record_sha256"}
                or row["run_id"]!=expected_run or type(row["sequence"]) is not int
                or row["sequence"]!=sequence or row["previous_sha256"]!=previous
                or not isinstance(row["record_sha256"],str) or not DIGEST.fullmatch(row["record_sha256"])):
            raise ValueError("trace order or structure mismatch")
        try:
            actual=_digest({k:v for k,v in row.items() if k!="record_sha256"})
        except (ValueError,TypeError) as exc:
            raise ValueError("trace record is not canonical JSON") from exc
        if not hmac.compare_digest(actual,row["record_sha256"]):
            raise ValueError("trace record changed")
        decision=row["decision"]
        if (not isinstance(decision,dict) or set(decision)!=BODY_KEYS
                or decision["execution_allowed"] is not False or decision["promotion_allowed"] is not False):
            raise ValueError("trace is outside research-only policy")
        previous=actual
    if not hmac.compare_digest(previous,trusted_head["head_sha256"]):
        raise ValueError("trace head differs from retained checkpoint")
    return {"status":"MATCHES_SUPPLIED_TRUSTED_HEAD","run_id":expected_run,"verified_records":len(rows),
            "checkpoint_custody_verified_by_application":False,"execution_allowed":False}


@dataclass
class RecoveryGate:
    """Cold start and feed interruptions require two new consecutive healthy closes."""
    _seen_clock: datetime | None = None
    _high_water: datetime | None = None
    _last_recovery_bar: datetime | None = None
    _streak: int = 0

    def _block(self):
        self._streak=0
        self._last_recovery_bar=None

    def check(self,*,observed_at_utc,feed_connected,case):
        now=_utc(observed_at_utc)  # evaluation clock, not the timestamp from the feed
        latest=None
        ids=[]
        try:
            evidence=_digest(case)
        except (ValueError,TypeError):
            evidence=None
        reasons=[]
        if self._seen_clock is not None and now<=self._seen_clock:
            self._block()
            reasons.append("NON_MONOTONIC_EVALUATION_CLOCK")
        else:
            self._seen_clock=now
            if feed_connected is not True:
                self._block()
                reasons.append("FEED_UNAVAILABLE")
            else:
                try:
                    if evidence is None or not isinstance(case,dict) or not case.get("bars"):
                        raise ValueError("case absent")
                    # Always evaluate age against the trusted evaluation clock.
                    bars,result=scan({**case,"as_of_utc":observed_at_utc})
                    latest=bars[-1].close_utc
                    other=[c for c in result["reasons"] if c!="NO_PATTERN_CONFIRMED"]
                except (ValueError,OverflowError,TypeError,KeyError,IndexError):
                    self._block()
                    reasons.append("INVALID_OR_INCOMPLETE_BARS")
                else:
                    if other:
                        self._block()
                        reasons.extend(other)
                    if self._high_water is not None and latest<=self._high_water:
                        reasons.append("DUPLICATE_OR_OLDER_CLOSE")
                    elif not other:
                        if self._last_recovery_bar is None or latest-self._last_recovery_bar!=FRAME:
                            self._streak=1
                        else:
                            self._streak=min(RECOVERY_BARS,self._streak+1)
                        self._high_water=self._last_recovery_bar=latest
                        if self._streak<RECOVERY_BARS:
                            reasons.append("WAITING_FOR_TWO_NEW_HEALTHY_CLOSES")
                        else:
                            ids=[row["id"] for row in result["candidate_patterns"]]
                            if not ids:
                                reasons.append("NO_PATTERN_CONFIRMED")

        return {"observed_at_utc":observed_at_utc,"latest_bar_utc":_iso(latest),
                "evidence_sha256":evidence,"reason_codes":reasons,
                "state":"READY" if self._streak>=RECOVERY_BARS else "RECOVERY_REQUIRED",
                "verdict":"RESEARCH_CANDIDATES_ONLY" if ids else "NO_TRADE",
                "research_pattern_ids":ids,"execution_allowed":False,"promotion_allowed":False}


def synthetic_drill():
    start=datetime(2025,2,3,12,tzinfo=timezone.utc)
    bars=[]
    for i in range(30):
        bar=dict(close_utc=_iso(start+i*FRAME),open=2000,high=2000.6,low=1999.4,close=2000)
        if i==28:
            bar.update(open=2000.3,high=2001.8,low=2000.1,close=2001.4)
        bars.append(bar)

    gate,trace=RecoveryGate(),DecisionTrace("synthetic-xauusd-adverse")
    plan=[
        ("COLD_START",20,20,True,{}),("SECOND_HEALTHY",21,21,True,{}),
        ("DISCONNECTED",22,22,False,{}),("OLD_AFTER_RECONNECT",22,21,True,{"delay":2}),
        ("MISSING_BAR",23,23,True,{"drop":True}),("HIGH_COST",24,24,True,{"cost":4}),
        ("NEWS_UNKNOWN",25,25,True,{"news":"UNKNOWN"}),("FIRST_NEW_RECOVERY_BAR",26,26,True,{}),
        ("DUPLICATE_RECOVERY_BAR",26,26,True,{"delay":2}),("SECOND_NEW_RECOVERY_BAR",27,27,True,{}),
        ("FRESH_BREAKOUT",28,28,True,{}),
    ]
    labels=[]
    for label,clock,last,conn,opt in plan:
        data=bars[last-20:last+1]
        if opt.get("drop"):
            data=data[:10]+data[11:]
        at=_iso(start+clock*FRAME+timedelta(seconds=opt.get("delay",1)))
        case={"symbol":"XAUUSD","timeframe":"M5","as_of_utc":_iso(start+last*FRAME),
              "window_status":"OPEN","news_status":opt.get("news","CLEAR"),
              "cost_usd_per_oz":opt.get("cost",0.1),"bars":data}
        trace.append(gate.check(observed_at_utc=at,feed_connected=conn,case=case))
        labels.append(label)
    return {"schema":"mgx-xauusd-adverse-drill-v1","provenance":"SYNTHETIC_OFFLINE_FIXTURE",
            "scenario_labels":labels,"journal":trace.snapshot(),
            "checkpoint_candidate_for_external_custody":trace.checkpoint_candidate(),
            "independently_retained_checkpoint_configured":False,
            "execution_allowed":False,"promotion_allowed":False}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    cmd=parser.add_subparsers(dest="command",required=True)
    cmd.add_parser("demo")
    verify=cmd.add_parser("verify")
    verify.add_argument("--report",type=Path,required=True)
    verify.add_argument("--trusted-head",type=Path,required=True)
    verify.add_argument("--run-id",required=True)
    args=parser.parse_args()
    try:
        if args.command=="demo":
            out=synthetic_drill()
        else:
            if args.report.samefile(args.trusted_head):
                raise ValueError("checkpoint cannot be read from the trace file")
            report=json.loads(_bytes(args.report),object_pairs_hook=_unique)
            trusted=json.loads(_bytes(args.trusted_head),object_pairs_hook=_unique)
            if not isinstance(report,dict):
                raise ValueError("invalid trace report")
            out=verify_trace(report.get("journal"),trusted,args.run_id)
        print(json.dumps(out,indent=2,sort_keys=True,allow_nan=False))
        return 0
    except (ValueError,OSError,TypeError) as exc:
        print(f"Gold drill rejected: {exc}",file=sys.stderr)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
