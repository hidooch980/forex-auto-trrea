"""SHADOW consensus voters in MGX_Risk_Manager.mq5.

The quorum and per-voter decision functions are compiled from the EA source
(C++ via mql5_view_shim) and checked against an independent Python transcription
of the consensus.v1 design (docs/MGX_CONSENSUS_VOTING_ENGINE_DESIGN.md, PR #261).
Source contracts pin that the voter code has no order path.
"""
import random
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

import mql5_view_shim as shim

EA = shim.EA_PATH.read_text(encoding="utf-8")
DATA = EA[EA.index("//@@MGX_VOTER_DATA_BEGIN"):EA.index("//@@MGX_VOTER_DATA_END")]
PURE = EA[EA.index("//@@MGX_CONSENSUS_PURE_BEGIN"):EA.index("//@@MGX_CONSENSUS_PURE_END")]
VOTERS = EA[EA.index("//@@MGX_VOTERS_BEGIN"):EA.index("//@@MGX_VOTERS_END")]
EN_TABLE = EA[EA.index("string mgxDbStrEn[MGX_S_COUNT]="):EA.index("string mgxDbStrFa[MGX_S_COUNT]=")]

STANCES = ["ABSTAIN", "LONG", "SHORT", "ENDORSE", "BLOCK"]
REASONS = ["QUORUM_MET", "BLOCKED_BY_CONTEXT", "NO_DIRECTIONAL_VOTES", "DIRECTIONAL_CONFLICT", "OPPOSITE_VETO",
           "INSUFFICIENT_PARTICIPATION", "QUORUM_NOT_MET", "DIRECTIONAL_QUORUM_NOT_MET", "LOW_CONFIDENCE"]
KINDS = [0, 0, 0, 0, 1, 1, 1, 1]

MAIN = r'''
#include <sstream>
int main(){
  std::string line;
  while(std::getline(std::cin,line)){
    std::istringstream in(line); std::string op; in>>op; double conf=0; mqlstring reason;
    if(op=="A"){ int st[8],kd[8]; double cf[8]; for(int i=0;i<8;i++)in>>st[i]; for(int i=0;i<8;i++)in>>kd[i]; for(int i=0;i<8;i++)in>>cf[i];
      int side,agree,dir,opp; double mean; int r=MGXConsensusAggregate(st,kd,cf,8,side,agree,dir,opp,mean);
      int f0=MGXConsensusFinal(r,false), f1=MGXConsensusFinal(r,true);
      std::printf("%d %d %d %d %d %.4f %d %d\n",r,side,agree,dir,opp,mean,f0,f1); continue; }
    int s=0;
    if(op=="M"){ double a,b; in>>a>>b; s=MGXVoteMomentum(a,b,conf,reason); }
    else if(op=="V"){ double a; in>>a; s=MGXVoteVolatility(a,conf,reason); }
    else if(op=="S"){ double p,ps,atr,med; in>>p>>ps>>atr>>med; s=MGXVoteSpread(p,ps,atr,med,conf,reason); }
    else if(op=="D"){ double e,j,g,c,k,f; in>>e>>j>>g>>c>>k>>f; std::printf("%.10f\n",MGXSyntheticDxy(e,j,g,c,k,f)); continue; }
    else if(op=="N"){ int a,b,c; in>>a>>b>>c; s=MGXVoteNews(a!=0,b!=0,c!=0,conf,reason); }
    else if(op=="E"){ int wd,mn,lo,ny; in>>wd>>mn>>lo>>ny; s=MGXVoteSession(wd,mn,lo!=0,ny!=0,conf,reason); }
    else if(op=="T"){ int n; in>>n; int st[3]; double sg[3]; for(int i=0;i<n;i++)in>>st[i]>>sg[i]; s=MGXVoteTrend(st,sg,n,conf,reason); }
    else if(op=="W"){ int n; in>>n; double h[200],l[200],c; for(int i=0;i<n;i++)in>>h[i]>>l[i]; in>>c; int nh,nl; double h1,h2,l1,l2;
      MGXSwings(h,l,n,2,120,nh,h1,h2,nl,l1,l2); s=MGXVoteStructure(nh,h1,h2,nl,l1,l2,c,conf,reason); }
    std::string r(reason.begin(),reason.end()); std::printf("%d %.6f %s\n",s,conf,r.c_str());
  }
  return 0;
}
'''


def ref_dxy(eurusd, usdjpy, gbpusd, usdcad, usdsek, usdchf):
    """ICE USDX formula, transcribed independently of the EA."""
    legs = (eurusd, usdjpy, gbpusd, usdcad, usdsek, usdchf)
    if any(not x > 0 for x in legs):
        return -1.0
    return (50.14348112 * eurusd ** -0.576 * usdjpy ** 0.136 * gbpusd ** -0.119
            * usdcad ** 0.091 * usdsek ** 0.042 * usdchf ** 0.036)


def ref_aggregate(stances, confs):
    """consensus.v1 aggregate(), transcribed from mgx/consensus/aggregator.py (PR #261)."""
    d = [(s, c) for s, k, c in zip(stances, KINDS, confs) if k == 0]
    longs = sum(1 for s, _ in d if s == "LONG")
    shorts = sum(1 for s, _ in d if s == "SHORT")
    blocked = any(s == "BLOCK" for s in stances)
    endorse = [c for s, c in zip(stances, confs) if s == "ENDORSE"]
    side = "LONG" if longs > shorts else "SHORT" if shorts > longs else None
    if side is None:
        agreeing, opposite, dir_agree = [], 0, 0
    else:
        agreeing = [c for s, c in d if s == side] + endorse
        opposite = shorts if side == "LONG" else longs
        dir_agree = longs if side == "LONG" else shorts
    participation = len(agreeing) + opposite
    mean = round(sum(agreeing) / len(agreeing), 4) if agreeing else 0.0
    if blocked:
        reason = "BLOCKED_BY_CONTEXT"
    elif longs == 0 and shorts == 0:
        reason = "NO_DIRECTIONAL_VOTES"
    elif side is None:
        reason = "DIRECTIONAL_CONFLICT"
    elif opposite >= 1:
        reason = "OPPOSITE_VETO"
    elif participation < 6:
        reason = "INSUFFICIENT_PARTICIPATION"
    elif len(agreeing) < 6:
        reason = "QUORUM_NOT_MET"
    elif dir_agree < 3:
        reason = "DIRECTIONAL_QUORUM_NOT_MET"
    elif mean < 0.55:
        reason = "LOW_CONFIDENCE"
    else:
        reason = "QUORUM_MET"
    return reason, side, len(agreeing), dir_agree, opposite, mean


def clip(v):
    return max(0.0, min(1.0, v))


def ref_momentum(rsi, roc):
    if rsi > 75:
        return "ABSTAIN", 0.0
    if rsi < 25:
        return "ABSTAIN", 0.0
    conf = clip(0.5 * abs(rsi - 50.0) / 25.0 + 0.5 * min(1.0, abs(roc) / 1.5))
    if 55 <= rsi <= 75 and roc >= 0.3:
        return "LONG", conf
    if 25 <= rsi <= 45 and roc <= -0.3:
        return "SHORT", conf
    return "ABSTAIN", 0.0


def ref_volatility(ratio):
    if ratio >= 2.5:
        return "BLOCK", 1.0
    if ratio > 1.8 or ratio < 0.7:
        return "ABSTAIN", 0.0
    return "ENDORSE", clip(1.0 - abs(ratio - 1.0) / 0.8)


def ref_spread(points, ps, atr, med):
    frac = points * ps / atr
    if points > 60 or frac > 0.10 or (med > 0 and points > 2.5 * med):
        return "BLOCK", 1.0
    return "ENDORSE", clip(1.0 - max(points / 60.0, frac / 0.10))


def ref_session(wd, minutes, london, ny):
    if wd == 5 or (wd == 6 and minutes < 18 * 60) or (wd == 4 and minutes >= 16 * 60 + 30):
        return "BLOCK", 1.0
    if 16 * 60 + 45 <= minutes < 18 * 60 + 15:
        return "BLOCK", 1.0
    if london and ny:
        return "ENDORSE", 1.0
    if london or ny:
        return "ENDORSE", 0.7
    return "ABSTAIN", 0.0


def ref_trend(states):
    if len(states) < 2:
        return "ABSTAIN", 0.0
    up = [s for s in states if s[0] == 1]
    down = [s for s in states if s[0] == -1]
    for aligned, other, stance in ((up, down, "LONG"), (down, up, "SHORT")):
        if len(aligned) >= 2 and not other:
            strength = sum(x[1] for x in aligned) / len(aligned)
            return stance, clip(0.7 * len(aligned) / len(states) + 0.3 * strength)
    return "ABSTAIN", 0.0


def ref_structure(highs, lows, close, k=2, lookback=120):
    n = len(highs)
    sh, sl = [], []
    for i in range(max(k, n - lookback), n - k):
        if highs[i] > max(highs[i - k:i]) and highs[i] > max(highs[i + 1:i + k + 1]):
            sh.append(highs[i])
        if lows[i] < min(lows[i - k:i]) and lows[i] < min(lows[i + 1:i + k + 1]):
            sl.append(lows[i])
    if len(sh) < 2 or len(sl) < 2:
        return "ABSTAIN", 0.0
    hh, hl = sh[-1] > sh[-2], sl[-1] > sl[-2]
    lh, ll = sh[-1] < sh[-2], sl[-1] < sl[-2]
    up, down = hh and hl, lh and ll
    bos_up, bos_down = close > sh[-1], close < sl[-1]
    if bos_up and not down:
        return "LONG", 0.85 if up else 0.65
    if bos_down and not up:
        return "SHORT", 0.85 if down else 0.65
    if up and not bos_down:
        return "LONG", 0.55
    if down and not bos_up:
        return "SHORT", 0.55
    return "ABSTAIN", 0.0


class ShadowConsensusParity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if shim.find_compiler() is None:
            raise unittest.SkipTest("no C++ compiler")
        cls._tmp = tempfile.TemporaryDirectory()
        cls.exe = shim.build(MAIN, Path(cls._tmp.name))

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def run_lines(self, lines):
        res = subprocess.run([str(self.exe)], input="\n".join(lines) + "\n", capture_output=True, text=True, check=True)
        return res.stdout.splitlines()

    def test_quorum_matches_design_reference(self):
        rng = random.Random(261)
        cases = []
        for _ in range(4000):
            st = [rng.choice(["LONG", "SHORT", "ABSTAIN"] if rng.random() < 0.8 else ["LONG", "LONG", "ABSTAIN"])
                  for _ in range(4)]
            st += [rng.choice(["ENDORSE", "ENDORSE", "ENDORSE", "ABSTAIN", "BLOCK"]) for _ in range(4)]
            cf = [0.0 if s == "ABSTAIN" else rng.choice([0.3, 0.45, 0.55, 0.6, 0.7, 0.85, 1.0]) for s in st]
            cases.append((st, cf))
        # hand-picked edges: all agree, exact 0.55 mean, one opposite veto, 2/4 directional
        cases.append((["LONG"] * 4 + ["ENDORSE"] * 4, [0.55] * 8))
        cases.append((["LONG", "LONG", "LONG", "SHORT"] + ["ENDORSE"] * 4, [0.9] * 8))
        cases.append((["LONG", "LONG", "ABSTAIN", "ABSTAIN"] + ["ENDORSE"] * 4, [0.9] * 8))
        cases.append((["LONG", "LONG", "LONG", "ABSTAIN"] + ["ENDORSE"] * 3 + ["ABSTAIN"], [0.9] * 7 + [0.0]))
        lines = ["A " + " ".join(str(STANCES.index(s)) for s in st) + " " + " ".join(map(str, KINDS)) + " " +
                 " ".join(repr(c) for c in cf) for st, cf in cases]
        out = self.run_lines(lines)
        seen = set()
        for (st, cf), row in zip(cases, out):
            r, side, agree, dirn, opp, mean, f0, f1 = row.split()
            ref = ref_aggregate(st, cf)
            got = (REASONS[int(r)], {0: None, 1: "LONG", 2: "SHORT"}[int(side)], int(agree), int(dirn), int(opp))
            self.assertEqual(got, ref[:5], (st, cf))
            self.assertAlmostEqual(float(mean), ref[5], delta=1.5e-4)
            seen.add(got[0])
            # Risk Gate is tighten-only.
            self.assertEqual(int(f0), 2 if got[0] == "QUORUM_MET" else 0)
            self.assertEqual(int(f1), 1 if got[0] == "QUORUM_MET" else 0)
        # With veto_opposite_count=1, participation == agree whenever the opposite check passes,
        # so QUORUM_NOT_MET is shadowed by INSUFFICIENT_PARTICIPATION (same as the Python engine).
        self.assertEqual(seen, set(REASONS) - {"QUORUM_NOT_MET"})

    def test_synthetic_dxy_matches_ice_formula(self):
        rng = random.Random(73)
        cases = [(1.0,) * 6, (0.0, 150.0, 1.27, 1.36, 10.5, 0.88), (1.08, -1.0, 1.27, 1.36, 10.5, 0.88)]
        for _ in range(300):
            cases.append((round(rng.uniform(0.8, 1.6), 5), round(rng.uniform(75, 160), 3), round(rng.uniform(1.0, 2.1), 5),
                           round(rng.uniform(0.95, 1.6), 5), round(rng.uniform(6.0, 11.5), 4), round(rng.uniform(0.7, 1.8), 5)))
        out = self.run_lines(["D " + " ".join(repr(x) for x in case) for case in cases])
        self.assertEqual(len(out), len(cases))
        for case, row in zip(cases, out):
            self.assertAlmostEqual(float(row), ref_dxy(*case), places=6, msg=case)

    def check(self, lines, refs):
        out = self.run_lines(lines)
        self.assertEqual(len(out), len(refs))
        for line, row, (stance, conf) in zip(lines, out, refs):
            s, c, _ = row.split()
            self.assertEqual(STANCES[int(s)], stance, line)
            self.assertAlmostEqual(float(c), conf, places=5, msg=line)

    def test_voter_decisions_match_design(self):
        rng = random.Random(8)
        lines, refs = [], []
        for _ in range(800):
            rsi, roc = round(rng.uniform(10, 90), 2), round(rng.uniform(-2.5, 2.5), 3)
            lines.append("M %r %r" % (rsi, roc))
            refs.append(ref_momentum(rsi, roc))
            ratio = round(rng.uniform(0.3, 3.0), 3)
            lines.append("V %r" % ratio)
            refs.append(ref_volatility(ratio))
            p, atr, med = round(rng.uniform(1, 90), 1), round(rng.uniform(1.0, 8.0), 2), rng.choice([0.0, 10.0, 25.0])
            lines.append("S %r 0.01 %r %r" % (p, atr, med))
            refs.append(ref_spread(p, 0.01, atr, med))
            wd, mn, lo, ny = rng.randrange(7), rng.randrange(1440), rng.randrange(2), rng.randrange(2)
            lines.append("E %d %d %d %d" % (wd, mn, lo, ny))
            refs.append(ref_session(wd, mn, lo, ny))
            n = rng.randrange(1, 4)
            states = [(rng.choice([1, -1, 0]), round(rng.random(), 3)) for _ in range(n)]
            lines.append("T %d %s" % (n, " ".join("%d %r" % s for s in states)))
            refs.append(ref_trend(states))
        for _ in range(300):
            n = rng.randrange(10, 60)
            price, highs, lows = 100.0, [], []
            for _ in range(n):
                price += rng.uniform(-1, 1)
                highs.append(round(price + rng.uniform(0, 1), 2))
                lows.append(round(price - rng.uniform(0, 1), 2))
            close = round(price + rng.uniform(-2, 2), 2)
            lines.append("W %d %s %r" % (n, " ".join("%r %r" % hl for hl in zip(highs, lows)), close))
            refs.append(ref_structure(highs, lows, close))
        for a in (0, 1):
            for b in (0, 1):
                for c in (0, 1):
                    lines.append("N %d %d %d" % (a, b, c))
                    refs.append(("ABSTAIN", 0.0) if not a else ("BLOCK", 1.0) if b else (("ABSTAIN", 0.0) if c else ("ENDORSE", 0.8)))
        self.check(lines, refs)


class ShadowConsensusSourceContract(unittest.TestCase):
    def test_voter_code_has_no_trade_calls(self):
        for region in (PURE, VOTERS):
            for token in ("OrderSend", "CTrade", "trade.", "Buy(", "Sell(", "PositionOpen", "PositionClose",
                          "PositionModify", "OrderDelete", "TRADE_ACTION_", "MqlTradeRequest", "WebRequest(",
                          "GlobalVariableSet", "GlobalVariableDel", "runtimeEnabled=", "PlaceEntry",
                          "ManagePositions", "mgxOrderLifecycle", "FileOpen", "SymbolSelect("):
                self.assertNotIn(token, region, token)
        self.assertEqual(re.findall(r'AuditEvent\("([A-Z_]+)"', VOTERS), ["SHADOW_CONSENSUS"])
        self.assertIn("shadow_only=true execution_allowed=false", VOTERS)

    def test_voters_use_closed_bars_and_standard_indicators(self):
        for call in ("iMA(_Symbol,tfs[i],20,0,MODE_EMA,PRICE_CLOSE)", "iMA(_Symbol,tfs[i],50,0,MODE_EMA,PRICE_CLOSE)",
                     "iATR(_Symbol,tfs[i],14)", "iRSI(_Symbol,PERIOD_M15,14,PRICE_CLOSE)"):
            self.assertIn(call, VOTERS)
        # Closed bars only: every data read starts at shift 1.
        for args in re.findall(r"MGXVBuf\(([^)]*)\)", VOTERS):
            if "int handle" not in args:
                self.assertRegex(args, r",1,", args)
        for args in re.findall(r"(?:CopyClose|CopyHigh|CopyLow|CopyRates)\(([^;]*?)\)", VOTERS):
            self.assertRegex(args, r"^[^,]+,PERIOD_\w+,1,", args)
        for args in re.findall(r"(?:iClose|iTime)\(([^)]*)\)", VOTERS):
            self.assertTrue(args.endswith(",1"), args)
        self.assertIn("CopyBuffer(mgxVHandle[6],0,1,96,atrs)", VOTERS)
        self.assertIn("bar!=mgxVLastBar", VOTERS)
        self.assertIn("IndicatorRelease(", VOTERS)
        self.assertIn("MGXVotersDeinit();", EA[EA.index("void MGXDashboardDestroy()"):])

    def test_risk_gate_only_tightens(self):
        final = EA[EA.index("int MGXConsensusFinal("):EA.index("int MGXVoteTrend(")]
        self.assertIn("if(reason!=MGX_Q_MET)\n      return(MGX_F_NO_TRADE);", final)
        self.assertIn("MGXConsensusFinal(reason,riskVeto)", VOTERS)
        self.assertNotIn("mgxDbQReason=MGX_Q_MET", EA)

    def test_quorum_constants_match_design(self):
        for token in ("MGX_Q_MIN_AGREE           6", "MGX_Q_MIN_DIRECTIONAL     3", "MGX_Q_MIN_PARTICIPATION   6",
                      "MGX_Q_VETO_OPPOSITE       1", "MGX_Q_MIN_MEAN_CONFIDENCE 0.55"):
            self.assertIn(token, PURE)

    def test_strip_is_labelled_shadow_signal_only(self):
        self.assertIn('"SHADOW \\x2014 signal only"', EN_TABLE)
        voters = EA[EA.index("void MGXDbShadowBadge("):EA.index("void MGXDbPaintControls(")]
        self.assertIn("MGXDbT(MGX_S_SHADOW)", voters)
        self.assertIn("MGXDbShadowBadge(", EA[EA.index("void MGXDbPaintVoteStrip("):EA.index("void MGXDbPaintControls(")])
        self.assertIn("mgxDbVReady", voters)

    def test_news_voter_never_uses_the_network(self):
        self.assertNotIn("WebRequest(", EA)
        self.assertNotIn("https://", EA)
        # No data is NEUTRAL (warning chip), never BLOCK and never a fake clear.
        self.assertIn('if(!dataOk) { reason="NEWS_NO_DATA"; return(MGX_V_ABSTAIN); }', PURE)
        self.assertNotIn("NEWS_DATA_MISSING", EA)
        self.assertIn("mgxDbVWarn[7]=!dataOk;", VOTERS)
        self.assertIn("MGXVDataNewsFile(TimeGMT(),high,medium,fileWhy)", VOTERS)

    def test_voter_data_region_is_read_only(self):
        for token in ("OrderSend", "CTrade", "trade.", "PositionClose", "PositionModify", "OrderDelete",
                      "TRADE_ACTION_", "MqlTradeRequest", "WebRequest(", "GlobalVariableSet", "GlobalVariableDel",
                      "runtimeEnabled", "FileWrite", "FILE_WRITE", "FileDelete", "FileMove", "https://",
                      "accountProfileAllowsValidation", "InpStartEnabled", "InpAllowNewEntries"):
            self.assertNotIn(token, DATA, token)
        self.assertEqual(re.findall(r"FileOpen\(([^;]*)\);", DATA),
                         ["MGX_NEWS_FILE,FILE_READ|FILE_TXT|FILE_ANSI|FILE_SHARE_READ|FILE_SHARE_WRITE"])
        self.assertIn('#define MGX_NEWS_FILE        "MGX\\\\news_calendar.csv"', DATA)
        self.assertIn("#define MGX_NEWS_MAX_AGE_SEC 691200", DATA)  # 8 days
        self.assertEqual(set(re.findall(r"SymbolSelect\(([^)]*)\)", DATA)), {"s,true"})
        for args in re.findall(r"CopyRates\(([^;]*?)\)", DATA):
            self.assertRegex(args, r"^[^,]+,PERIOD_H1,1,", args)
        for reason in ("DXY_LEG_MISSING_", "DXY_LEG_STALE_", "DXY_LEG_NO_DATA_", "DXY_STALE", "DXY_INSUFFICIENT_OVERLAP",
                       "STALE", "BAD_HEADER", "BAD_MAGIC", "BAD_ROW_", "GENERATED_IN_FUTURE"):
            self.assertIn('"%s' % reason, DATA)
        self.assertIn("mgxDbVWarn[3]=(nd<31);", VOTERS)
        self.assertIn("MGXSyntheticDxy(", PURE)


class SyntheticDxyReference(unittest.TestCase):
    def test_reference_formula_known_values(self):
        # All legs at 1.0 -> the ICE constant itself.
        self.assertAlmostEqual(ref_dxy(1, 1, 1, 1, 1, 1), 50.14348112, places=8)
        base = (1.08, 150.0, 1.27, 1.36, 10.5, 0.88)
        v = ref_dxy(*base)
        # Geometric index: a 1% move in one leg moves the index by exactly (1.01**w - 1).
        for i, w in enumerate((-0.576, 0.136, -0.119, 0.091, 0.042, 0.036)):
            bumped = list(base)
            bumped[i] *= 1.01
            self.assertAlmostEqual(ref_dxy(*bumped) / v, 1.01 ** w, places=12)
        self.assertEqual(ref_dxy(0.0, 150.0, 1.27, 1.36, 10.5, 0.88), -1.0)


if __name__ == "__main__":
    unittest.main()
