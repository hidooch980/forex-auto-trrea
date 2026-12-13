"""Risk Gate interface and a reference implementation that mirrors the EA's vetoes.

The gate has the final word and can only tighten. It cannot create a trade,
and it cannot raise the risk the consensus layer proposed: the engine clamps
the effective risk to min(proposed, verdict.max_risk_pct). Lock reasons (the
three execution locks) and risk reasons are kept apart so a shadow run can
record "would have entered if unlocked" without ever granting execution.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Protocol

from mgx import prop_firm_sgb_rules as sgb
from mgx.consensus.model import Side


@dataclass(frozen=True)
class RiskGateRequest:
    symbol: str
    side: Side
    proposed_risk_pct: float
    decision_time_utc: str


@dataclass(frozen=True)
class RiskGateVerdict:
    lock_reasons: tuple[str, ...]
    risk_reasons: tuple[str, ...]
    max_risk_pct: float

    @property
    def allowed_ignoring_locks(self) -> bool:
        return not self.risk_reasons and self.max_risk_pct > 0.0

    @property
    def execution_permitted(self) -> bool:
        return self.allowed_ignoring_locks and not self.lock_reasons


class RiskGate(Protocol):
    def evaluate(self, request: RiskGateRequest) -> RiskGateVerdict: ...


# Mirrors MGX_ProfileLimits in MGX_Risk_Manager.mq5 (eligible, max risk, daily loss, max DD, max positions).
PROFILE_LIMITS = {
    "DEMO": (True, 0.50, 1.0, 5.0, 3),
    "PROP_CHALLENGE": (False, 0.25, 2.0, 4.0, 2),
    "PROP_FUNDED": (False, 0.25, 2.0, 4.0, 2),
    "PERSONAL_REAL": (False, 0.25, 1.0, 5.0, 2),
}


@dataclass(frozen=True)
class RiskGateInputs:
    """Snapshot of EA state. Defaults match the shipped build: every lock is false."""
    execution_build_enabled: bool = False
    start_enabled: bool = False
    allow_new_entries: bool = False
    paused: bool = False
    state_healthy: bool = True
    device_id_mismatch: bool = False
    account_profile: str = "DEMO"
    daily_loss_used_pct: float = 0.0
    total_drawdown_pct: float = 0.0
    open_risk_pct: float = 0.0
    open_positions: int = 0
    sgb_account_size: float | None = None


def _finite(*values: float) -> bool:
    return all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
               for v in values)


class ReferenceRiskGate:
    def __init__(self, inputs: RiskGateInputs = RiskGateInputs()) -> None:
        self.inputs = inputs

    def evaluate(self, request: RiskGateRequest) -> RiskGateVerdict:
        s = self.inputs
        locks = []
        if not s.execution_build_enabled:
            locks.append("EXECUTION_BUILD_LOCKED")
        if not s.start_enabled:
            locks.append("START_DISABLED")
        if not s.allow_new_entries:
            locks.append("NEW_ENTRIES_DISABLED")
        risks = []
        if s.paused:
            risks.append("PAUSED")
        if not s.state_healthy:
            risks.append("STATE_UNHEALTHY")
        if s.device_id_mismatch:
            risks.append("DEVICE_ID_MISMATCH")
        if not _finite(s.daily_loss_used_pct, s.total_drawdown_pct, s.open_risk_pct,
                       request.proposed_risk_pct) or request.proposed_risk_pct <= 0:
            return RiskGateVerdict(tuple(locks), tuple(risks + ["RISK_STATE_INVALID"]), 0.0)
        profile = PROFILE_LIMITS.get(s.account_profile)
        if profile is None or not profile[0]:
            risks.append("PROFILE_BLOCKED")
            return RiskGateVerdict(tuple(locks), tuple(risks), 0.0)
        _, max_risk, daily_limit, dd_limit, max_positions = profile
        open_limit = float("inf")
        if s.sgb_account_size is not None:
            if not sgb.ea_mode_allowed("automated_trading"):
                risks.append("SGB_AUTOMATED_ENTRIES_NOT_PERMITTED")
            daily_limit = min(daily_limit, sgb.EA_BUFFER_DAILY_STOP_PCT)
            dd_limit = min(dd_limit, sgb.EA_BUFFER_TOTAL_STOP_PCT)
            open_limit = sgb.ea_open_risk_buffer_pct(s.sgb_account_size)
        if s.open_positions >= max_positions:
            risks.append("MAX_POSITIONS_REACHED")
        daily_left = daily_limit - s.daily_loss_used_pct
        total_left = dd_limit - s.total_drawdown_pct
        open_left = open_limit - s.open_risk_pct
        if daily_left <= 0:
            risks.append("DAILY_LOSS_LIMIT_REACHED")
        if total_left <= 0:
            risks.append("TOTAL_DRAWDOWN_LIMIT_REACHED")
        if open_left <= 0:
            risks.append("OPEN_RISK_LIMIT_REACHED")
        cap = max(0.0, min(max_risk, daily_left, total_left, open_left))
        return RiskGateVerdict(tuple(locks), tuple(risks), 0.0 if risks else cap)
