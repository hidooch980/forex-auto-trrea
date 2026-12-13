"""Versioned MGX -> EA inbound command contract (v1, read-only shadow).

MGX Core (the Python "brain") may emit at most one *proposal* record per
symbol/magic for the MT5 EA to re-check against its own local vetoes.  The
record is a research artefact only:

* 'trade_signal' is always 'NO_TRADE' and 'execution_allowed' is always
  'false'.  The EA never routes a record to PlaceEntry or any trade.* call;
  it only logs WOULD_ACCEPT / WOULD_VETO to its audit CSV.
* 'sha256' is an *unkeyed* integrity checksum over the preceding columns.
  It detects corruption/truncation; it is NOT authentication.

'ea_veto_check' and 'exit_proposal_check' are pure Python mirrors of
MGX_VETO_CHECK and MGX_ExitProposalCheck in mt5/Experts/MGX_Risk_Manager.mq5
so both sides can be parity-tested.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import secrets
from typing import Any, Mapping, Sequence

CONTRACT_VERSION = "1.0"
RECORD_TYPE = "MGX_EA_COMMAND"
SCHEMA_PATH = Path(__file__).resolve().parent / "contracts" / "mgx_ea_command_v1.schema.json"
COLUMN_ORDER: tuple[str, ...] = (
    "contract_version", "record_type", "seq", "nonce", "expires_at_utc",
    "profile_id", "symbol", "side", "proposed_risk_percent", "regime_verdict",
    "regime_risk_multiplier", "exit_proposal", "trade_signal",
    "execution_allowed", "sha256",
)
PROFILES = ("DEMO", "PERSONAL_REAL", "PROP_CHALLENGE", "PROP_FUNDED")
VALIDATION_ELIGIBLE_PROFILES = frozenset({"DEMO"})
SIDES = ("BUY", "SELL", "NONE")
REGIME_VERDICTS = ("ALLOW", "REDUCE", "BLOCK")
MAX_PROPOSED_RISK_PERCENT = 5.0
EXIT_PROPOSAL_PATTERN = re.compile(
    r"^(NONE|ticket=[1-9][0-9]{0,19};new_sl=[0-9]+(\.[0-9]+)?;close_fraction=[0-9]+(\.[0-9]+)?;reasons=[a-z0-9_]+(\+[a-z0-9_]+)*)$"
)
_EXPIRES_PATTERN = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")


class CommandContractError(ValueError):
    """Malformed, tampered, expired or non-conforming command record."""


def _utc(value: str, name: str) -> datetime:
    if not isinstance(value, str) or not _EXPIRES_PATTERN.match(value):
        raise CommandContractError(name + "_must_be_utc_seconds_z")
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def _fmt_number(value: float, digits: int = 8) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
        raise CommandContractError("number_must_be_finite")
    text = f"{float(value):.{digits}f}".rstrip("0").rstrip(".")
    return text if text else "0"


def command_checksum(values: Sequence[str]) -> str:
    """Uppercase SHA-256 hex of the '|'-joined columns (same as EA RiskStateChecksum)."""
    payload = "|".join(values)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest().upper()


def load_schema() -> dict[str, Any]:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


@dataclass(frozen=True)
class ExitProposal:
    """Tighten-only exit proposal for one EA-owned position (advisory only)."""

    position_ticket: int
    new_sl: float
    close_fraction: float
    reasons: tuple[str, ...]

    def encode(self) -> str:
        if isinstance(self.position_ticket, bool) or not isinstance(self.position_ticket, int) or self.position_ticket <= 0:
            raise CommandContractError("exit_position_ticket_invalid")
        if not self.reasons or any(not re.fullmatch(r"[a-z0-9_]+", r) for r in self.reasons):
            raise CommandContractError("exit_reasons_invalid")
        if float(self.new_sl) < 0 or not 0 <= float(self.close_fraction) < 1:
            raise CommandContractError("exit_values_invalid")
        if float(self.new_sl) == 0 and float(self.close_fraction) == 0:
            raise CommandContractError("exit_proposal_empty")
        text = (f"ticket={self.position_ticket};new_sl={_fmt_number(self.new_sl)};"
                f"close_fraction={_fmt_number(self.close_fraction)};reasons={'+'.join(self.reasons)}")
        if not EXIT_PROPOSAL_PATTERN.match(text):
            raise CommandContractError("exit_proposal_format_invalid")
        return text


def decode_exit_proposal(text: str) -> ExitProposal | None:
    if not isinstance(text, str) or not EXIT_PROPOSAL_PATTERN.match(text):
        raise CommandContractError("exit_proposal_format_invalid")
    if text == "NONE":
        return None
    parts = dict(item.split("=", 1) for item in text.split(";"))
    return ExitProposal(int(parts["ticket"]), float(parts["new_sl"]),
                        float(parts["close_fraction"]), tuple(parts["reasons"].split("+")))


def exit_proposal_from_smart_exit(management: Mapping[str, Any], *, position_ticket: int) -> ExitProposal | None:
    """Convert smart_tpsl.manage_open_trade output into a contract proposal.

    Break-even, ATR trailing and the partial close at 1R are all carried.
    """
    reasons = list(management.get("reasons", ()))
    close_fraction = float(management.get("close_fraction", 0.0))
    if close_fraction > 0:
        reasons.append("partial_close_1r")
    new_sl = float(management["new_sl"]) if management.get("modify_sl") else 0.0
    if new_sl == 0 and close_fraction == 0:
        return None
    return ExitProposal(position_ticket, new_sl, close_fraction, tuple(reasons))


def build_command(
    *, seq: int, profile_id: str, symbol: str, side: str,
    base_risk_percent: float, regime_gate: Any, now_utc: datetime,
    ttl_seconds: int = 120, exit_proposal: ExitProposal | None = None,
    nonce: str | None = None,
) -> dict[str, str]:
    """Build and checksum a NO_TRADE proposal record from a regime-gate decision.

    proposed_risk_percent = base risk x regime multiplier (0 when BLOCK).
    """
    verdict = getattr(regime_gate, "verdict", None)
    multiplier = getattr(regime_gate, "risk_multiplier", None)
    if verdict not in REGIME_VERDICTS or isinstance(multiplier, bool) or not isinstance(multiplier, (int, float)):
        raise CommandContractError("regime_gate_decision_required")
    if getattr(regime_gate, "execution_allowed", True) is not False:
        raise CommandContractError("regime_gate_must_not_grant_execution")
    if not isinstance(now_utc, datetime) or now_utc.tzinfo is None:
        raise CommandContractError("now_utc_timezone_required")
    if isinstance(ttl_seconds, bool) or not isinstance(ttl_seconds, int) or not 1 <= ttl_seconds <= 3600:
        raise CommandContractError("ttl_seconds_out_of_range")
    if isinstance(base_risk_percent, bool) or not isinstance(base_risk_percent, (int, float)) \
            or not math.isfinite(float(base_risk_percent)) or not 0 <= base_risk_percent <= MAX_PROPOSED_RISK_PERCENT:
        raise CommandContractError("base_risk_percent_out_of_range")
    proposed = 0.0 if verdict == "BLOCK" else float(base_risk_percent) * float(multiplier)
    expires = datetime.fromtimestamp(int(now_utc.timestamp()) + ttl_seconds, tz=timezone.utc)
    values = {
        "contract_version": CONTRACT_VERSION,
        "record_type": RECORD_TYPE,
        "seq": str(seq) if isinstance(seq, int) and not isinstance(seq, bool) else "",
        "nonce": nonce if nonce is not None else secrets.token_hex(16).upper(),
        "expires_at_utc": expires.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "profile_id": profile_id,
        "symbol": symbol,
        "side": side,
        "proposed_risk_percent": _fmt_number(proposed),
        "regime_verdict": verdict,
        "regime_risk_multiplier": _fmt_number(float(multiplier)),
        "exit_proposal": exit_proposal.encode() if exit_proposal is not None else "NONE",
        "trade_signal": "NO_TRADE",
        "execution_allowed": "false",
    }
    values["sha256"] = command_checksum([values[c] for c in COLUMN_ORDER[:-1]])
    return validate_command(values, now_utc=now_utc)


def _schema_check(record: Mapping[str, Any], schema: Mapping[str, Any]) -> None:
    if not isinstance(record, Mapping):
        raise CommandContractError("record_must_be_mapping")
    if set(record) != set(schema["required"]):
        raise CommandContractError("record_fields_mismatch")
    for name, rule in schema["properties"].items():
        value = record.get(name)
        if not isinstance(value, str):
            raise CommandContractError(name + "_must_be_string")
        if "," in value or "\n" in value or "\r" in value or "|" in value:
            raise CommandContractError(name + "_contains_delimiter")
        if "const" in rule and value != rule["const"]:
            raise CommandContractError(name + "_const_mismatch")
        if "enum" in rule and value not in rule["enum"]:
            raise CommandContractError(name + "_not_in_enum")
        if "pattern" in rule and not re.fullmatch(rule["pattern"], value):
            raise CommandContractError(name + "_pattern_mismatch")


def validate_command(record: Mapping[str, Any], *, now_utc: datetime | None = None) -> dict[str, str]:
    """Fail-closed schema, checksum, invariant and (optional) expiry validation."""
    _schema_check(record, load_schema())
    values = {c: record[c] for c in COLUMN_ORDER}
    if command_checksum([values[c] for c in COLUMN_ORDER[:-1]]) != values["sha256"]:
        raise CommandContractError("sha256_mismatch")
    risk = float(values["proposed_risk_percent"])
    multiplier = float(values["regime_risk_multiplier"])
    if not 0 <= risk <= MAX_PROPOSED_RISK_PERCENT or not 0 <= multiplier <= 1:
        raise CommandContractError("risk_values_out_of_range")
    if values["regime_verdict"] == "BLOCK" and (risk != 0 or multiplier != 0):
        raise CommandContractError("block_verdict_requires_zero_risk")
    decode_exit_proposal(values["exit_proposal"])
    if now_utc is not None and _utc(values["expires_at_utc"], "expires_at_utc") <= now_utc.astimezone(timezone.utc):
        raise CommandContractError("command_expired")
    return values


def write_command_csv(path: str | Path, record: Mapping[str, str]) -> Path:
    """Atomically write header + one record (ASCII, comma-delimited) for the EA."""
    values = validate_command(record)
    target = Path(path)
    temp = target.with_name(target.name + ".tmp")
    body = ",".join(COLUMN_ORDER) + "\n" + ",".join(values[c] for c in COLUMN_ORDER) + "\n"
    temp.write_bytes(body.encode("ascii"))
    os.replace(temp, target)
    return target


def read_command_csv(path: str | Path, *, now_utc: datetime | None = None) -> dict[str, str]:
    lines = Path(path).read_bytes().decode("ascii").splitlines()
    if len(lines) != 2 or tuple(lines[0].split(",")) != COLUMN_ORDER:
        raise CommandContractError("command_csv_shape_invalid")
    cells = lines[1].split(",")
    if len(cells) != len(COLUMN_ORDER):
        raise CommandContractError("command_csv_width_invalid")
    return validate_command(dict(zip(COLUMN_ORDER, cells)), now_utc=now_utc)


# ---------------------------------------------------------------------------
# Pure mirrors of the EA-side local vetoes (parity-tested against the MQL5).
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class EaLocalState:
    """EA-local facts MGX_VETO_CHECK consults. Never sourced from MGX."""

    symbol: str
    profile_id: str
    profile_allows_validation: bool
    state_healthy: bool
    daily_lock: bool
    equity_drawdown_lock: bool
    spread_allowed: bool
    free_margin_allowed: bool
    aggregate_open_risk_allowed: bool
    own_positions: int
    max_positions_per_symbol: int
    account_positions: int
    max_total_positions: int
    allow_long: bool
    allow_short: bool
    local_risk_cap_percent: float
    last_seq: int = 0


def ea_veto_check(record: Mapping[str, str], state: EaLocalState, *, now_utc: datetime) -> tuple[str, tuple[str, ...]]:
    """Mirror of MGX_VETO_CHECK: returns (WOULD_ACCEPT|WOULD_VETO, reasons)."""
    reasons: list[str] = []
    try:
        values = validate_command(record)
    except CommandContractError:
        return "WOULD_VETO", ("contract_invalid",)
    if int(values["seq"]) <= state.last_seq:
        reasons.append("seq_replay_or_stale")
    if _utc(values["expires_at_utc"], "expires_at_utc") <= now_utc.astimezone(timezone.utc):
        reasons.append("command_expired")
    if values["symbol"] != state.symbol:
        reasons.append("symbol_mismatch")
    if values["profile_id"] != state.profile_id:
        reasons.append("profile_mismatch")
    if values["profile_id"] not in VALIDATION_ELIGIBLE_PROFILES or not state.profile_allows_validation:
        reasons.append("profile_blocked")
    if values["regime_verdict"] == "BLOCK":
        reasons.append("regime_block")
    side = values["side"]
    if side == "NONE":
        reasons.append("no_entry_side")
    elif (side == "BUY" and not state.allow_long) or (side == "SELL" and not state.allow_short):
        reasons.append("side_disabled")
    risk = float(values["proposed_risk_percent"])
    if risk <= 0:
        reasons.append("proposed_risk_invalid")
    elif risk > state.local_risk_cap_percent:
        reasons.append("proposed_risk_above_local_cap")
    if not state.state_healthy:
        reasons.append("state_unhealthy")
    if state.daily_lock:
        reasons.append("daily_lock")
    if state.equity_drawdown_lock:
        reasons.append("equity_drawdown_lock")
    if not state.spread_allowed:
        reasons.append("spread")
    if state.own_positions >= state.max_positions_per_symbol:
        reasons.append("max_positions_per_symbol")
    if state.account_positions >= state.max_total_positions:
        reasons.append("max_total_positions")
    if not state.aggregate_open_risk_allowed:
        reasons.append("aggregate_open_risk")
    if not state.free_margin_allowed:
        reasons.append("free_margin")
    return ("WOULD_ACCEPT" if not reasons else "WOULD_VETO"), tuple(reasons)


def exit_proposal_check(
    *, is_buy: bool, current_sl: float, proposed_sl: float, bid: float, ask: float,
    point: float, stops_level_points: int, freeze_level_points: int,
    position_volume: float, close_fraction: float, volume_step: float,
    volume_min: float, initial_risk_baseline: float,
) -> tuple[str, tuple[str, ...]]:
    """Mirror of MGX_ExitProposalCheck (tighten-only, stops/freeze, volume step)."""
    numbers = (current_sl, proposed_sl, bid, ask, point, position_volume,
               close_fraction, volume_step, volume_min, initial_risk_baseline)
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(float(v)) for v in numbers) \
            or bid <= 0 or ask <= 0 or ask < bid or point <= 0 or position_volume <= 0 \
            or volume_step <= 0 or volume_min <= 0 or current_sl < 0 or proposed_sl < 0 \
            or close_fraction < 0 or stops_level_points < 0 or freeze_level_points < 0:
        return "WOULD_VETO", ("invalid_input",)
    reasons: list[str] = []
    if not initial_risk_baseline > 0:
        reasons.append("risk_baseline_missing")
    if proposed_sl <= 0 and close_fraction <= 0:
        reasons.append("empty_proposal")
    freeze = freeze_level_points * point
    if current_sl > 0 and freeze > 0:
        distance = (bid - current_sl) if is_buy else (current_sl - ask)
        if distance <= freeze:
            reasons.append("freeze_level")
    if proposed_sl > 0:
        if current_sl > 0 and ((is_buy and proposed_sl <= current_sl) or (not is_buy and proposed_sl >= current_sl)):
            reasons.append("sl_not_tighter")
        if (is_buy and proposed_sl >= bid) or (not is_buy and proposed_sl <= ask):
            reasons.append("sl_wrong_side")
        else:
            gap = (bid - proposed_sl) if is_buy else (proposed_sl - ask)
            if gap < stops_level_points * point:
                reasons.append("stops_level")
    if close_fraction > 0:
        if close_fraction >= 1:
            reasons.append("close_fraction_invalid")
        else:
            close_volume = math.floor(position_volume * close_fraction / volume_step + 1e-8) * volume_step
            if close_volume < volume_min - 1e-12:
                reasons.append("partial_volume_below_min")
            remaining = position_volume - close_volume
            if remaining > 1e-12 and remaining < volume_min - 1e-12:
                reasons.append("remaining_volume_below_min")
    return ("WOULD_ACCEPT" if not reasons else "WOULD_VETO"), tuple(reasons)
