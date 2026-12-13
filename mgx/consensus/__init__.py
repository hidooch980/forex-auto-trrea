"""MGX consensus voting engine: shadow-only reference model.

Eight closed-bar voters, a quorum aggregator, a Risk Gate veto and an
execution planner. Nothing in this package connects to a broker, the network or
the EA, and no decision it produces can authorize execution. See
docs/MGX_CONSENSUS_VOTING_ENGINE_DESIGN.md.
"""
from mgx.consensus.aggregator import ConsensusConfig, ConsensusResult, aggregate
from mgx.consensus.engine import ConsensusEngine, FinalAction, FinalDecision
from mgx.consensus.execution import ExecutionParams, ExecutionPlan, SymbolSpec, plan_execution
from mgx.consensus.market import ClosedBars, LookAheadError, MarketView, closed_only
from mgx.consensus.model import ConsensusError, Side, Stance, Vote, VoterKind
from mgx.consensus.risk_gate import (
    ReferenceRiskGate, RiskGate, RiskGateInputs, RiskGateRequest, RiskGateVerdict,
)
from mgx.consensus.voters import default_voters

SHADOW_ONLY = True
EXECUTION_ALLOWED = False

__all__ = [
    "ClosedBars", "ConsensusConfig", "ConsensusEngine", "ConsensusError", "ConsensusResult",
    "EXECUTION_ALLOWED", "ExecutionParams", "ExecutionPlan", "FinalAction", "FinalDecision",
    "LookAheadError", "MarketView", "ReferenceRiskGate", "RiskGate", "RiskGateInputs",
    "RiskGateRequest", "RiskGateVerdict", "SHADOW_ONLY", "Side", "Stance", "SymbolSpec", "Vote",
    "VoterKind", "aggregate", "closed_only", "default_voters", "plan_execution",
]
