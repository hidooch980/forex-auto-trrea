"""Phone-facing MGX Mobile API (read-only) and the EA status reader.

These routes are the ONLY ones intended for the future LAN gateway listener
(see build_mobile_gateway_app). They never expose owner/admin routes, and
every authenticated route accepts only GET with a `mobile:read` device token.
Missing or unreadable EA data is reported as NOT_AVAILABLE / INVALID; values
are never inferred or fabricated. execution_allowed is always false.
"""
from __future__ import annotations

import csv
import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from . import mobile_pairing
from mgx.mt5_audit_ingest import audit_mt5_audit_csv
from mgx.mt5_risk_state_ingest import audit_mt5_risk_state_csv

STATUS_SCHEMA = "MGX_STATUS_V1"
STATUS_MAX_BYTES = 64 * 1024
STATUS_MAX_FILES = 8
AUDIT_TAIL_ROWS = 20
STATUS_SECTIONS = ("account", "risk", "locks", "prop_rules", "device", "performance", "positions", "consensus")
_STATUS_FILE_RE = re.compile(r"^MGX_Status_[0-9]{1,20}_[0-9]{1,20}.json$")
_RISK_FILE_RE = re.compile(r"^MGX_RiskState_([0-9]{1,20})_([0-9]{1,20})_([A-Za-z0-9]{1,64}).csv$")
_KEY_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
NOT_AVAILABLE = "NOT_AVAILABLE"


class MobileRedeemPayload(BaseModel):
    code: str = Field(min_length=1, max_length=64)
    device_name: str = Field(min_length=1, max_length=64)
    public_key: str = Field(min_length=40, max_length=2048)

    model_config = ConfigDict(extra="forbid")


def _bearer(request: Request) -> str | None:
    header = request.headers.get("authorization", "") if request.headers else ""
    scheme, _, value = header.partition(" ")
    if scheme.lower() != "bearer" or not value.strip():
        return None
    return value.strip()


def require_mobile_read_scope(request: Request) -> dict[str, Any]:
    """Authenticate a paired phone; the token is read-only by construction."""
    if request.method not in ("GET", "HEAD"):
        raise HTTPException(status_code=403, detail="mobile_token_is_read_only")
    device = mobile_pairing.authenticate_device_token(_bearer(request))
    if device is None:
        raise HTTPException(status_code=401, detail="mobile_device_token_invalid_expired_or_revoked",
                            headers={"WWW-Authenticate": "Bearer"})
    return device


def _common_files_dir() -> Path | None:
    raw = os.getenv("MGX_MT5_COMMON_FILES_DIR", "").strip()
    if not raw:
        return None
    path = Path(raw).expanduser()
    return path if path.is_dir() else None


def _scalar(value: Any) -> bool:
    return value is None or isinstance(value, (bool, int, float, str)) and (
        not isinstance(value, str) or len(value) <= 256)


def _clean_section(value: Any) -> dict[str, Any] | None:
    """Allow one level of flat scalar fields (or lists of flat scalar dicts)."""
    if not isinstance(value, dict):
        return None
    out: dict[str, Any] = {}
    for key, item in list(value.items())[:64]:
        if not isinstance(key, str) or not _KEY_RE.match(key):
            continue
        if _scalar(item):
            out[key] = item
        elif isinstance(item, list) and len(item) <= 32 and all(
                isinstance(row, dict) and all(isinstance(k, str) and _KEY_RE.match(k) and _scalar(v)
                                              for k, v in row.items()) for row in item):
            out[key] = item
    return out


def _parse_utc(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.astimezone(timezone.utc) if parsed.tzinfo else None


def read_status_file(path: Path, now: float | None = None) -> dict[str, Any]:
    now = time.time() if now is None else now
    stale_after = int(os.getenv("MGX_STATUS_STALE_SECONDS", "30"))
    result: dict[str, Any] = {"file": path.name, "state": "INVALID"}
    try:
        if path.stat().st_size > STATUS_MAX_BYTES:
            result["reason"] = "status_file_too_large"
            return result
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        result["reason"] = "status_file_unreadable_or_not_json"
        return result
    if not isinstance(doc, dict) or doc.get("schema") != STATUS_SCHEMA:
        result["reason"] = "status_schema_unsupported"
        return result
    generated = _parse_utc(doc.get("generated_at_utc"))
    if generated is None:
        result["reason"] = "status_generated_at_utc_missing_or_invalid"
        return result
    age = now - generated.timestamp()
    result["generated_at_utc"] = generated.isoformat().replace("+00:00", "Z")
    result["age_seconds"] = round(age, 1)
    result["state"] = "FUTURE_TIMESTAMP" if age < -5 else ("STALE" if age > stale_after else "FRESH")
    for section in STATUS_SECTIONS:
        cleaned = _clean_section(doc.get(section))
        result[section] = cleaned if cleaned is not None else NOT_AVAILABLE
    # The phone never receives an execution grant, whatever the file says.
    result["execution_allowed"] = False
    return result


def read_risk_states(directory: Path | None) -> list[dict[str, Any]] | str:
    if directory is None:
        return NOT_AVAILABLE
    rows: list[dict[str, Any]] = []
    for path in sorted(directory.glob("MGX_RiskState_*.csv"))[:STATUS_MAX_FILES]:
        match = _RISK_FILE_RE.match(path.name)
        if not match:
            continue
        login, magic, scope = match.groups()
        try:
            res = audit_mt5_risk_state_csv(path, expected_account_login=login,
                                           expected_magic_number=int(magic), expected_scope_hash=scope)
        except (OSError, ValueError) as exc:
            rows.append({"file": path.name, "state": "INVALID", "reason": str(exc)[:120]})
            continue
        rows.append({
            "file": path.name, "state": "CHECKSUM_VALID" if res.checksum_valid else "INVALID",
            "version": res.version, "account_login": res.account_login, "magic_number": res.magic_number,
            "broker_day": res.day_key, "day_start_equity": res.day_start_equity,
            "equity_peak": res.equity_peak, "daily_lock": res.daily_lock,
            "drawdown_lock": res.drawdown_lock,
            "note": "Snapshot has no capture timestamp; freshness is unknown.",
        })
    return rows


def read_audit_tail(limit: int = AUDIT_TAIL_ROWS) -> dict[str, Any] | str:
    raw = os.getenv("MGX_MT5_AUDIT_CSV_PATH", "").strip()
    if not raw or not Path(raw).expanduser().is_file():
        return NOT_AVAILABLE
    try:
        res = audit_mt5_audit_csv(Path(raw).expanduser())
    except (OSError, ValueError, csv.Error) as exc:
        return {"state": "INVALID", "reason": str(exc)[:120]}
    tail = [
        {k: row.get(k, "") for k in ("time_server", "symbol", "magic", "event", "details")}
        for row in res.raw_rows[-limit:]
    ]
    return {"state": "VALID", "rows_seen": res.rows_seen, "time_basis": "broker_server_wall_time",
            "events": tail}


def build_status_snapshot(now: float | None = None) -> dict[str, Any]:
    directory = _common_files_dir()
    terminals: list[dict[str, Any]] | str
    if directory is None:
        terminals = NOT_AVAILABLE
    else:
        files = [p for p in sorted(directory.glob("MGX_Status_*.json")) if _STATUS_FILE_RE.match(p.name)]
        terminals = [read_status_file(p, now) for p in files[:STATUS_MAX_FILES]] or NOT_AVAILABLE
    return {
        "read_only": True,
        "scope": mobile_pairing.MOBILE_READ_SCOPE,
        "execution_allowed": False,
        "control_center_installation_id": mobile_pairing.installation_id(),
        "served_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "terminals": terminals,
        "risk_state_files": read_risk_states(directory),
        "audit": read_audit_tail(),
        "provenance": "Local MT5 export files on the Control Center PC; unverified, not broker-attested.",
    }


def mobile_redeem_pairing_code(payload: MobileRedeemPayload, request: Request):
    # Public by design: authenticated by the one-time, short-lived QR code.
    peer = request.client.host if getattr(request, "client", None) else "unknown"
    try:
        return {"ok": True, **mobile_pairing.redeem_pairing_code(
            payload.code, payload.device_name, payload.public_key, peer)}
    except mobile_pairing.PairingRateLimited as exc:
        raise HTTPException(status_code=429, detail="mobile_pairing_rate_limited",
                            headers={"Retry-After": str(exc.retry_after)}) from None
    except mobile_pairing.PairingError as exc:
        status = 409 if str(exc) == "paired_device_limit_reached" else 400
        raise HTTPException(status_code=status, detail=str(exc)) from None


def mobile_me(request: Request):
    device = require_mobile_read_scope(request)
    return {"device": device, "read_only": True, "execution_allowed": False}


def require_mobile_device_token(request: Request) -> str:
    """Authenticate a paired phone for self-unpair only (removes access, never grants it)."""
    token = _bearer(request)
    if mobile_pairing.authenticate_device_token(token) is None:
        raise HTTPException(status_code=401, detail="mobile_device_token_invalid_expired_or_revoked",
                            headers={"WWW-Authenticate": "Bearer"})
    return token  # type: ignore[return-value]


def mobile_unpair_self(request: Request):
    """The phone revokes its OWN token (unpair). It can only remove access, never grant it."""
    token = require_mobile_device_token(request)
    if not mobile_pairing.revoke_device_token(token):
        raise HTTPException(status_code=401, detail="mobile_device_token_invalid_expired_or_revoked",
                            headers={"WWW-Authenticate": "Bearer"})
    return {"ok": True, "revoked": True, "execution_allowed": False}


def mobile_status(request: Request):
    require_mobile_read_scope(request)
    return build_status_snapshot()


# (path, endpoint, methods). Registered as plain routes (not an included
# router) so route-level security tests see every phone-facing endpoint.
MOBILE_ROUTES = (
    ("/api/mobile/v1/pair/redeem", mobile_redeem_pairing_code, ["POST"]),
    ("/api/mobile/v1/me", mobile_me, ["GET"]),
    ("/api/mobile/v1/me", mobile_unpair_self, ["DELETE"]),
    ("/api/mobile/v1/status", mobile_status, ["GET"]),
)


def register_mobile_routes(target: FastAPI) -> None:
    for path, endpoint, methods in MOBILE_ROUTES:
        target.add_api_route(path, endpoint, methods=methods)


def build_mobile_gateway_app() -> FastAPI:
    """App for the future LAN TLS listener: phone routes only, no owner/admin routes."""
    gateway = FastAPI(title="MGX Mobile Gateway", version="1", docs_url=None, redoc_url=None, openapi_url=None)
    register_mobile_routes(gateway)
    return gateway
