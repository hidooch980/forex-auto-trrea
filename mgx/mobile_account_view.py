"""Read-only mobile report projection. A bearer determines the sole account."""
from datetime import datetime, timezone
import math
import re

from mgx.mobile_pairing import PairingDenied, PairingRegistry

_SYMBOL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,29}")


def _number(value):
    if (type(value) not in (int, float) or not math.isfinite(value)
            or abs(value) > 1e15):
        raise PairingDenied("Account report unavailable.")
    return value


def _utc(value):
    if not isinstance(value, str) or not re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", value):
        raise PairingDenied("Account report unavailable.")
    try:
        return datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError as exc:
        raise PairingDenied("Account report unavailable.") from exc


def _rows(value, *, history):
    maximum = 100 if history else 50
    if not isinstance(value, list) or len(value) > maximum:
        raise PairingDenied("Account report unavailable.")
    picked = []
    for row in value:
        if not isinstance(row, dict):
            raise PairingDenied("Account report unavailable.")
        symbol = row.get("symbol")
        if not isinstance(symbol, str) or not _SYMBOL.fullmatch(symbol):
            raise PairingDenied("Account report unavailable.")
        side = row.get("side")
        if side not in ("BUY", "SELL"):
            raise PairingDenied("Account report unavailable.")
        item = {"symbol": symbol, "side": side, "volume": _number(row.get("volume"))}
        if item["volume"] <= 0:
            raise PairingDenied("Account report unavailable.")
        pnl_key = "realized_pnl" if history else "unrealized_pnl"
        item[pnl_key] = _number(row.get(pnl_key))
        if history:
            _utc(row.get("closed_utc"))
            item["closed_utc"] = row["closed_utc"]
        picked.append(item)
    return picked


def load_private_report(registry: PairingRegistry, bearer, read_snapshot, *, now=None):
    """The trusted provider receives internal scope, never a phone-supplied ID."""
    scope = registry.scope_for_device(bearer)
    row = read_snapshot(scope)
    if (not isinstance(row, dict) or row.get("installation_id") != scope.installation_id
            or row.get("owner_id") != scope.owner_id or row.get("account_ref") != scope.account_ref):
        raise PairingDenied("Account report unavailable.")
    reported = _utc(row.get("as_of_utc"))
    current = now or datetime.now(timezone.utc)
    age = (current - reported).total_seconds()
    if age < 0:
        raise PairingDenied("Account report unavailable.")
    currency = row.get("currency")
    if not isinstance(currency, str) or not re.fullmatch("[A-Z]{3}", currency):
        raise PairingDenied("Account report unavailable.")
    source = row.get("source")
    if source not in ("SYNTHETIC_FIXTURE", "OWNER_BOUND_LOCAL_ADAPTER"):
        raise PairingDenied("Account report unavailable.")
    result = {
        "schema": "mgx-private-account-view-v1", "source": source, "as_of_utc": row["as_of_utc"],
        "freshness": "FRESH" if age <= 60 else "STALE", "age_seconds": int(age),
        "currency": currency, "balance": _number(row.get("balance")),
        "equity": _number(row.get("equity")), "used_margin": _number(row.get("used_margin")),
        "free_margin": _number(row.get("free_margin")),
        "open_positions": _rows(row.get("open_positions"), history=False),
        "recent_closed": _rows(row.get("recent_closed"), history=True),
        "risk_used": _number(row.get("risk_used")), "execution_allowed": False,
    }
    # Re-check after a slow snapshot lookup to honor a concurrent device revocation.
    if registry.scope_for_device(bearer) != scope:
        raise PairingDenied("Account report unavailable.")
    return result
