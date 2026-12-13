"""Consensus engine: voters -> quorum -> Risk Gate veto -> execution plan (shadow only)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from enum import Enum
import hashlib
import json
from typing import Sequence

from mgx.consensus.aggregator import ConsensusConfig, ConsensusResult, aggregate
from mgx.consensus.execution import ExecutionParams, ExecutionPlan, SymbolSpec, plan_execution
from mgx.consensus.market import MarketView, TF_SECONDS
from mgx.consensus.model import ConsensusError, Side, Stance, Vote, VoterKind, make_vote
from mgx.consensus.risk_gate import RiskGate, RiskGateRequest, RiskGateVerdict
from mgx.consensus.voters import Voter, default_voters


class FinalAction(str, Enum):
    NO_TRADE = "NO_TRADE"
    RISK_VETO = "RISK_VETO"
    SHADOW_WOULD_ENTER = "SHADOW_WOULD_ENTER"


@dataclass(frozen=True)
class FinalDecision:
    decision_id: str
    decision_time_utc: str
    symbol: str
    action: FinalAction
    reason: str
    consensus: ConsensusResult | None
    gate: RiskGateVerdict | None
    effective_risk_pct: float
    plan: ExecutionPlan | None
    # Shadow-only contract: this package never grants execution.
    shadow_only: bool = True
    execution_allowed: bool = False


def _iso(value) -> str:
    return value.isoformat().replace("+00:00", "Z")


def _decision_id(symbol: str, time_utc: str, version: str, votes: Sequence[Vote]) -> str:
    payload = {"symbol": symbol, "time": time_utc, "version": version,
               "votes": [[v.voter, v.stance.value, v.confidence, v.reason] for v in votes]}
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class ConsensusEngine:
    def __init__(self, gate: RiskGate, voters: Sequence[Voter] | None = None,
                 config: ConsensusConfig = ConsensusConfig(),
                 execution: ExecutionParams = ExecutionParams()) -> None:
        self.gate = gate
        self.voters = tuple(voters if voters is not None else default_voters())
        self.config = config
        self.execution = execution
        directional = sum(1 for v in self.voters if v.kind is VoterKind.DIRECTIONAL)
        config.validate(len(self.voters), directional)
        execution.validate()

    def collect_votes(self, view: MarketView) -> tuple[Vote, ...]:
        """Run every voter. A crashing voter fails closed: abstain (directional) or block (context)."""
        votes = []
        for voter in self.voters:
            try:
                vote = voter.vote(view)
                if not isinstance(vote, Vote) or vote.voter != voter.name or vote.kind is not voter.kind:
                    raise ConsensusError("voter_returned_invalid_vote")
            except Exception:
                if voter.kind is VoterKind.DIRECTIONAL:
                    vote = make_vote(voter.name, voter.kind, Stance.ABSTAIN, 0.0, "VOTER_ERROR")
                else:
                    vote = make_vote(voter.name, voter.kind, Stance.BLOCK, 1.0, "VOTER_ERROR")
            votes.append(vote)
        return tuple(votes)

    def decide(self, view: MarketView, spec: SymbolSpec, equity: float) -> FinalDecision:
        time_utc = _iso(view.decision_time_utc)
        last_close = view.execution_bars.last_close_time
        stale_after = timedelta(seconds=TF_SECONDS[view.execution_timeframe])
        if last_close is None or view.decision_time_utc - last_close > stale_after:
            return FinalDecision(_decision_id(view.symbol, time_utc, self.config.version, ()),
                                 time_utc, view.symbol, FinalAction.NO_TRADE, "DATA_STALE",
                                 None, None, 0.0, None)
        votes = self.collect_votes(view)
        result = aggregate(votes, self.config)
        decision_id = _decision_id(view.symbol, time_utc, self.config.version, votes)

        def done(action, reason, gate=None, risk=0.0, plan=None):
            return FinalDecision(decision_id, time_utc, view.symbol, action, reason,
                                 result, gate, risk, plan)

        if not result.passed or result.side is None:
            return done(FinalAction.NO_TRADE, result.reason)
        request = RiskGateRequest(view.symbol, result.side, self.execution.risk_pct, time_utc)
        try:
            verdict = self.gate.evaluate(request)
            if not isinstance(verdict, RiskGateVerdict):
                raise ConsensusError("risk_gate_returned_invalid_verdict")
            cap = float(verdict.max_risk_pct)
            if cap != cap:
                raise ConsensusError("risk_gate_cap_not_a_number")
        except Exception:
            verdict = RiskGateVerdict((), ("RISK_GATE_ERROR",), 0.0)
            cap = 0.0
        if not verdict.allowed_ignoring_locks:
            return done(FinalAction.RISK_VETO, (verdict.risk_reasons or ("RISK_CAP_ZERO",))[0], verdict)
        risk = min(self.execution.risk_pct, cap)
        plan, plan_reason = plan_execution(result.side, view, spec, equity, self.execution, risk)
        if plan is None:
            return done(FinalAction.NO_TRADE, plan_reason, verdict, risk)
        return done(FinalAction.SHADOW_WOULD_ENTER, "CONSENSUS_AND_RISK_GATE_PASSED", verdict, risk, plan)
