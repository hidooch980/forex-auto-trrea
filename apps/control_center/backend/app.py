import os
import base64
import json
import sys
import hashlib
from datetime import datetime, timezone
from math import isfinite
from dataclasses import asdict
from typing import Any
from pathlib import Path
from urllib.parse import urlsplit

_REPO_ROOT = str(Path(__file__).resolve().parents[3])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator
from . import auth
from . import mobile_pairing
from .mobile_api import register_mobile_routes
from .qr_encoder import encode_matrix, matrix_to_png, matrix_to_svg
from mgx.phase3_runtime import Phase3Journal, Phase3StoreError, IdempotencyConflict
from mgx.live_reports import build_live_market_report
from mgx.integrated_store import MGXIntegratedStore, IntegratedStoreError
from mgx.gfimac import CostClass, DataRecord, DataStatus, SourceContract, SourceStatus, GFIMACError
from mgx.provider_adapter import ProviderAdapterError, ProviderBatch, ProviderRequest
from mgx.source_health import ObservationOutcome, SourceHealthError
from mgx.omnibrain_runtime import EvidenceEnvelope, OmniBrainCoordinator, OmniBrainValidationError
from .config import AppConfig
from .engine import choose_regime, choose_strategy, authorize_trade
from .i18n import catalog_for_frontend, translate
from mgx.ftmo_compliance import account_registry
from mgx.broker_directory import directory as broker_directory

from mgx.portfolio_risk_guard import (
    PortfolioSnapshot, Position as RiskPosition, TradeIntent as RiskTradeIntent,
    evaluate_portfolio,
)
from mgx.erp_api.router import build_erp_router, default_ledger_path
from mgx.risk_state_store import PersistentRiskLedger
from mgx.capability_adapters import create_mgx_core
from mgx.orchestrator import ResearchRequest
from mgx.source_registry import CANDIDATE_SOURCES, source_status_summary

app = FastAPI(title="Meta MGX 5", version="5.2.0")
cfg = AppConfig()

# One canonical, in-process MGX research core; it has no order-submission interface.
MGX_CORE = create_mgx_core()
if os.getenv("AUTH_BOOTSTRAP_EMPTY_DB", "").strip().lower() == "true" and not auth.DB_PATH.expanduser().exists():
    auth.init_auth(initialize=True)
else:
    auth.init_auth()

@app.middleware("http")
async def apply_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    if os.getenv("COOKIE_SECURE", "true").lower() == "true":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response



class MGXClosedOhlcRowPayload(BaseModel):
    schema_version: str = Field(pattern="^2$")
    source: str = Field(pattern="^MT5_TERMINAL$")
    broker_server_id: str = Field(min_length=1, max_length=160)
    terminal_instance_id: str = Field(min_length=1, max_length=160)
    symbol: str = Field(min_length=1, max_length=32)
    timeframe: str = Field(pattern="^(M5|M15|M30|H1|H4|D1|W1)$")
    bar_open_utc: str = Field(min_length=20, max_length=40)
    server_utc_offset_seconds: str = Field(pattern="^-?[0-9]{1,6}$")
    offset_evidence_ref: str = Field(min_length=1, max_length=200)
    offset_verified_at_utc: str = Field(min_length=20, max_length=40)
    offset_valid_from_utc: str = Field(min_length=20, max_length=40)
    offset_valid_until_utc: str = Field(min_length=20, max_length=40)
    open: str = Field(min_length=1, max_length=40)
    high: str = Field(min_length=1, max_length=40)
    low: str = Field(min_length=1, max_length=40)
    close: str = Field(min_length=1, max_length=40)
    tick_volume: str = Field(pattern="^[0-9]{1,20}$")
    volume_kind: str = Field(pattern="^BROKER_TICK$")
    bar_closed: str = Field(pattern="^true$")
    captured_at_utc: str = Field(min_length=20, max_length=40)

    model_config = ConfigDict(extra="forbid")


class MGXClosedOhlcSnapshotPayload(BaseModel):
    market_source_id: str = Field(min_length=1, max_length=200)
    market_dataset_id: str = Field(min_length=1, max_length=200)
    symbol: str = Field(min_length=1, max_length=32)
    timeframe: str = Field(pattern="^(M5|M15|M30|H1|H4|D1|W1)$")
    rows: list[MGXClosedOhlcRowPayload] = Field(min_length=1, max_length=500)

    model_config = ConfigDict(extra="forbid")


class MGXNewsArticlePayload(BaseModel):
    article_id: str = Field(min_length=1, max_length=200)
    url: str = Field(min_length=8, max_length=1000)
    title: str = Field(min_length=1, max_length=500)
    summary: str = Field(default="", max_length=4000)
    currencies: list[str] = Field(min_length=1, max_length=20)
    published_at_utc: str = Field(min_length=20, max_length=40)
    impact: str = Field(pattern="^(high|medium|low)$")
    source_id: str = Field(min_length=1, max_length=200)

    @field_validator("url")
    @classmethod
    def validate_credential_free_https_url(cls, value: str) -> str:
        try:
            parsed = urlsplit(value)
            _ = parsed.port  # Reject malformed and out-of-range ports.
            valid = (
                parsed.scheme == "https"
                and bool(parsed.hostname)
                and parsed.username is None
                and parsed.password is None
            )
        except ValueError:
            valid = False
        if not valid:
            raise ValueError("url_must_be_credential_free_https_with_host")
        return value

    @field_validator("currencies", mode="before")
    @classmethod
    def validate_currency_codes(cls, value: Any) -> Any:
        if not isinstance(value, list) or not value:
            raise ValueError("currencies_must_be_nonempty_list")
        if any(not isinstance(item, str) or not item.strip() for item in value):
            raise ValueError("currencies_must_contain_nonempty_text_codes")
        normalized = [item.strip().upper() for item in value]
        if (len(normalized) != len(set(normalized))
                or any(not item.isascii() or not item.isalnum()
                       or not 2 <= len(item) <= 12 for item in normalized)):
            raise ValueError("currencies_must_be_unique_2_to_12_character_codes")
        return normalized

    model_config = ConfigDict(extra="forbid")


class MGXNewsSnapshotPayload(BaseModel):
    news_dataset_id: str = Field(min_length=1, max_length=200)
    articles: list[MGXNewsArticlePayload] = Field(min_length=1, max_length=200)

    model_config = ConfigDict(extra="forbid")


class MGXResearchRunPayload(BaseModel):
    request_id: str = Field(min_length=1, max_length=128)
    instrument_id: str = Field(min_length=1, max_length=64)
    hall_id: str = Field(min_length=1, max_length=64)
    as_of_utc: str = Field(min_length=20, max_length=40)
    market_snapshot: MGXClosedOhlcSnapshotPayload | None = None
    news_snapshot: MGXNewsSnapshotPayload | None = None

    # Never silently discard caller-supplied snapshot fields; until a typed,
    # provenance-checked snapshot schema exists, unknown inputs are rejected.
    model_config = ConfigDict(extra="forbid")


class MGXSpecialistOutputPayload(BaseModel):
    agent_id: str = Field(min_length=1, max_length=80)
    schema_version: str = Field(min_length=1, max_length=40)
    scope: str = Field(min_length=1, max_length=128)
    as_of: str = Field(min_length=20, max_length=40)
    source_ids: list[str] = Field(min_length=1, max_length=50)
    data_quality: str = Field(pattern="^(valid|degraded|invalid|unknown)$")
    confidence: float = Field(ge=0, le=1)
    stance: str = Field(pattern="^(bullish|bearish|neutral|unavailable)$")
    rationale: str = Field(min_length=1, max_length=2000)
    invalidations: list[str] = Field(default_factory=list, max_length=50)
    limitations: list[str] = Field(default_factory=list, max_length=50)

    @field_validator("confidence", mode="before")
    @classmethod
    def validate_finite_numeric_confidence(cls, value: Any) -> float:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("confidence_must_be_numeric_not_boolean")
        if not isfinite(float(value)):
            raise ValueError("confidence_must_be_finite")
        return float(value)

    model_config = ConfigDict(extra="forbid")


class MGXSpecialistCouncilPayload(BaseModel):
    request_id: str = Field(min_length=1, max_length=128)
    expected_scope: str = Field(min_length=1, max_length=128)
    as_of_utc: str = Field(min_length=20, max_length=40)
    max_age_seconds: int = Field(default=900, ge=1, le=3600)
    outputs: list[MGXSpecialistOutputPayload] = Field(min_length=1, max_length=10)

    @field_validator("max_age_seconds", mode="before")
    @classmethod
    def validate_strict_max_age(cls, value: Any) -> int:
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError("max_age_seconds_must_be_integer_not_boolean")
        return value

    model_config = ConfigDict(extra="forbid")


class LoginPayload(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=1, max_length=256)

class CreateUserPayload(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=14, max_length=256)
    role: str

class BrokerServerPayload(BaseModel):
    broker_name: str = Field(min_length=1, max_length=100)
    platform: str = Field(default="mt5", pattern="^(mt4|mt5)$")
    environment: str = Field(pattern="^(demo|live)$")
    server_name: str = Field(min_length=1, max_length=160)


class RiskPositionPayload(BaseModel):
    market: str = Field(min_length=1, max_length=40)
    instrument: str = Field(min_length=1, max_length=40)
    side: str = Field(pattern="^(long|short)$")
    notional_usd: float = Field(gt=0, le=1000000000000)
    stop_risk_usd: float = Field(ge=0, le=1000000000000)
    margin_usd: float = Field(ge=0, le=1000000000000)
    liquidity_usd_1pct: float = Field(gt=0, le=1000000000000)
    spread_bps: float = Field(ge=0, le=1000000)
    data_valid: bool = True


class RiskTradePayload(BaseModel):
    market: str = Field(min_length=1, max_length=40)
    instrument: str = Field(min_length=1, max_length=40)
    side: str = Field(pattern="^(long|short)$")
    notional_usd: float = Field(gt=0, le=1000000000000)
    stop_risk_usd: float = Field(ge=0, le=1000000000000)
    margin_usd: float = Field(ge=0, le=1000000000000)
    liquidity_usd_1pct: float = Field(gt=0, le=1000000000000)
    spread_bps: float = Field(ge=0, le=1000000)
    stop_loss_present: bool = True
    market_data_valid: bool = True


class PortfolioRiskPreviewPayload(BaseModel):
    equity_usd: float = Field(gt=0, le=1000000000000000)
    positions: list[RiskPositionPayload] = Field(default_factory=list, max_length=500)
    proposed_order: RiskTradePayload
    market_data_valid: bool = True

class MGXSourcePayload(BaseModel):
    source_id: str = Field(min_length=1, max_length=200)
    provider_name: str = Field(min_length=1, max_length=200)
    source_type: str = Field(min_length=1, max_length=80)
    official_url: str = Field(min_length=1, max_length=1000)
    data_categories: list[str] = Field(min_length=1, max_length=30)
    terms_reference: str = Field(min_length=1, max_length=1000)
    cost_class: str = Field(pattern="^(FREE|PAID|UNKNOWN)$")
    rate_limit_reference: str = Field(min_length=1, max_length=300)
    coverage: list[str] = Field(min_length=1, max_length=100)
    auth_method: str = Field(min_length=1, max_length=80)
    update_cadence_seconds: int = Field(gt=0, le=31536000)
    status: str = Field(default="REGISTERED_UNVERIFIED", pattern="^(REGISTERED_UNVERIFIED|REVIEWED|DISABLED)$")
    reviewed_at_utc: str | None = Field(default=None, max_length=40)
    expected_revision: int = Field(default=0, ge=0)
    event_id: str = Field(min_length=1, max_length=200)
    recorded_at_utc: str = Field(min_length=1, max_length=40)
    idempotency_key: str = Field(min_length=1, max_length=200)


class MGXSourceObservationPayload(BaseModel):
    outcome: str = Field(pattern="^(SUCCESS|FAILURE)$")
    observed_at_utc: str = Field(min_length=1, max_length=40)
    latency_ms: int | None = Field(default=None, ge=0)
    error_code: str | None = Field(default=None, max_length=80)
    event_id: str = Field(min_length=1, max_length=200)
    recorded_at_utc: str = Field(min_length=1, max_length=40)
    idempotency_key: str = Field(min_length=1, max_length=200)


class MGXProviderRequestPayload(BaseModel):
    request_id: str = Field(min_length=1, max_length=128)
    symbol: str = Field(min_length=1, max_length=64)
    asset_class: str = Field(min_length=1, max_length=40)
    category: str = Field(min_length=1, max_length=80)
    market_scope: str = Field(min_length=1, max_length=128)
    as_of_utc: str = Field(min_length=1, max_length=40)
    max_age_seconds: int = Field(ge=0, le=31536000)


class MGXProviderRecordPayload(BaseModel):
    record_id: str = Field(min_length=1, max_length=200)
    source_id: str = Field(min_length=1, max_length=200)
    source_version: str = Field(min_length=1, max_length=128)
    symbol: str = Field(min_length=1, max_length=64)
    asset_class: str = Field(min_length=1, max_length=40)
    category: str = Field(min_length=1, max_length=80)
    event_time_utc: str = Field(min_length=1, max_length=40)
    receive_time_utc: str = Field(min_length=1, max_length=40)
    processing_time_utc: str = Field(min_length=1, max_length=40)
    timezone_name: str = Field(min_length=1, max_length=80)
    value: Any
    unit: str = Field(min_length=1, max_length=80)
    quality_status: str = Field(pattern="^(VALID|VALID_WITH_WARNING)$")
    confidence_metadata: dict[str, Any] = Field(default_factory=dict)
    version: str = Field(min_length=1, max_length=80)
    market_scope: str = Field(min_length=1, max_length=128)
    rights_basis: str = Field(min_length=1, max_length=128)


class MGXProviderBatchPayload(BaseModel):
    request: MGXProviderRequestPayload
    request_id: str = Field(min_length=1, max_length=128)
    source_id: str = Field(min_length=1, max_length=200)
    source_revision: int = Field(ge=1)
    adapter_id: str = Field(min_length=1, max_length=128)
    adapter_version: str = Field(min_length=1, max_length=80)
    source_version: str = Field(min_length=1, max_length=128)
    rights_basis: str = Field(min_length=1, max_length=128)
    received_at_utc: str = Field(min_length=1, max_length=40)
    complete: bool
    records: list[MGXProviderRecordPayload] = Field(min_length=1, max_length=10000)
    recorded_at_utc: str = Field(min_length=1, max_length=40)


class MGXServiceOutputPayload(BaseModel):
    service: str = Field(min_length=1, max_length=40)
    event_id: str = Field(min_length=1, max_length=200)
    subject_id: str = Field(min_length=1, max_length=200)
    recorded_at_utc: str = Field(min_length=1, max_length=40)
    idempotency_key: str = Field(min_length=1, max_length=200)
    result: dict = Field(min_length=1)

class MGXOmniBrainPlanPayload(BaseModel):
    run_id: str = Field(min_length=1, max_length=150)
    recorded_at_utc: str = Field(min_length=1, max_length=40)
    envelope: dict = Field(min_length=1)
    requested_desk_ids: list[str] = Field(default_factory=list, max_length=24)


class MGXOmniBrainDeskOutputPayload(BaseModel):
    run_id: str = Field(min_length=1, max_length=150)
    desk_id: str = Field(pattern="^C(0[1-9]|1[0-9]|2[0-4])$")
    output_id: str = Field(min_length=1, max_length=150)
    recorded_at_utc: str = Field(min_length=1, max_length=40)
    evidence_ids: list[str] = Field(min_length=1, max_length=100)
    result: dict = Field(min_length=1)
    limitations: list[str] = Field(min_length=1, max_length=50)


class MGXOmniBrainTaskStatusPayload(BaseModel):
    transition_id: str = Field(min_length=1, max_length=150)
    status: str = Field(pattern="^(IN_PROGRESS|BLOCKED|COMPLETED)$")
    recorded_at_utc: str = Field(min_length=1, max_length=40)
    note: str = Field(min_length=1, max_length=500)


class MGXOmniBrainForecastPayload(BaseModel):
    forecast_id: str = Field(min_length=1, max_length=150)
    subject_id: str = Field(min_length=1, max_length=200)
    recorded_at_utc: str = Field(min_length=1, max_length=40)
    horizon: str = Field(min_length=1, max_length=80)
    event_definition: str = Field(min_length=1, max_length=500)
    probability: float = Field(ge=0, le=1)
    baseline_probability: float = Field(ge=0, le=1)
    source_ids: list[str] = Field(min_length=1, max_length=50)
    dataset_hash: str = Field(min_length=64, max_length=71)


class MGXOmniBrainResolutionPayload(BaseModel):
    outcome: int = Field(ge=0, le=1)
    actor_reason: str = Field(min_length=1, max_length=300)
    recorded_at_utc: str = Field(min_length=1, max_length=40)
    resolution_source_ids: list[str] = Field(min_length=1, max_length=50)

class FTMOAccountPayload(BaseModel):
    label: str = Field(min_length=1, max_length=80)
    account_number: str | None = Field(default=None, max_length=80)
    product: str
    phase: str
    account_type: str
    platform: str = "mt5"
    initial_capital: float = Field(gt=0, le=100000000)
    currency: str = "USD"

def current_session(request: Request):
    session = auth.get_session(request.cookies.get("forex_session"))
    if not session:
        raise HTTPException(status_code=401, detail=translate("Authentication required.", request.headers.get("x-ui-language")))
    return session

def require_role(request: Request, *roles: str):
    user, csrf = current_session(request)
    if user["role"] not in roles:
        raise HTTPException(status_code=403, detail=translate("Insufficient role permissions.", request.headers.get("x-ui-language")))
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        supplied = request.headers.get("x-csrf-token", "")
        if not supplied or not secrets_compare(supplied, csrf):
            raise HTTPException(status_code=403, detail=translate("Invalid CSRF token.", request.headers.get("x-ui-language")))
    return user

def secrets_compare(left: str, right: str) -> bool:
    import hmac
    return hmac.compare_digest(left, right)

# Process-local latch. It starts active on every restart; execution remains disabled.
_emergency_stop_active = True

# Shared ERP risk ledger: all ERP risk APIs use this same durable store.
ERP_LEDGER = PersistentRiskLedger(default_ledger_path())
app.include_router(build_erp_router(require_role, ERP_LEDGER))

# Local Phase 3 journal. No remote database or hosted dependency is created.
MGX_JOURNAL_PATH = os.getenv(
    "MGX_JOURNAL_PATH", str(Path.home() / ".mgx" / "phase3.sqlite3")
)
# Creating a missing journal is an explicit bootstrap action. Production startup
# never recreates missing durable state; operators must restore it or explicitly
# opt into a brand-new empty store during controlled provisioning.
_mgx_path = Path(MGX_JOURNAL_PATH).expanduser()
if os.getenv("MGX_BOOTSTRAP_EMPTY_STORE", "").strip().lower() == "true" and not _mgx_path.exists():
    MGX_STORE = MGXIntegratedStore.create_new(_mgx_path)
else:
    MGX_STORE = MGXIntegratedStore(_mgx_path)
MGX_JOURNAL = MGX_STORE.phase3


@app.get("/api/mgx/live-report")
def mgx_live_report(request: Request, max_age_seconds: int = 30):
    """Return a local MT5 quote snapshot; no remote provider or execution."""
    require_role(request, "admin", "trader", "analyst", "viewer")
    try:
        return build_live_market_report(
            MGX_JOURNAL,
            now_utc=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            max_age_seconds=max_age_seconds,
        )
    except (ValueError, Phase3StoreError) as exc:
        raise HTTPException(
            status_code=503,
            detail="Local market report unavailable; verify journal integrity and collector ingestion.",
        ) from exc


def _append_mgx_event_once(*, event_id: str, event_type: str, subject_id: str,
                          actor_ref: str, payload: dict[str, Any],
                          request_digest: str | None = None):
    """Append one immutable result event; identical request retries reuse its first result."""
    journal = MGX_STORE.phase3

    def matching(existing):
        if (existing is None or existing.event_type != event_type
                or existing.subject_id != subject_id or existing.actor_ref != actor_ref):
            return False
        if request_digest is not None:
            return existing.payload.get("request_digest") == request_digest
        return existing.payload == payload

    existing = journal.get_event(event_id)
    if existing is not None:
        if matching(existing):
            return existing
        raise IdempotencyConflict("MGX event identity was reused with different result data")

    try:
        return journal.append(
            event_id=event_id,
            event_type=event_type,
            subject_id=subject_id,
            actor_ref=actor_ref,
            recorded_at_utc=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            idempotency_key=event_id,
            payload=payload,
        )
    except IdempotencyConflict:
        # A concurrent identical request may win between get_event and append.
        existing = journal.get_event(event_id)
        if matching(existing):
            return existing
        raise


@app.get("/api/mgx/core/status")
def mgx_core_status(request: Request):
    """Expose the canonical local research registry; this endpoint never runs trades."""
    require_role(request, "admin", "trader", "analyst", "viewer")
    return {
        "core_loaded": True,
        "capability_ids": list(MGX_CORE.capability_ids),
        "capability_count": len(MGX_CORE.capability_ids),
        "research_inputs_required": True,
        "execution_allowed": False,
        "command": None,
    }


@app.get("/api/mgx/sources/status")
def mgx_source_registry_status(request: Request):
    """Expose candidate source metadata; this endpoint performs no network access."""
    require_role(request, "admin", "trader", "analyst", "viewer")
    return {
        "collection_enabled": False,
        "network_requests_enabled": False,
        "sources": [
            {
                "source_id": source.source_id,
                "name": source.name,
                "base_url": source.base_url,
                "categories": list(source.categories),
                "access_method": source.access_method,
                "status": source.status,
                "terms_reviewed": source.terms_reviewed,
                "connectivity_verified": source.connectivity_verified,
                "verification_evidence_id": source.verification_evidence_id,
                "last_verified_at_utc": source.last_verified_at_utc,
                "notes": source.notes,
            }
            for source in CANDIDATE_SOURCES
        ],
        "status_summary": source_status_summary(CANDIDATE_SOURCES),
    }


@app.post("/api/mgx/research/run")
def mgx_research_run(payload: MGXResearchRunPayload, request: Request):
    """Run the canonical research core against explicitly supplied local snapshots only.

    This API intentionally accepts no broker command or order fields. Missing
    capability snapshots are reported as failed evidence and produce NO_TRADE.
    """
    actor = require_role(request, "admin", "trader", "analyst")
    try:
        as_of = datetime.fromisoformat(payload.as_of_utc.replace("Z", "+00:00"))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="research_as_of_must_be_iso8601") from exc
    if as_of.tzinfo is None or as_of.utcoffset() is None:
        raise HTTPException(status_code=400, detail="research_as_of_must_include_timezone")
    normalized_as_of = as_of.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    market_context = None
    accepted_bar_count = 0
    persisted_snapshot_event = None
    if payload.market_snapshot is not None or payload.news_snapshot is not None:
        from mgx.capability_adapters import MarketResearchContext
        closed_bars = ()
        market_source_id = "not-supplied"
        market_dataset_id = "not-supplied"
        expected_interval_seconds = None
        market_data_max_age_seconds = 180.0
        if payload.market_snapshot is not None:
            snapshot = payload.market_snapshot
            if snapshot.symbol != payload.instrument_id:
                raise HTTPException(status_code=400, detail="mt5_snapshot_instrument_mismatch")
            from mgx.data_pipeline.mt5_closed_ohlc import parse_mt5_closed_ohlc_v2
            interval_seconds = {"M5": 300, "M15": 900, "M30": 1800,
                                "H1": 3600, "H4": 14400, "D1": 86400,
                                "W1": 604800}
            try:
                closed_bars = parse_mt5_closed_ohlc_v2(
                    [row.model_dump() for row in snapshot.rows],
                    expected_symbol=snapshot.symbol,
                    expected_timeframe=snapshot.timeframe,
                    as_of_utc=normalized_as_of,
                )
            except (TypeError, ValueError) as exc:
                raise HTTPException(status_code=400, detail="mt5_closed_ohlc_snapshot_invalid") from exc
            market_source_id = snapshot.market_source_id
            market_dataset_id = snapshot.market_dataset_id
            expected_interval_seconds = interval_seconds[snapshot.timeframe]
            market_data_max_age_seconds = float(expected_interval_seconds * 2)
            accepted_bar_count = len(closed_bars)

        news_articles = []
        news_dataset_id = "not-supplied"
        if payload.news_snapshot is not None:
            news_dataset_id = payload.news_snapshot.news_dataset_id
            for index, article in enumerate(payload.news_snapshot.articles):
                try:
                    published = datetime.fromisoformat(
                        article.published_at_utc.replace("Z", "+00:00")
                    )
                except ValueError as exc:
                    raise HTTPException(
                        status_code=400, detail=f"news_article_{index}_published_at_invalid"
                    ) from exc
                if published.tzinfo is None or published.utcoffset() is None:
                    raise HTTPException(
                        status_code=400, detail=f"news_article_{index}_published_at_timezone_required"
                    )
                news_articles.append({
                    "id": article.article_id,
                    "url": article.url,
                    "title": article.title,
                    "summary": article.summary,
                    "currencies": article.currencies,
                    "published_at": published.astimezone(timezone.utc).isoformat(),
                    "impact": article.impact,
                    "source": article.source_id,
                })

        market_context = MarketResearchContext(
            market_source_id=market_source_id,
            market_dataset_id=market_dataset_id,
            closed_bars=closed_bars,
            news_dataset_id=news_dataset_id,
            news_articles=tuple(news_articles),
            market_data_max_age_seconds=market_data_max_age_seconds,
            expected_interval_seconds=expected_interval_seconds,
        )
        event_id = f"mgx-research-inputs:{payload.request_id}"
        try:
            persisted_snapshot_event = MGX_STORE.phase3.append(
                event_id=event_id,
                event_type="research_artifact",
                subject_id=payload.instrument_id,
                actor_ref=f"local-user:{actor['id']}",
                recorded_at_utc=normalized_as_of,
                idempotency_key=event_id,
                payload={
                    "artifact_kind": "mgx_research_input_snapshot_v1",
                    "trust_status": "OPERATOR_SUPPLIED_UNAUTHENTICATED",
                    "as_of_utc": normalized_as_of,
                    "market_snapshot": (
                        {
                            "market_source_id": payload.market_snapshot.market_source_id,
                            "market_dataset_id": payload.market_snapshot.market_dataset_id,
                            "symbol": payload.market_snapshot.symbol,
                            "timeframe": payload.market_snapshot.timeframe,
                            "raw_rows": [row.model_dump() for row in payload.market_snapshot.rows],
                            "normalized_closed_bars": list(closed_bars),
                        } if payload.market_snapshot is not None else None
                    ),
                    "news_snapshot": (
                        {
                            "news_dataset_id": payload.news_snapshot.news_dataset_id,
                            "articles": [article.model_dump() for article in payload.news_snapshot.articles],
                        } if payload.news_snapshot is not None else None
                    ),
                },
            )
        except IdempotencyConflict as exc:
            raise HTTPException(status_code=409, detail="mgx_research_request_id_reused_with_different_inputs") from exc
        except Phase3StoreError as exc:
            raise HTTPException(status_code=503, detail="mgx_research_snapshot_persistence_failed") from exc

    research_request = ResearchRequest(
        request_id=payload.request_id,
        instrument_id=payload.instrument_id,
        hall_id=payload.hall_id,
        as_of_utc=normalized_as_of,
        market_context=market_context,
    )
    result = MGX_CORE.run_research(research_request)
    mieds_result = result.mieds_result
    result_event_payload = {
        "artifact_kind": "mgx_canonical_research_result_v1",
        "instrument_id": payload.instrument_id,
        "hall_id": payload.hall_id,
        "as_of_utc": normalized_as_of,
        "canonical_state": result.canonical_state.value,
        "dossier": {
            "status": result.dossier.status.value,
            "disposition": result.dossier.disposition,
            "packet_count": result.dossier.packet_count,
            "departments_covered": list(result.dossier.departments_covered),
            "stances": list(result.dossier.stances),
            "evidence_ids": list(result.dossier.evidence_ids),
            "source_ids": list(result.dossier.source_ids),
            "unresolved_limitations": list(result.dossier.unresolved_limitations),
            "governance_flags": list(result.dossier.governance_flags),
        },
        "workflow": {
            "status": result.workflow.status.value,
            "reason": result.workflow.reason,
        },
        "failed_capabilities": list(result.failed_capabilities),
        "mieds": ({
            "status": mieds_result.status,
            "reason": mieds_result.reason,
            "context_digest": mieds_result.context_digest,
            "candidate_ids": list(mieds_result.candidate_ids),
        } if mieds_result is not None else None),
        "input_snapshot_event_id": (
            persisted_snapshot_event.event_id if persisted_snapshot_event is not None else None
        ),
        "execution_allowed": False,
        "command": None,
    }
    result_event_id = f"mgx-research-result:{payload.request_id}"
    try:
        result_event = _append_mgx_event_once(
            event_id=result_event_id,
            event_type="analysis_run",
            subject_id=payload.instrument_id,
            actor_ref=f"local-user:{actor['id']}",
            payload=result_event_payload,
        )
    except IdempotencyConflict as exc:
        raise HTTPException(status_code=409, detail="mgx_research_request_id_reused_with_different_result") from exc
    except Phase3StoreError as exc:
        raise HTTPException(status_code=503, detail="mgx_research_result_persistence_failed") from exc

    return {
        "request_id": result.request_id,
        "market_snapshot_ingestion": (
            "VALIDATED_OPERATOR_SUPPLIED_UNAUTHENTICATED"
            if payload.market_snapshot is not None else "NOT_SUPPLIED"
        ),
        "news_snapshot_ingestion": (
            "STRUCTURED_OPERATOR_SUPPLIED_UNAUTHENTICATED"
            if payload.news_snapshot is not None else "NOT_SUPPLIED"
        ),
        "accepted_closed_bar_count": accepted_bar_count,
        "snapshot_event_sequence": (
            persisted_snapshot_event.sequence if persisted_snapshot_event is not None else None
        ),
        "snapshot_event_hash": (
            persisted_snapshot_event.event_hash if persisted_snapshot_event is not None else None
        ),
        "result_event_sequence": result_event.sequence,
        "result_event_hash": result_event.event_hash,
        "canonical_state": result.canonical_state.value,
        "dossier_status": result.dossier.status.value,
        "workflow_status": result.workflow.status.value,
        "failed_capabilities": list(result.failed_capabilities),
        "execution_allowed": False,
        "command": None,
    }


@app.post("/api/mgx/agents/council/assess")
def mgx_assess_specialist_council(payload: MGXSpecialistCouncilPayload, request: Request):
    """Validate five specialist reports via the canonical MGX Core; research only."""
    actor = require_role(request, "admin", "trader", "analyst")
    try:
        as_of = datetime.fromisoformat(payload.as_of_utc.replace("Z", "+00:00"))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="council_as_of_must_be_iso8601") from exc
    if as_of.tzinfo is None or as_of.utcoffset() is None:
        raise HTTPException(status_code=400, detail="council_as_of_must_include_timezone")

    normalized_outputs = []
    for output in payload.outputs:
        item = output.model_dump()
        try:
            item_as_of = datetime.fromisoformat(item["as_of"].replace("Z", "+00:00"))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="council_agent_as_of_must_be_iso8601") from exc
        if item_as_of.tzinfo is None or item_as_of.utcoffset() is None:
            raise HTTPException(status_code=400, detail="council_agent_as_of_must_include_timezone")
        item["as_of"] = item_as_of
        normalized_outputs.append(item)

    try:
        assessment = MGX_CORE.assess_specialist_council(
            normalized_outputs,
            expected_scope=payload.expected_scope,
            as_of=as_of,
            max_age_seconds=payload.max_age_seconds,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    council_request_identity = {
        "request_id": payload.request_id,
        "expected_scope": payload.expected_scope,
        "as_of_utc": as_of.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
        "max_age_seconds": payload.max_age_seconds,
        "outputs": [output.model_dump() for output in payload.outputs],
    }
    council_request_digest = hashlib.sha256(json.dumps(
        council_request_identity, sort_keys=True, separators=(",", ":"),
        ensure_ascii=False, default=str,
    ).encode("utf-8")).hexdigest()
    council_event_payload = {
        "artifact_kind": "mgx_specialist_council_assessment_v1",
        "request_digest": council_request_digest,
        "expected_scope": payload.expected_scope,
        "as_of_utc": as_of.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
        "status": assessment.status,
        "disposition": assessment.disposition,
        "provenance_status": assessment.provenance_status,
        "specialist_ids": list(assessment.specialist_ids),
        "unresolved_flags": list(assessment.unresolved_flags),
        "outputs": [item.to_dict() for item in assessment.outputs],
        "execution_allowed": False,
        "command": None,
    }
    council_event_id = f"mgx-specialist-council:{payload.request_id}"
    try:
        council_event = _append_mgx_event_once(
            event_id=council_event_id,
            event_type="decision_review",
            subject_id=payload.expected_scope,
            actor_ref=f"local-user:{actor['id']}",
            payload=council_event_payload,
            request_digest=council_request_digest,
        )
    except IdempotencyConflict as exc:
        raise HTTPException(status_code=409, detail="mgx_council_request_id_reused_with_different_result") from exc
    except Phase3StoreError as exc:
        raise HTTPException(status_code=503, detail="mgx_council_result_persistence_failed") from exc

    return {
        "request_id": payload.request_id,
        "event_sequence": council_event.sequence,
        "event_hash": council_event.event_hash,
        "status": assessment.status,
        "disposition": assessment.disposition,
        "provenance_status": assessment.provenance_status,
        "specialist_ids": list(assessment.specialist_ids),
        "unresolved_flags": list(assessment.unresolved_flags),
        "outputs": [item.to_dict() for item in assessment.outputs],
        "execution_allowed": False,
        "command": None,
    }


@app.get("/api/mgx/integrity")
def mgx_integrity(request: Request):
    require_role(request, "admin", "trader", "analyst", "viewer")
    try:
        valid = MGX_STORE.verify()
    except (IntegratedStoreError, SourceHealthError, Phase3StoreError) as exc:
        raise HTTPException(status_code=503, detail="MGX journal integrity verification failed.") from exc
    return {
        "integrity_valid": valid,
        "phase3_event_count": MGX_STORE.phase3.count,
        "source_event_count": MGX_STORE.sources.event_count,
        "execution_allowed": False,
    }


@app.get("/api/mgx/sources")
def mgx_sources(request: Request):
    require_role(request, "admin", "trader", "analyst", "viewer")
    try:
        rows = MGX_STORE.sources.snapshot()
    except SourceHealthError as exc:
        raise HTTPException(status_code=503, detail="MGX source registry is unavailable or invalid.") from exc
    return {
        "sources": [
            {
                "revision": revision, "source_id": source.source_id,
                "provider_name": source.provider_name, "source_type": source.source_type,
                "official_url": source.official_url,
                "data_categories": list(source.data_categories),
                "terms_reference": source.terms_reference,
                "cost_class": source.cost_class.value,
                "rate_limit_reference": source.rate_limit_reference,
                "coverage": list(source.coverage), "auth_method": source.auth_method,
                "update_cadence_seconds": source.update_cadence_seconds,
                "status": source.status.value,
                "reviewed_at_utc": source.reviewed_at_utc,
            }
            for revision, source in rows
        ],
        "connected_provider_count": 0,
        "live_data_available": False,
    }


@app.get("/api/mgx/source-health")
def mgx_source_health(request: Request, as_of_utc: str):
    require_role(request, "admin", "trader", "analyst", "viewer")
    try:
        registry, states = MGX_STORE.gfimac_snapshot(as_of_utc=as_of_utc)
        # Build the response exclusively from the same verified snapshot;
        # do not issue per-source reads that could race a concurrent revision.
        details = {
            source.source_id: {"state": states[source.source_id]}
            for source in registry.snapshot()
        }
    except (SourceHealthError, GFIMACError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="Invalid as-of timestamp or source registry state.") from exc
    return {
        "as_of_utc": as_of_utc, "health": details,
        "health_states": states, "provider_checks_are_automatic": False,
    }


@app.post("/api/mgx/sources")
def mgx_register_source(payload: MGXSourcePayload, request: Request):
    actor = require_role(request, "admin")
    try:
        source = SourceContract(
            source_id=payload.source_id, provider_name=payload.provider_name,
            source_type=payload.source_type, official_url=payload.official_url,
            data_categories=tuple(payload.data_categories),
            terms_reference=payload.terms_reference,
            cost_class=CostClass(payload.cost_class),
            rate_limit_reference=payload.rate_limit_reference,
            coverage=tuple(payload.coverage), auth_method=payload.auth_method,
            update_cadence_seconds=payload.update_cadence_seconds,
            status=SourceStatus(payload.status),
            reviewed_at_utc=payload.reviewed_at_utc,
        )
        source.validate()
        revision = MGX_STORE.sources.register(
            source, expected_revision=payload.expected_revision,
            event_id=payload.event_id, actor_ref=f"local-user:{actor['id']}",
            recorded_at_utc=payload.recorded_at_utc,
            idempotency_key=payload.idempotency_key,
        )
    except (SourceHealthError, GFIMACError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "ok": True, "source_id": source.source_id, "revision": revision,
        "provider_connected": False, "execution_allowed": False,
    }


@app.post("/api/mgx/sources/{source_id}/observations")
def mgx_record_source_observation(
    source_id: str, payload: MGXSourceObservationPayload, request: Request
):
    actor = require_role(request, "admin")
    try:
        MGX_STORE.sources.observe(
            source_id=source_id, outcome=ObservationOutcome(payload.outcome),
            observed_at_utc=payload.observed_at_utc,
            latency_ms=payload.latency_ms, error_code=payload.error_code,
            event_id=payload.event_id, actor_ref=f"local-user:{actor['id']}",
            recorded_at_utc=payload.recorded_at_utc,
            idempotency_key=payload.idempotency_key,
        )
    except (SourceHealthError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "ok": True, "source_id": source_id,
        "observation_recorded": True,
        "provider_checked_by_server": False,
        "execution_allowed": False,
    }


@app.get("/api/mgx/sources/{source_id}/history")
def mgx_source_history(source_id: str, request: Request):
    require_role(request, "admin", "trader", "analyst", "viewer")
    try:
        history = MGX_STORE.sources.history(source_id)
    except SourceHealthError as exc:
        raise HTTPException(status_code=404, detail="Source not found or registry invalid.") from exc
    return {
        "source_id": source_id,
        "revisions": [
            {"revision": revision, "provider_name": source.provider_name,
             "official_url": source.official_url, "status": source.status.value,
             "reviewed_at_utc": source.reviewed_at_utc}
            for revision, source in history
        ],
    }


@app.post("/api/mgx/provider-batches")
def mgx_ingest_provider_batch(payload: MGXProviderBatchPayload, request: Request):
    actor = require_role(request, "admin")
    try:
        provider_request = ProviderRequest(**payload.request.model_dump())
        records = tuple(
            DataRecord(
                **{
                    **item.model_dump(),
                    "quality_status": DataStatus(item.quality_status),
                }
            )
            for item in payload.records
        )
        batch = ProviderBatch(
            request_id=payload.request_id, source_id=payload.source_id,
            source_revision=payload.source_revision, adapter_id=payload.adapter_id,
            adapter_version=payload.adapter_version, source_version=payload.source_version,
            rights_basis=payload.rights_basis, received_at_utc=payload.received_at_utc,
            complete=payload.complete, records=records,
        )
        result = MGX_STORE.ingest_provider_batch(
            batch, request=provider_request,
            actor_ref=f"local-user:{actor['id']}",
            recorded_at_utc=payload.recorded_at_utc,
        )
    except IdempotencyConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (ProviderAdapterError, IntegratedStoreError, GFIMACError,
            Phase3StoreError, SourceHealthError, ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "ok": result.persisted,
        "disposition": result.validation.disposition,
        "accepted_record_ids": list(result.validation.accepted_record_ids),
        "rejected_records": [
            {"record_id": record_id, "reason": reason}
            for record_id, reason in result.validation.rejected_records
        ],
        "persisted": result.persisted,
        "event_sequence": result.event.sequence if result.event else None,
        "source_health_observation_created": False,
        "provider_connected": False,
        "execution_allowed": False,
    }


@app.get("/api/mgx/provider-batches")
def mgx_list_provider_batches(
    request: Request, after_sequence: int = 0, limit: int = 100,
):
    require_role(request, "admin", "trader", "analyst", "viewer")
    try:
        events, next_after_sequence, has_more = MGX_STORE.list_provider_batches_page(
            after_sequence=after_sequence, limit=limit,
        )
    except (IntegratedStoreError, Phase3StoreError) as exc:
        raise HTTPException(status_code=503, detail="Provider batch journal unavailable.") from exc
    return {
        "batches": [
            {
                "sequence": event.sequence, "event_id": event.event_id,
                "request_id": event.subject_id,
                "source_id": event.payload.get("source_id"),
                "source_revision": event.payload.get("source_revision"),
                "adapter_id": event.payload.get("adapter_id"),
                "adapter_version": event.payload.get("adapter_version"),
                "received_at_utc": event.payload.get("received_at_utc"),
                "record_count": len(event.payload.get("records", [])),
                "disposition": event.payload.get("validation", {}).get("disposition"),
                "event_hash": event.event_hash,
            }
            for event in events
        ],
        "next_after_sequence": next_after_sequence,
        "has_more": has_more,
        "live_data_available": False,
        "execution_allowed": False,
    }


@app.get("/api/mgx/research-gate-decisions")
def mgx_list_research_gate_decisions(
    request: Request, after_sequence: int = 0, limit: int = 100,
):
    require_role(request, "admin", "trader", "analyst", "viewer")
    try:
        events, next_after_sequence, has_more = MGX_STORE.list_research_gate_decisions_page(
            after_sequence=after_sequence, limit=limit,
        )
        decisions = []
        for event in events:
            payload = event.payload
            rows = payload.get("evaluations")
            if (payload.get("schema_version") != "MGX_RESEARCH_GATE_DECISION_V1"
                    or not isinstance(rows, list)):
                raise IntegratedStoreError("research_gate_decision_payload_invalid")
            if (payload.get("human_approval_required") is not True
                    or payload.get("execution_allowed") is not False):
                raise IntegratedStoreError("research_gate_authority_flags_invalid")
            summaries = []
            for row in rows:
                if not isinstance(row, dict):
                    raise IntegratedStoreError("research_gate_decision_item_invalid")
                if (row.get("human_approval_required") is not True
                        or row.get("execution_allowed") is not False):
                    raise IntegratedStoreError("research_gate_authority_flags_invalid")
                strategy = row.get("strategy_validation")
                council = row.get("pre_trade_council")
                account = row.get("account_risk")
                for name, value in (("strategy_validation", strategy),
                                    ("pre_trade_council", council),
                                    ("account_risk", account)):
                    if value is not None and not isinstance(value, dict):
                        raise IntegratedStoreError(f"research_gate_{name}_invalid")
                summaries.append({
                    "opportunity_id": row.get("opportunity_id"),
                    "scan_disposition": row.get("scan_disposition"),
                    "research_disposition": row.get("research_disposition"),
                    "reasons": row.get("reasons", []),
                    "strategy_validation_hash": (
                        strategy.get("report_hash") if strategy else None
                    ),
                    "strategy_id": strategy.get("strategy_id") if strategy else None,
                    "pre_trade_council_hash": (
                        council.get("report_hash") if council else None
                    ),
                    "council_status": council.get("status") if council else None,
                    "account_guard_status": (
                        account.get("guard_status") if account else None
                    ),
                    "human_approval_required": True,
                    "execution_allowed": False,
                })
            ranking_reference = payload.get("ranking_reference")
            if ranking_reference is not None:
                if (not isinstance(ranking_reference, dict)
                        or set(ranking_reference) != {"event_id", "event_type", "sequence", "event_hash"}
                        or ranking_reference.get("event_type") != "analysis_run"
                        or not isinstance(ranking_reference.get("event_id"), str)
                        or isinstance(ranking_reference.get("sequence"), bool)
                        or not isinstance(ranking_reference.get("sequence"), int)
                        or not isinstance(ranking_reference.get("event_hash"), str)):
                    raise IntegratedStoreError("research_ranking_reference_invalid")
            decisions.append({
                "sequence": event.sequence,
                "event_id": event.event_id,
                "recorded_at_utc": event.recorded_at_utc,
                "event_hash": event.event_hash,
                "ranking_reference": ranking_reference,
                "evaluations": summaries,
            })
    except (IntegratedStoreError, Phase3StoreError) as exc:
        if str(exc) in {"after_sequence_must_be_nonnegative_integer", "limit_out_of_range"}:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        raise HTTPException(status_code=503, detail="Research gate audit journal unavailable or invalid.") from exc
    return {
        "decisions": decisions,
        "next_after_sequence": next_after_sequence,
        "has_more": has_more,
        "human_approval_required": True,
        "execution_allowed": False,
    }


@app.get("/api/mgx/provider-records")
def mgx_replay_provider_records(request: Request, as_of_utc: str):
    require_role(request, "admin", "trader", "analyst")
    try:
        records = MGX_STORE.load_provider_records(as_of_utc=as_of_utc)
    except (IntegratedStoreError, Phase3StoreError, SourceHealthError, GFIMACError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    rows = []
    for record in records:
        item = asdict(record)
        item["quality_status"] = record.quality_status.value
        rows.append(item)
    return {
        "as_of_utc": as_of_utc, "record_count": len(rows), "records": rows,
        "live_data_available": False, "execution_allowed": False,
    }


@app.get("/api/mgx/readiness")
def mgx_readiness(request: Request):
    require_role(request, "admin", "trader", "analyst", "viewer")
    return MGX_JOURNAL.readiness()


@app.get("/api/mgx/events")
def mgx_events(request: Request, after_sequence: int = 0, limit: int = 100):
    require_role(request, "admin", "trader", "analyst", "viewer")
    try:
        events = MGX_JOURNAL.list_events(after_sequence=after_sequence, limit=limit)
    except Phase3StoreError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "events": [
            {
                "sequence": event.sequence, "event_id": event.event_id,
                "event_type": event.event_type, "subject_id": event.subject_id,
                "actor_ref": event.actor_ref, "recorded_at_utc": event.recorded_at_utc,
                "payload": event.payload, "event_hash": event.event_hash,
            }
            for event in events
        ],
        "head_hash": MGX_JOURNAL.head_hash,
        "chain_valid": MGX_JOURNAL.verify(),
    }


@app.post("/api/mgx/service-outputs")
def mgx_record_service_output(payload: MGXServiceOutputPayload, request: Request):
    actor = require_role(request, "admin", "trader", "analyst")
    try:
        event = MGX_JOURNAL.record_service_output(
            service=payload.service, event_id=payload.event_id,
            subject_id=payload.subject_id, actor_ref=f"local-user:{actor['id']}",
            recorded_at_utc=payload.recorded_at_utc,
            idempotency_key=payload.idempotency_key, result=payload.result,
        )
    except IdempotencyConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Phase3StoreError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        if "UNIQUE constraint failed" in str(exc):
            raise HTTPException(status_code=409, detail="Duplicate MGX event identifier.") from exc
        raise
    return {
        "ok": True, "sequence": event.sequence, "event_id": event.event_id,
        "event_type": event.event_type, "event_hash": event.event_hash,
        "execution_allowed": False,
    }


@app.get("/api/mgx/omnibrain/registry")
def mgx_omnibrain_registry(request: Request):
    require_role(request, "admin", "trader", "analyst", "viewer")
    from mgx.omnibrain import COMMAND_DESKS, WORKFLOW_STAGES
    return {
        "desks": [
            {"desk_id": d.desk_id, "name": d.name, "mandate": d.mandate,
             "primary_department_id": d.primary_department_id,
             "supporting_department_ids": list(d.supporting_department_ids)}
            for d in COMMAND_DESKS
        ],
        "workflow_stages": [
            {"number": number, "stage": stage, "description": description}
            for number, stage, description in WORKFLOW_STAGES
        ],
        "agents_deployed": False, "execution_allowed": False,
    }


@app.get("/api/mgx/omnibrain/dashboard")
def mgx_omnibrain_dashboard(request: Request):
    require_role(request, "admin", "trader", "analyst", "viewer")
    try:
        return OmniBrainCoordinator(MGX_JOURNAL).dashboard_summary()
    except (Phase3StoreError, OmniBrainValidationError) as exc:
        raise HTTPException(status_code=503, detail="OMNIBRAIN journal unavailable") from exc


@app.post("/api/mgx/omnibrain/plan")
def mgx_omnibrain_plan(payload: MGXOmniBrainPlanPayload, request: Request):
    actor = require_role(request, "admin", "trader", "analyst")
    try:
        envelope = EvidenceEnvelope.from_mapping(payload.envelope)
        return OmniBrainCoordinator(MGX_JOURNAL).plan_research(
            run_id=payload.run_id, actor_ref=f"local-user:{actor['id']}",
            recorded_at_utc=payload.recorded_at_utc, envelope=envelope,
            requested_desk_ids=payload.requested_desk_ids,
        )
    except (OmniBrainValidationError, Phase3StoreError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/mgx/omnibrain/outputs")
def mgx_omnibrain_record_desk_output(payload: MGXOmniBrainDeskOutputPayload, request: Request):
    actor = require_role(request, "admin", "trader", "analyst")
    try:
        event = OmniBrainCoordinator(MGX_JOURNAL).record_desk_output(
            run_id=payload.run_id, desk_id=payload.desk_id,
            actor_ref=f"local-user:{actor['id']}", recorded_at_utc=payload.recorded_at_utc,
            output_id=payload.output_id, evidence_ids=payload.evidence_ids,
            result=payload.result, limitations=payload.limitations,
        )
    except (OmniBrainValidationError, Phase3StoreError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "sequence": event.sequence, "event_hash": event.event_hash,
            "execution_allowed": False}


@app.post("/api/mgx/omnibrain/runs/{run_id}/desks/{desk_id}/status")
def mgx_omnibrain_update_desk_status(run_id: str, desk_id: str,
                                     payload: MGXOmniBrainTaskStatusPayload, request: Request):
    actor = require_role(request, "admin", "trader", "analyst")
    try:
        event = OmniBrainCoordinator(MGX_JOURNAL).update_desk_status(
            run_id=run_id, desk_id=desk_id, status=payload.status,
            transition_id=payload.transition_id,
            actor_ref=f"local-user:{actor['id']}",
            recorded_at_utc=payload.recorded_at_utc, note=payload.note,
        )
    except (OmniBrainValidationError, Phase3StoreError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "sequence": event.sequence, "event_hash": event.event_hash,
            "status": event.payload["status"], "execution_allowed": False}


@app.post("/api/mgx/omnibrain/forecasts")
def mgx_omnibrain_record_forecast(payload: MGXOmniBrainForecastPayload, request: Request):
    actor = require_role(request, "admin", "trader", "analyst")
    try:
        event = OmniBrainCoordinator(MGX_JOURNAL).record_forecast(
            forecast_id=payload.forecast_id, subject_id=payload.subject_id,
            actor_ref=f"local-user:{actor['id']}", recorded_at_utc=payload.recorded_at_utc,
            horizon=payload.horizon, event_definition=payload.event_definition,
            probability=payload.probability, source_ids=payload.source_ids,
            dataset_hash=payload.dataset_hash, baseline_probability=payload.baseline_probability,
        )
    except (OmniBrainValidationError, Phase3StoreError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "sequence": event.sequence, "event_hash": event.event_hash,
            "execution_allowed": False}


@app.post("/api/mgx/omnibrain/forecasts/{forecast_id}/resolve")
def mgx_omnibrain_resolve_forecast(forecast_id: str, payload: MGXOmniBrainResolutionPayload, request: Request):
    actor = require_role(request, "admin", "trader", "analyst")
    try:
        event = OmniBrainCoordinator(MGX_JOURNAL).resolve_forecast(
            forecast_id=forecast_id, outcome=payload.outcome,
            actor_ref=f"local-user:{actor['id']}",
            recorded_at_utc=payload.recorded_at_utc,
            resolution_source_ids=payload.resolution_source_ids,
            resolution_note=payload.actor_reason,
        )
    except (OmniBrainValidationError, Phase3StoreError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "sequence": event.sequence, "event_hash": event.event_hash,
            "execution_allowed": False}


# --- MGX Mobile QR pairing (owner side; loopback Control Center only) -------
# The phone-facing routes live in backend/mobile_api.py (read-only scope).
register_mobile_routes(app)


@app.post("/api/mobile/pairing-sessions")
def create_mobile_pairing_session(request: Request):
    user = require_role(request, "admin")
    try:
        session = mobile_pairing.create_pairing_session(user["id"])
    except mobile_pairing.PairingNotConfigured as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    matrix = encode_matrix(session["pairing_uri"], ecl="M")
    return {
        "ok": True,
        **session,
        "qr_svg": matrix_to_svg(matrix),
        "qr_png_base64": base64.b64encode(matrix_to_png(matrix)).decode("ascii"),
        "note": "One-time code; expires quickly and is valid for a single phone. "
                "The QR carries no password, API key or long-lived token.",
        "execution_allowed": False,
    }


@app.delete("/api/mobile/pairing-sessions")
def cancel_mobile_pairing_sessions(request: Request):
    user = require_role(request, "admin")
    return {"ok": True, "cancelled": mobile_pairing.cancel_pending_sessions(user["id"])}


@app.get("/api/mobile/devices")
def list_mobile_devices(request: Request):
    require_role(request, "admin")
    return {"devices": mobile_pairing.list_devices(), "scope": mobile_pairing.MOBILE_READ_SCOPE}


@app.delete("/api/mobile/devices/{device_id}")
def revoke_mobile_device(device_id: str, request: Request):
    require_role(request, "admin")
    if not mobile_pairing.revoke_device(device_id):
        raise HTTPException(status_code=404, detail="paired_device_not_found_or_already_revoked")
    return {"ok": True, "device_id": device_id, "revoked": True}


@app.get("/api/health")
def health():
    return {"ok": True, "service": "control-center"}


@app.post("/api/auth/login")
def login(payload: LoginPayload, request: Request, response: Response):
    peer = request.client.host if request.client else "unknown"
    # Do not impose a global username lockout; that enables targeted account DoS.
    login_identities = auth.login_rate_limit_identities(peer, payload.username)
    blocked_states = [auth.login_is_blocked(identity) for identity in login_identities]
    retry_after = max((retry for blocked, retry in blocked_states if blocked), default=0)
    if retry_after:
        raise HTTPException(
            status_code=429,
            detail="Too many login attempts. Try again later.",
            headers={"Retry-After": str(retry_after)},
        )
    user = auth.authenticate(payload.username, payload.password)
    if not user:
        for identity in login_identities:
            auth.record_login_failure(identity)
        raise HTTPException(status_code=401, detail=translate("Invalid username or password.", request.headers.get("x-ui-language")))
    for identity in login_identities:
        auth.clear_login_failures(identity)
    token, csrf, expires = auth.create_session(user["id"])
    response.set_cookie(
        "forex_session", token, httponly=True,
        secure=os.getenv("COOKIE_SECURE", "true").lower() == "true",
        samesite="strict", max_age=auth.SESSION_TTL_SECONDS,
        path="/",
    )
    return {"ok": True, "user": user, "csrf_token": csrf, "expires_at": expires}

@app.get("/api/auth/me")
def auth_me(request: Request):
    user, csrf = current_session(request)
    return {"user": user, "csrf_token": csrf}

@app.post("/api/auth/logout")
def logout(request: Request, response: Response):
    require_role(request, "admin", "trader", "analyst", "viewer")
    auth.revoke_session(request.cookies.get("forex_session"))
    response.delete_cookie("forex_session", path="/", httponly=True, secure=os.getenv("COOKIE_SECURE", "true").lower() == "true", samesite="strict")
    return {"ok": True}

@app.get("/api/users")
def users(request: Request):
    require_role(request, "admin")
    return {"users": auth.list_users(), "roles": sorted(auth.ROLES)}

@app.post("/api/users")
def create_user(payload: CreateUserPayload, request: Request):
    require_role(request, "admin")
    try:
        user = auth.add_user(payload.username, payload.password, payload.role)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=translate(str(exc), request.headers.get("x-ui-language"))) from exc
    return {"ok": True, "user": user}

@app.patch("/api/users/{user_id}/active")
def change_user_active(user_id: int, active: bool, request: Request):
    actor = require_role(request, "admin")
    try:
        changed = auth.set_user_active(user_id, active, actor_user_id=actor["id"])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=translate(str(exc), request.headers.get("x-ui-language"))) from exc
    if not changed:
        raise HTTPException(status_code=404, detail=translate("User not found.", request.headers.get("x-ui-language")))
    return {"ok": True, "user_id": user_id, "active": active}

@app.get("/api/ftmo/products")
def ftmo_products(request: Request):
    require_role(request, "admin", "trader", "analyst", "viewer")
    return {"products": account_registry.PRODUCTS, "platforms": sorted(account_registry.PLATFORMS),
            "currencies": sorted(account_registry.CURRENCIES)}

@app.get("/api/brokers/search")
def search_brokers(request: Request, q: str = "", limit: int = 30):
    user, _ = current_session(request)
    return {"brokers": broker_directory.search_brokers(user["id"], q, limit)}


@app.get("/api/brokers/servers")
def broker_servers(request: Request, broker: str, platform: str = "mt5", environment: str | None = None):
    user, _ = current_session(request)
    try:
        return {"servers": broker_directory.list_servers(user["id"], broker, platform, environment)}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/brokers/servers")
def add_broker_server(payload: BrokerServerPayload, request: Request):
    user = require_role(request, "admin", "trader")
    try:
        server = broker_directory.save_server(
            user["id"], payload.broker_name, payload.platform,
            payload.environment, payload.server_name,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "server": server}


@app.get("/api/ftmo/accounts")
def ftmo_accounts(request: Request):
    user, _ = current_session(request)
    return {"accounts": account_registry.list_accounts(user["id"])}

@app.post("/api/ftmo/accounts")
def add_ftmo_account(payload: FTMOAccountPayload, request: Request):
    user = require_role(request, "admin", "trader")
    try:
        account = account_registry.add_account(user["id"], payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        if "UNIQUE constraint failed" in str(exc):
            raise HTTPException(status_code=409, detail="This account number is already registered.") from exc
        raise
    return {"ok": True, "account": account}

@app.put("/api/ftmo/accounts/{account_id}")
def update_ftmo_account(account_id: int, payload: FTMOAccountPayload, request: Request):
    user = require_role(request, "admin", "trader")
    try:
        account = account_registry.update_account(user["id"], account_id, payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        if "UNIQUE constraint failed" in str(exc):
            raise HTTPException(status_code=409, detail="This account number is already registered.") from exc
        raise
    if not account:
        raise HTTPException(status_code=404, detail="FTMO account not found.")
    return {"ok": True, "account": account}

@app.patch("/api/ftmo/accounts/{account_id}/active")
def set_ftmo_account_active(account_id: int, active: bool, request: Request):
    user = require_role(request, "admin", "trader")
    if not account_registry.set_account_active(user["id"], account_id, active):
        raise HTTPException(status_code=404, detail="FTMO account not found.")
    return {"ok": True, "account_id": account_id, "active": active}

@app.get("/api/status")
def status(request: Request): 
    require_role(request, "admin", "trader", "analyst", "viewer")
    return {
        "app": "Forex AI Hybrid Scalper",
        "version": "5.2.0",
        "mode": "DEMO / SAFE DEFAULTS",
        "live_trading_enabled": False,
        "emergency_stop": _emergency_stop_active,
        "news_filter_enabled": cfg.news_filter_enabled,
        "news_fail_closed": cfg.news_fail_closed,
        "symbols": cfg.symbols,
        "risk": {
            "assumed_balance_usd": cfg.account_balance_assumption,
            "fx_per_trade": cfg.fx_risk_fraction,
            "gold_per_trade": cfg.gold_risk_fraction,
            "daily_stop": cfg.daily_loss_limit,
        },
        "integrations": {
            "market_data": "not_connected",
            "news_calendar": "example_only",
            "mt5": "not_connected",
            "order_execution": "disabled",
        },
    }


@app.get("/api/news")
def news_feed(request: Request):
    require_role(request, "admin", "trader", "analyst", "viewer")
    # No provider is connected yet: never manufacture example headlines as live news.
    return {
        "available": False,
        "feed_status": "not_connected",
        "articles": [],
        "sentiment": {"positive": 0, "neutral": 0, "negative": 0, "score": None},
        "message": translate("هنوز منبع خبری متصل نشده است.", request.headers.get("x-ui-language")),
    }


@app.get("/api/analytics/overview")
def analytics_overview(request: Request):
    require_role(request, "admin", "trader", "analyst", "viewer")
    # No synthetic figures: real feeds and closed trade history are not connected.
    return {
        "available": False,
        "market_data_status": "not_connected",
        "trade_history_status": "not_connected",
        "fear_greed": {"available": False, "score": None, "label": "unavailable", "components": {}},
        "market_heatmap": [],
        "signal_performance": {
            "available": False, "total_closed": 0, "wins": 0, "losses": 0,
            "win_rate_pct": None, "average_profit": None, "net_profit": None,
            "profit_factor": None, "symbols": [], "heatmap": [],
        },
    }



@app.post("/api/risk/portfolio-preview")
def portfolio_risk_preview(payload: PortfolioRiskPreviewPayload, request: Request):
    require_role(request, "admin", "trader", "analyst")
    try:
        snapshot = PortfolioSnapshot(
            equity_usd=payload.equity_usd,
            positions=tuple(RiskPosition(**item.model_dump()) for item in payload.positions),
            emergency_stop=_emergency_stop_active,
            market_data_valid=payload.market_data_valid,
        )
        proposed = RiskTradeIntent(**payload.proposed_order.model_dump())
        decision = evaluate_portfolio(snapshot, proposed)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "available": True,
        "risk_approved": decision.approved,
        "execution_allowed": False,
        "live_positions_connected": False,
        "live_market_data_connected": False,
        "emergency_stop": _emergency_stop_active,
        "reasons": list(decision.reasons),
        "metrics": {
            "total_open_risk_pct": decision.total_open_risk_pct,
            "market_open_risk_pct": decision.market_open_risk_pct,
            "gross_leverage": decision.gross_leverage,
            "margin_usage_pct": decision.margin_usage_pct,
            "instrument_concentration_pct": decision.instrument_concentration_pct,
            "order_liquidity_participation_pct": decision.order_liquidity_participation_pct,
        },
        "note": "Preview only. Inputs are caller-supplied, not verified live account or venue data.",
    }

@app.post("/api/emergency-stop")
def activate_emergency_stop(request: Request):
    require_role(request, "admin", "trader")
    global _emergency_stop_active
    _emergency_stop_active = True
    return {"ok": True, "emergency_stop": True, "message": "Emergency stop latched."}


@app.get("/api/decision-preview")
def decision_preview(request: Request, adx: float = 25, atr_ratio: float = 1.0, symbol: str = "XAUUSD"):
    require_role(request, "admin", "trader", "analyst")
    if symbol not in cfg.symbols:
        raise HTTPException(status_code=400, detail=translate("Symbol is not in the configured universe.", request.headers.get("x-ui-language")))
    regime = choose_regime(adx, atr_ratio, True)
    strategy = choose_strategy(regime)
    allowed, reason = authorize_trade(
        symbol=symbol,
        action="BUY",
        regime=regime,
        news_blocked=True,  # no verified live calendar is connected
        emergency_stop=_emergency_stop_active,
        live_enabled=False,
    )
    return {
        "symbol": symbol,
        "regime": regime,
        "strategy": strategy,
        "execution_allowed": allowed,
        "guard_reason": reason,
        "note": "Illustrative preview only; not a live market signal.",
    }


@app.get("/", response_class=HTMLResponse)
def public_site():
    return SITE_HTML


@app.get("/app", response_class=HTMLResponse)
def dashboard():
    return HTML


@app.get("/manifest.webmanifest")
def pwa_manifest():
    return Response(content=PWA_MANIFEST, media_type="application/manifest+json")


@app.get("/service-worker.js")
def service_worker():
    return Response(content=SERVICE_WORKER, media_type="application/javascript",
                    headers={"Service-Worker-Allowed": "/", "Cache-Control": "no-cache"})


@app.get("/app-icon.svg")
def app_icon():
    return Response(content=APP_ICON, media_type="image/svg+xml")


@app.get("/offline", response_class=HTMLResponse)
def offline_page():
    return Response(content=OFFLINE_HTML, media_type="text/html")


PWA_MANIFEST = """{
  "id": "/app",
  "name": "Forex AI Hybrid Scalper",
  "short_name": "Forex AI",
  "description": "تحلیل بازار، مدیریت ریسک و مدیریت حساب‌های FTMO",
  "lang": "fa",
  "dir": "rtl",
  "start_url": "/app",
  "scope": "/",
  "display": "standalone",
  "orientation": "any",
  "background_color": "#090e1b",
  "theme_color": "#0b1020",
  "icons": [
    {"src": "/app-icon.svg", "sizes": "any", "type": "image/svg+xml", "purpose": "any maskable"}
  ]
}"""

APP_ICON = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">
<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop stop-color="#39d6a2"/><stop offset="1" stop-color="#4d83e8"/></linearGradient></defs>
<rect width="512" height="512" rx="116" fill="#0b1020"/><rect x="42" y="42" width="428" height="428" rx="104" fill="url(#g)"/>
<path d="M145 358V154h125c66 0 102 34 102 91 0 42-21 70-59 83l67 30h-94l-54-26h-5v26zm82-96h42c23 0 35-7 35-19s-12-19-35-19h-42z" fill="#071522"/>
</svg>"""

SERVICE_WORKER = """const CACHE = "forex-ai-shell-v1";
const SHELL = ["/", "/app", "/manifest.webmanifest", "/app-icon.svg", "/offline"];
self.addEventListener("install", event => {
  event.waitUntil(caches.open(CACHE).then(cache => cache.addAll(SHELL)).then(() => self.skipWaiting()));
});
self.addEventListener("activate", event => {
  event.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(key => key !== CACHE).map(key => caches.delete(key)))).then(() => self.clients.claim()));
});
self.addEventListener("fetch", event => {
  const request = event.request;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin || url.pathname.startsWith("/api/")) return;
  if (request.mode === "navigate") {
    event.respondWith(fetch(request).then(response => {
      if (response.ok && (url.pathname === "/" || url.pathname === "/app")) {
        const copy = response.clone();
        caches.open(CACHE).then(cache => cache.put("/app", copy));
      }
      return response;
    }).catch(async () => (await caches.match(url.pathname)) || (await caches.match("/offline"))));
    return;
  }
  if (SHELL.includes(url.pathname)) {
    event.respondWith(caches.match(request).then(cached => cached || fetch(request)));
  }
});"""

OFFLINE_HTML = """<!doctype html><html lang="fa" dir="rtl"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="theme-color" content="#0b1020"><title>آفلاین | Forex AI</title><body style="margin:0;background:#090e1b;color:#edf2fb;font:16px Tahoma,system-ui;display:grid;min-height:100vh;place-items:center;text-align:center"><main><h1>اتصال اینترنت در دسترس نیست</h1><p>پوسته برنامه نصب‌شده در دسترس است؛ برای اطلاعات حساب و داده‌های زنده دوباره متصل شو.</p><a href="/app" style="color:#37d6a0">تلاش دوباره</a></main></body></html>"""

SITE_HTML = r"""<!doctype html>
<html lang="fa" dir="rtl"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="theme-color" content="#090e1b"><meta name="description" content="Forex AI Hybrid Scalper؛ مرکز تحلیل بازار، مدیریت ریسک و حساب‌های FTMO.">
<link rel="manifest" href="/manifest.webmanifest"><link rel="icon" href="/app-icon.svg" type="image/svg+xml">
<title>Forex AI | پلتفرم هوشمند معامله‌گری</title>
<style>
:root{color-scheme:dark;--bg:#090e1b;--panel:#111a2b;--line:#243149;--text:#edf2fb;--muted:#9aa9bf;--green:#37d6a0;--blue:#7c9cff}
*{box-sizing:border-box}body{margin:0;background:radial-gradient(ellipse at 75% 5%,#203653 0,transparent 38%),var(--bg);color:var(--text);font:15px/1.8 Tahoma,system-ui,sans-serif}a{color:inherit;text-decoration:none}.wrap{width:min(1160px,calc(100% - 36px));margin:auto}.nav{height:78px;display:flex;align-items:center;justify-content:space-between;border-bottom:1px solid #ffffff16}.brand{display:flex;align-items:center;gap:12px;font-weight:900;letter-spacing:.5px}.logo{width:42px;height:42px;border-radius:14px;background:linear-gradient(135deg,#39d6a2,#4d83e8);display:grid;place-items:center;color:#071522;font-size:22px}.navlinks{display:flex;gap:22px;color:var(--muted);font-size:13px}.actions{display:flex;gap:10px;align-items:center}.btn{display:inline-flex;align-items:center;justify-content:center;border:1px solid #ffffff25;border-radius:12px;padding:10px 17px;font-weight:700}.btn.primary{background:linear-gradient(120deg,#37d6a0,#69a5ff);border:0;color:#071522}.hero{padding:92px 0 72px;display:grid;grid-template-columns:1.05fr .95fr;gap:55px;align-items:center}.tag{display:inline-flex;border:1px solid #37d6a055;background:#37d6a012;color:#70e8be;border-radius:30px;padding:5px 12px;font-size:12px}.hero h1{font-size:clamp(34px,5vw,58px);line-height:1.3;margin:20px 0}.hero p{color:var(--muted);max-width:620px;font-size:17px}.hero-actions{display:flex;gap:12px;flex-wrap:wrap;margin-top:27px}.visual{border:1px solid #ffffff20;border-radius:24px;padding:18px;background:linear-gradient(150deg,#15263b,#111a2b);box-shadow:0 28px 80px #0006}.visual-top{display:flex;justify-content:space-between;color:var(--muted);font-size:12px}.chart{height:230px;width:100%;margin-top:15px}.chart svg{width:100%;height:100%}.stats{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin-top:15px}.stat{background:#ffffff08;border:1px solid #ffffff12;border-radius:12px;padding:12px}.stat small{color:var(--muted);display:block}.stat b{font-size:18px}.section{padding:60px 0}.section h2{font-size:30px;margin:0 0 8px}.lead{color:var(--muted);margin:0 0 25px}.grid{display:grid;grid-template-columns:repeat(3,1fr);gap:15px}.feature{background:var(--panel);border:1px solid var(--line);border-radius:17px;padding:22px}.feature .ico{font-size:23px;color:var(--green)}.feature h3{margin:8px 0}.feature p{color:var(--muted);font-size:13px;margin:0}.steps{display:grid;grid-template-columns:repeat(3,1fr);gap:14px}.step{padding:20px;border-inline-start:2px solid var(--green);background:#ffffff08;border-radius:12px}.step b{display:block;font-size:17px}.step span{color:var(--muted);font-size:13px}.notice{margin:35px 0;background:#d7a94c12;border:1px solid #d7a94c44;border-radius:14px;padding:17px;color:#e9d5a6;font-size:13px}.footer{border-top:1px solid #ffffff18;padding:25px 0;color:var(--muted);font-size:12px;display:flex;justify-content:space-between;gap:15px;flex-wrap:wrap}
@media(max-width:800px){.navlinks{display:none}.hero{grid-template-columns:1fr;padding:55px 0 35px;gap:30px}.grid{grid-template-columns:1fr 1fr}.steps{grid-template-columns:1fr}.hero h1{font-size:38px}}@media(max-width:520px){.grid{grid-template-columns:1fr}.nav{height:68px}.nav .btn{padding:8px 11px;font-size:12px}.stats{grid-template-columns:1fr 1fr 1fr}.stat b{font-size:15px}}
</style></head><body>
<header class="wrap nav"><a class="brand" href="/"><span class="logo">F</span><span>FOREX AI<small style="display:block;color:#9aa9bf;font-size:9px;letter-spacing:2px">HYBRID SCALPER</small></span></a>
<nav class="navlinks"><a href="#features">امکانات</a><a href="#ftmo">مدیریت FTMO</a><a href="#how">نحوه استفاده</a></nav>
<div class="actions"><button class="btn" id="install" hidden>نصب اپلیکیشن</button><a class="btn primary" href="/app">ورود به پنل</a></div></header>
<main class="wrap"><section class="hero"><div><span class="tag">● پلتفرم تحلیل و مدیریت ریسک</span><h1>معامله‌گری هوشمند،<br><span style="color:#6fe5b8">با کنترل ریسک در اولویت</span></h1><p>یک فضای کاری یکپارچه برای تحلیل بازار، بررسی سیگنال‌ها، مدیریت حساب‌های FTMO و پایش عملکرد؛ با نمایش شفاف وضعیت اتصال داده‌ها و کنترل‌های ایمنی.</p><div class="hero-actions"><a class="btn primary" href="/app">ورود به داشبورد</a><a class="btn" href="#features">مشاهده امکانات</a></div></div>
<div class="visual"><div class="visual-top"><span>FOREX AI · MARKET WORKSPACE</span><span style="color:#e9bd68">SAFE MODE</span></div><div class="chart"><svg viewBox="0 0 600 250" preserveAspectRatio="none" aria-label="نمودار تزئینی"><defs><linearGradient id="fill" x1="0" y1="0" x2="0" y2="1"><stop stop-color="#37d6a0" stop-opacity=".35"/><stop offset="1" stop-color="#37d6a0" stop-opacity="0"/></linearGradient></defs><path d="M0 190 L45 172 85 180 130 130 170 150 215 105 255 126 300 80 345 105 390 70 430 95 475 45 520 65 560 25 600 40 L600 250 L0 250Z" fill="url(#fill)"/><path d="M0 190 L45 172 85 180 130 130 170 150 215 105 255 126 300 80 345 105 390 70 430 95 475 45 520 65 560 25 600 40" fill="none" stroke="#37d6a0" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/></svg></div><div class="stats"><div class="stat"><small>حساب‌های FTMO</small><b>چندگانه</b></div><div class="stat"><small>مدیریت ریسک</small><b>قانون‌محور</b></div><div class="stat"><small>اجرای زنده</small><b style="color:#e9bd68">خاموش</b></div></div></div></section>
<section class="section" id="features"><h2>ابزارهای یکپارچه</h2><p class="lead">همه‌چیز در یک پنل، با وضعیت واقعی و بدون اعداد ساختگی.</p><div class="grid">
<article class="feature"><div class="ico">⌁</div><h3>تحلیل بازار</h3><p>آماده برای اتصال فید قیمت، ساختار بازار و تحلیل چندلایه؛ تا زمان اتصال، داده زنده جعل نمی‌شود.</p></article>
<article class="feature"><div class="ico">◎</div><h3>مدیریت حساب FTMO</h3><p>ثبت چند حساب، محصول، مرحله، نوع حساب، سرمایه و پلتفرم با جداسازی اطلاعات هر کاربر.</p></article>
<article class="feature"><div class="ico">◇</div><h3>هوش مصنوعی ترکیبی</h3><p>ترکیب ماژول‌های تحلیل، فیلترهای ریسک و پیش‌نمایش تصمیم؛ بدون ارسال خودکار سفارش.</p></article>
<article class="feature"><div class="ico">▤</div><h3>اخبار و رویدادها</h3><p>جایگاه آماده برای خبر و تقویم اقتصادی؛ اتصال منبع معتبر پیش از نمایش رویدادهای زنده ضروری است.</p></article>
<article class="feature"><div class="ico">▦</div><h3>عملکرد و آمار</h3><p>نرخ برد، سود میانگین، رتبه نمادها و نقشه حرارتی پس از اتصال تاریخچه معاملات بسته‌شده.</p></article>
<article class="feature"><div class="ico">▣</div><h3>اپلیکیشن قابل نصب</h3><p>نسخه PWA برای افزودن به صفحه اصلی اندروید و دسکتاپ؛ پوسته در حالت آفلاین نیز در دسترس می‌ماند.</p></article>
</div></section>
<section class="section" id="ftmo"><h2>حساب‌های FTMO خودت را مدیریت کن</h2><p class="lead">هر حساب تنظیمات و مرحله مخصوص خود را دارد.</p><div class="steps"><div class="step"><b>۱. افزودن حساب</b><span>نام، شناسه اختیاری، سرمایه و ارز را وارد کن.</span></div><div class="step"><b>۲. انتخاب محصول و مرحله</b><span>1-Step، 2-Step، Instant، Futures یا Free Trial بر اساس گزینه‌های پشتیبانی‌شده.</span></div><div class="step"><b>۳. انتخاب نوع حساب</b><span>Standard، Swing یا نوع متناسب با محصول.</span></div></div></section>
<div class="notice">این پلتفرم ابزار تحلیل و مدیریت است، نه تضمین سود. حساب‌های FTMO از محیط شبیه‌سازی استفاده می‌کنند. اتصال داده زنده، اعتبارسنجی قوانین جاری و آزمون روی حساب آزمایشی باید پیش از هرگونه اجرای واقعی تکمیل شود. در نسخه فعلی ارسال سفارش واقعی غیرفعال است.</div></main>
<footer class="wrap footer"><span>© Forex AI Hybrid Scalper</span><span>محیط امن · تحلیل و مدیریت ریسک · بدون تضمین سود</span><a href="/app">ورود به پنل</a></footer>
<script>
let installPrompt;const installButton=document.getElementById("install");
window.addEventListener("beforeinstallprompt",event=>{event.preventDefault();installPrompt=event;installButton.hidden=false;});
installButton.addEventListener("click",async()=>{if(!installPrompt)return;installPrompt.prompt();await installPrompt.userChoice;installPrompt=null;installButton.hidden=true;});
if("serviceWorker" in navigator){window.addEventListener("load",()=>navigator.serviceWorker.register("/service-worker.js").catch(()=>{}));}
</script></body></html>""";


HTML = r"""
<!doctype html>
<html lang="fa" dir="rtl">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="theme-color" content="#0b1020">
<meta name="description" content="Forex AI Hybrid Scalper — داشبورد تحلیل بازار، مدیریت ریسک و حساب‌های FTMO.">
<link rel="manifest" href="/manifest.webmanifest"><link rel="icon" href="/app-icon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="/app-icon.svg">
<title>Forex AI | مرکز هوشمند معاملات</title>
<style>
:root{color-scheme:dark;--bg:#090e1b;--panel:#111a2b;--panel2:#151f33;--line:#243149;--text:#edf2fb;--muted:#91a0b8;--green:#37d6a0;--red:#ff6d7a;--gold:#e9bd68;--blue:#7c9cff;--shadow:0 18px 50px #0003}
:root.light{color-scheme:light;--bg:#f3f6fb;--panel:#fff;--panel2:#f7f9fd;--line:#e3e9f2;--text:#172238;--muted:#687790;--green:#079b70;--red:#dc4658;--gold:#a87820;--blue:#496bd4;--shadow:0 14px 40px #25385812}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:14px/1.7 Vazirmatn,Tahoma,system-ui,sans-serif;transition:background .2s,color .2s}
button,input,select{font:inherit}button{cursor:pointer}.shell{min-height:100vh;display:grid;grid-template-columns:250px minmax(0,1fr)}
.sidebar{background:var(--panel);border-inline-end:1px solid var(--line);padding:24px 16px;display:flex;flex-direction:column;gap:24px;position:sticky;top:0;height:100vh}
.brand{display:flex;align-items:center;gap:11px;padding:0 8px}.logo{width:39px;height:39px;border-radius:13px;background:linear-gradient(135deg,#39d6a2,#4d83e8);display:grid;place-items:center;color:#071522;font-weight:1000;font-size:19px}.brand strong{font-size:16px;letter-spacing:.2px}.brand small{display:block;color:var(--muted);font-size:10px;direction:ltr;text-align:right}
.nav-title{font-size:10px;color:var(--muted);padding:0 12px;margin-bottom:-14px}.nav{display:grid;gap:5px}.nav button{display:flex;align-items:center;gap:12px;text-align:start;color:var(--muted);background:transparent;border:1px solid transparent;padding:11px 13px;border-radius:11px}.nav button.active,.nav button:hover{background:var(--panel2);border-color:var(--line);color:var(--text)}.nav .ico{width:21px;text-align:center;font-size:16px}
.side-bottom{margin-top:auto}.safe{padding:13px;border:1px solid #269b7950;background:#159b7010;border-radius:13px;color:var(--green);font-size:12px}.safe b{display:block;font-size:13px;margin-bottom:3px}
main{min-width:0;padding:25px clamp(14px,3vw,38px) 42px;max-width:1600px;width:100%;margin:auto}
.topbar{display:flex;align-items:center;justify-content:space-between;gap:14px;flex-wrap:wrap;margin-bottom:23px}.eyebrow{color:var(--muted);font-size:12px}.heading{font-size:24px;font-weight:850;margin:2px 0}.top-actions{display:flex;align-items:center;gap:9px}.icon-btn,.ghost{border:1px solid var(--line);background:var(--panel);color:var(--text);border-radius:11px;padding:9px 12px}.user-chip{display:flex;align-items:center;gap:9px;border:1px solid var(--line);background:var(--panel);padding:6px 11px;border-radius:12px}.avatar{width:30px;height:30px;border-radius:10px;background:#243d5a;color:#a9c7ff;display:grid;place-items:center;font-weight:800}
.market-strip{display:flex;gap:10px;overflow:auto;margin-bottom:17px;padding-bottom:3px}.ticker{min-width:150px;background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:10px 13px}.ticker small{color:var(--muted);display:block}.ticker b{direction:ltr;display:block;text-align:right;font-size:14px}.ticker em{font-style:normal;font-size:11px;color:var(--muted)}
.hero{background:linear-gradient(112deg,#172d3a,#17233c 58%,#28284a);border:1px solid #354866;border-radius:18px;padding:22px 24px;display:flex;justify-content:space-between;align-items:center;gap:18px;overflow:hidden;position:relative}.hero:after{content:"";position:absolute;width:260px;height:260px;border:1px solid #ffffff12;border-radius:50%;left:10%;top:-170px;box-shadow:0 0 0 35px #ffffff08,0 0 0 70px #ffffff05}.hero h2{font-size:19px;margin:0 0 5px}.hero p{margin:0;color:#b9c8dc;font-size:12px}.hero .hero-tag{position:relative;z-index:1;border:1px solid #56d6ad66;background:#2cba8b20;color:#8df0ce;padding:8px 13px;border-radius:30px;white-space:nowrap;font-size:12px}
.grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:13px;margin-top:16px}.card{background:var(--panel);border:1px solid var(--line);border-radius:15px;padding:17px;box-shadow:var(--shadow);min-width:0}.metric-top{display:flex;align-items:center;justify-content:space-between;color:var(--muted);font-size:12px}.metric-icon{width:32px;height:32px;border-radius:10px;background:var(--panel2);display:grid;place-items:center;font-size:15px}.metric-value{font-size:25px;font-weight:850;direction:ltr;text-align:right;margin:8px 0 1px;line-height:1.4}.metric-foot{font-size:11px;color:var(--muted)}.green{color:var(--green)}.red{color:var(--red)}.gold{color:var(--gold)}
.content-grid{display:grid;grid-template-columns:minmax(0,1.55fr) minmax(270px,.85fr);gap:14px;margin-top:14px}.section-head{display:flex;justify-content:space-between;align-items:center;gap:12px;margin-bottom:14px}.section-head h3{margin:0;font-size:15px}.section-head small{color:var(--muted)}
.chart-wrap{height:210px;position:relative;border-radius:10px;background:linear-gradient(180deg,#30bd9510,transparent)}.chart-wrap svg{width:100%;height:100%;overflow:visible}.chart-labels{display:flex;justify-content:space-between;color:var(--muted);font-size:10px;margin-top:4px;direction:ltr}
.signal{display:flex;align-items:center;justify-content:space-between;gap:10px;padding:12px 0;border-bottom:1px solid var(--line)}.signal:last-child{border:0}.pair{display:flex;align-items:center;gap:9px}.coin{width:34px;height:34px;border-radius:11px;background:var(--panel2);display:grid;place-items:center;font-weight:800;color:var(--gold)}.pair b{display:block;font-size:13px}.pair small{color:var(--muted);font-size:10px}.signal-side{text-align:left;direction:ltr}.signal-side b{display:block}.signal-side small{font-size:10px;color:var(--muted)}
.pill{font-size:10px;padding:4px 8px;border-radius:20px;background:#e7b74a18;color:var(--gold);border:1px solid #e7b74a35}.pill.ok{background:#25bd8b16;color:var(--green);border-color:#25bd8b35}
.modules{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;margin-top:14px}.module{padding:13px;border:1px solid var(--line);background:var(--panel);border-radius:13px}.module b{display:block;font-size:12px}.module small{color:var(--muted);font-size:10px}
.actions{display:flex;gap:9px;flex-wrap:wrap;align-items:center}.primary{background:linear-gradient(135deg,#21bd8d,#178b77);border:0;color:#041b19;padding:10px 16px;border-radius:10px;font-weight:800}.danger{background:#a83243;color:#fff;border:0;padding:10px 15px;border-radius:10px;font-weight:800}.field{background:var(--panel2);border:1px solid var(--line);border-radius:10px;color:var(--text);padding:10px 12px;min-width:0}
.notice{background:#e9b74b12;border:1px solid #e9b74b35;color:var(--gold);padding:12px 14px;border-radius:12px;font-size:11px;margin-top:14px}
.page{display:none}.page.active{display:block}.login-wrap{max-width:420px;margin:8vh auto}.login-card{padding:26px}.login-card h2{margin:0 0 6px}.login-card p{color:var(--muted);font-size:12px;margin:0 0 20px}.login-card input{width:100%;margin:6px 0}.login-card button{width:100%;margin-top:10px}.status{margin-top:10px;color:var(--muted);font-size:12px;min-height:20px}
.user-row{display:flex;justify-content:space-between;align-items:center;gap:10px;padding:11px 0;border-bottom:1px solid var(--line)}.user-row:last-child{border:0}
footer{color:var(--muted);font-size:10px;margin-top:18px;line-height:1.9}
@media(max-width:1050px){.grid{grid-template-columns:repeat(2,minmax(0,1fr))}.content-grid{grid-template-columns:1fr}}
@media(max-width:700px){.shell{display:block}.sidebar{position:static;height:auto;padding:13px;border-left:0;border-bottom:1px solid var(--line);gap:12px}.brand{padding:0 5px}.nav-title,.side-bottom{display:none}.nav{display:flex;overflow:auto}.nav button{white-space:nowrap;padding:8px 10px}.nav .ico{display:none}main{padding:17px 12px 30px}.heading{font-size:20px}.hero{padding:17px;align-items:flex-start;flex-direction:column}.hero .hero-tag{white-space:normal}.grid{gap:9px}.card{padding:13px}.metric-value{font-size:21px}.modules{grid-template-columns:repeat(2,minmax(0,1fr))}.topbar{margin-bottom:15px}}

/* Lively visual refresh: aurora accents, richer surfaces and gentle motion */
:root{
 --bg:#080d1c;--panel:#101a30;--panel2:#172541;--line:#2b3b5e;
 --text:#f2f6ff;--muted:#9cacc8;--green:#42efbd;--red:#ff718c;
 --gold:#ffd27a;--blue:#8ba7ff;--shadow:0 18px 48px #02081780;
}
:root.light{
 --bg:#f0f4fc;--panel:#ffffff;--panel2:#f0f4ff;--line:#dce5f5;
 --text:#17223c;--muted:#687a9a;--green:#079d7b;--red:#db4968;
 --gold:#a97517;--blue:#4e6ed5;--shadow:0 14px 38px #38558a18;
}
body{
 background:
  radial-gradient(ellipse at 12% 8%,#6945c51c,transparent 34%),
  radial-gradient(ellipse at 88% 22%,#13c9a51a,transparent 30%),
  radial-gradient(ellipse at 65% 95%,#4774e818,transparent 32%),var(--bg);
}
.sidebar{background:linear-gradient(180deg,var(--panel),color-mix(in srgb,var(--panel) 88%,#5b4baf 12%));}
.logo{background:linear-gradient(135deg,#48f0c1 0%,#55a6ff 52%,#a77bff 100%);box-shadow:0 0 25px #4bdcbe55,0 0 42px #8871ff22;}
.brand strong{background:linear-gradient(90deg,#59e8c4,#9aabff);-webkit-background-clip:text;background-clip:text;color:transparent;}
.nav button{transition:background .2s,border-color .2s,transform .2s,color .2s}
html[dir=rtl] .nav button:hover{transform:translateX(-3px)}html[dir=ltr] .nav button:hover{transform:translateX(3px)}
.nav button.active{background:linear-gradient(100deg,#36dcb21d,#7b75ef20);border-color:#50d8c35c;box-shadow:inset -3px 0 #54e2c0;color:var(--text)}
.hero{
 background:linear-gradient(112deg,#102c3b 0%,#19264a 48%,#39265a 100%);
 border:1px solid #5c78a8a6;box-shadow:0 18px 55px #101c3d70;
}
.hero:before{content:"";position:absolute;inset:-80% -30%;background:linear-gradient(110deg,transparent 40%,#ffffff0c 50%,transparent 60%);transform:translateX(-55%);animation:auroraSweep 9s ease-in-out infinite}
.hero:after{border-color:#83ffe51a;box-shadow:0 0 0 35px #8d86ff0b,0 0 0 70px #56e9c007}
.hero h2{background:linear-gradient(90deg,#fff,#a9f5e5 55%,#c7c2ff);-webkit-background-clip:text;background-clip:text;color:transparent}
.hero .hero-tag{box-shadow:0 0 24px #43e9bb22}
.card,.ticker,.module{transition:transform .22s ease,border-color .22s ease,box-shadow .22s ease}
.card:hover,.ticker:hover,.module:hover{transform:translateY(-3px);border-color:#6684bd88;box-shadow:0 18px 42px #02081755}
.metric-icon{background:linear-gradient(135deg,#32dcb31c,#8c7bff25);border:1px solid #7a8de52c;color:#8debd8}
.metric-value{background:linear-gradient(100deg,var(--text),#82dcca);-webkit-background-clip:text;background-clip:text;color:transparent}
.metric-value.red{background:linear-gradient(90deg,#ff8395,#ffb0c0);-webkit-background-clip:text;background-clip:text}
.ticker{background:linear-gradient(145deg,var(--panel),color-mix(in srgb,var(--panel) 85%,#5368b7 15%))}
.ticker b{color:var(--green)}
.pill.ok{box-shadow:0 0 15px #37d6a022}
.primary{background:linear-gradient(110deg,#38e2b4,#39b9d6 55%,#7f83f5);box-shadow:0 7px 22px #36cdb34a;transition:transform .2s,filter .2s}
.primary:hover{transform:translateY(-2px);filter:brightness(1.08)}
.danger{box-shadow:0 7px 22px #d83e5940}
.chart-wrap{background:radial-gradient(ellipse at 50% 100%,#36d6a018,transparent 70%),linear-gradient(180deg,#30bd9510,transparent)}
.module{background:linear-gradient(145deg,var(--panel),color-mix(in srgb,var(--panel) 90%,#7569d8 10%))}
.module b{color:var(--blue)}
.safe{box-shadow:inset 0 0 25px #159b7010}
@keyframes auroraSweep{0%,100%{transform:translateX(-55%) rotate(0deg)}50%{transform:translateX(55%) rotate(0deg)}}
@media(prefers-reduced-motion:reduce){*,*:before,*:after{animation:none!important;transition:none!important;scroll-behavior:auto!important}}
@media(max-width:700px){.nav button.active{box-shadow:inset 0 -3px #54e2c0}.nav button:hover{transform:none}.card:hover,.ticker:hover,.module:hover{transform:none}}

.table-wrap{width:100%;overflow-x:auto;margin-top:12px}.data-table{width:100%;border-collapse:collapse;min-width:620px;text-align:start}.data-table th,.data-table td{padding:11px 13px;border-bottom:1px solid var(--line);white-space:nowrap}.data-table th{color:var(--muted);font-size:11px;font-weight:700}.data-table td{font-size:12px}.data-table tbody tr:hover{background:var(--panel2)}
</style>
</head>
<body>
<section id="login-screen" class="login-wrap">
 <div class="brand" style="margin-bottom:18px"><div class="logo">F</div><div><strong>FOREX AI</strong><small>HYBRID SCALPER</small></div></div>
 <div class="card login-card"><div style="display:flex;justify-content:flex-end;margin-bottom:12px"><select id="login-language" class="field" aria-label="Language" onchange="setLanguage(this.value)"><option value="fa">فارسی</option><option value="en">English</option><option value="ar">العربية</option><option value="tr">Türkçe</option></select></div><h2>به مرکز معاملات خوش آمدید</h2><p>برای ورود به فضای کاری امن، اطلاعات حساب خود را وارد کنید.</p>
 <input class="field" id="login-user" autocomplete="username" placeholder="نام کاربری">
 <input class="field" id="login-pass" type="password" autocomplete="current-password" placeholder="رمز عبور">
 <button class="primary" onclick="login()">ورود به پنل</button><div id="login-message" class="status">حساب کاربری خود را وارد کنید.</div></div>
</section>
<div id="app-shell" class="shell" hidden>
<aside class="sidebar">
 <div class="brand"><div class="logo">F</div><div><strong>FOREX AI</strong><small>HYBRID SCALPER</small></div></div>
 <div class="nav-title">فضای کاری</div>
 <nav class="nav">
  <button class="active" data-page="overview" onclick="goPage('overview',this)"><span class="ico">▦</span>نمای کلی</button>
  <button data-page="signals" onclick="goPage('signals',this)"><span class="ico">⌁</span>سیگنال‌ها</button>
  <button data-page="news" onclick="goPage(&quot;news&quot;,this)"><span class="ico">▤</span>خبرها</button>
  <button data-page="performance" onclick="goPage(&quot;performance&quot;,this)"><span class="ico">▥</span>عملکرد و نبض بازار</button>
  <button data-page="mgx" onclick="goPage('mgx',this)"><span class="ico">◈</span>دفتر هوشمندی MGX</button>
  <button data-page="analysis" onclick="goPage('analysis',this)"><span class="ico">◫</span>تحلیل بازار</button>
  <button data-page="simulator" onclick="goPage('simulator',this)"><span class="ico">◉</span>شبیه‌ساز</button>
  <button data-page="modules" onclick="goPage('modules',this)"><span class="ico">◇</span>ماژول‌های AI</button>
  <button data-page="ftmo" onclick="goPage('ftmo',this)"><span class="ico">◎</span>حساب‌های FTMO</button>
  <button id="users-nav" data-page="users" onclick="goPage('users',this)" hidden><span class="ico">♙</span>مدیریت کاربران</button>
  <button id="mobile-nav" data-page="mobile" onclick="goPage('mobile',this)" hidden><span class="ico">▣</span>جفت‌سازی موبایل</button>
 </nav>
 <div class="side-bottom"><div class="safe"><b>● حالت امن فعال</b>معاملات واقعی غیرفعال هستند.</div></div>
</aside>
<main>
 <header class="topbar"><div><div class="eyebrow">مرکز کنترل / <span id="crumb">نمای کلی</span></div><div class="heading" id="page-title">داشبورد معاملاتی</div></div>
 <div class="top-actions"><button class="ghost" id="install-app" hidden onclick="installPwa()">نصب اپلیکیشن</button><select id="language-select" class="field" aria-label="Language" onchange="setLanguage(this.value)"><option value="fa">فارسی</option><option value="en">English</option><option value="ar">العربية</option><option value="tr">Türkçe</option></select><button class="icon-btn" onclick="toggleTheme()" title="تغییر پوسته">◐</button><div class="user-chip"><div class="avatar" id="avatar">U</div><div><b id="account-label">کاربر</b><div class="eyebrow" id="role-label">عضو</div></div></div><button class="ghost" onclick="logout()">خروج</button></div></header>
 <div class="market-strip"><div class="ticker"><small>EUR / USD</small><b>—</b><em>داده زنده متصل نیست</em></div><div class="ticker"><small>GBP / USD</small><b>—</b><em>داده زنده متصل نیست</em></div><div class="ticker"><small>USD / JPY</small><b>—</b><em>داده زنده متصل نیست</em></div><div class="ticker"><small>GOLD / XAU</small><b>—</b><em>داده زنده متصل نیست</em></div></div>
 <section id="page-overview" class="page active">
  <div class="hero"><div><h2>تصمیم‌گیری هوشمند، با کنترل کامل ریسک</h2><p>تحلیل چندلایه بازار و مدیریت سرمایه در یک فضای کاری یکپارچه</p></div><span class="hero-tag">● محیط آزمایشی · بدون اجرای سفارش</span></div>
  <div class="grid">
   <article class="card"><div class="metric-top"><span>سرمایه فرضی</span><span class="metric-icon">◈</span></div><div class="metric-value">$500</div><div class="metric-foot">برای محاسبات آزمایشی</div></article>
   <article class="card"><div class="metric-top"><span>ریسک هر معامله FX</span><span class="metric-icon">⌁</span></div><div class="metric-value">0.25%</div><div class="metric-foot">طلا: 0.10%</div></article>
   <article class="card"><div class="metric-top"><span>حد توقف زیان روزانه</span><span class="metric-icon">◇</span></div><div class="metric-value">1.00%</div><div class="metric-foot">محدودیت پیکربندی‌شده</div></article>
   <article class="card"><div class="metric-top"><span>اجرای معاملات</span><span class="metric-icon">◉</span></div><div class="metric-value red">خاموش</div><div class="metric-foot">اتصال بروکر برقرار نیست</div></article>
  </div>
  <div class="content-grid">
   <article class="card"><div class="section-head"><h3>نمای تحلیلی بازار</h3><span class="pill">نمونه نمایشی</span></div>
    <div class="chart-wrap"><svg viewBox="0 0 700 210" preserveAspectRatio="none" aria-label="نمودار تزئینی نمونه"><defs><linearGradient id="area" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="#37d6a0" stop-opacity=".25"/><stop offset="1" stop-color="#37d6a0" stop-opacity="0"/></linearGradient></defs><g stroke="currentColor" opacity=".09"><path d="M0 35H700M0 85H700M0 135H700M0 185H700"/></g><path d="M0 155 C35 150 45 115 80 125 S125 160 160 130 S205 105 240 118 S285 70 320 92 S360 130 400 98 S450 115 480 72 S530 85 560 55 S610 95 640 45 S675 50 700 25 L700 210 L0 210Z" fill="url(#area)"/><path d="M0 155 C35 150 45 115 80 125 S125 160 160 130 S205 105 240 118 S285 70 320 92 S360 130 400 98 S450 115 480 72 S530 85 560 55 S610 95 640 45 S675 50 700 25" fill="none" stroke="#37d6a0" stroke-width="3" vector-effect="non-scaling-stroke"/></svg></div><div class="chart-labels"><span>09:00</span><span>11:00</span><span>13:00</span><span>15:00</span><span>17:00</span></div><div class="notice">این نمودار صرفاً نمونه رابط کاربری است و از قیمت یا داده بازار دریافت نشده است.</div>
   </article>
   <article class="card"><div class="section-head"><h3>وضعیت سیستم</h3><span class="pill ok">محیط امن</span></div><div class="signal"><div class="pair"><div class="coin">AI</div><div><b>موتور تحلیل</b><small>قابل استفاده در حالت آزمایشی</small></div></div><span class="pill ok">آماده</span></div><div class="signal"><div class="pair"><div class="coin">N</div><div><b>فیلتر اخبار</b><small>منبع زنده متصل نیست</small></div></div><span class="pill">محدود</span></div><div class="signal"><div class="pair"><div class="coin">MT</div><div><b>اتصال MT5</b><small>اتصال برقرار نشده</small></div></div><span class="pill">قطع</span></div><div class="signal"><div class="pair"><div class="coin">EX</div><div><b>اجرای سفارش</b><small>در این نسخه خاموش است</small></div></div><span class="pill">غیرفعال</span></div><div id="status" class="status">در حال دریافت وضعیت...</div></article>
  </div>
  <div class="card" style="margin-top:14px"><div class="section-head"><h3>کنترل اضطراری</h3><small>دسترسی محدود به مدیر و معامله‌گر</small></div><div class="actions"><button id="stop" class="danger" onclick="activateStop()">فعال‌سازی توقف اضطراری</button><button class="ghost" onclick="refreshStatus()">به‌روزرسانی وضعیت</button></div><div id="toast" class="status"></div></div>
 </section>
 <section id="page-signals" class="page"><div class="card"><div class="section-head"><h3>سیگنال‌های معاملاتی</h3><span class="pill">اتصال زنده موجود نیست</span></div><p class="eyebrow">پس از اتصال منبع داده و موتور تولید سیگنال، نقاط ورود، حد ضرر، اهداف سود و نسبت ریسک به بازده در این بخش نمایش داده می‌شوند.</p><div class="signal"><div class="pair"><div class="coin">Au</div><div><b>XAUUSD · طلا</b><small>نمونه نمایشی، نه سیگنال واقعی</small></div></div><span class="pill">بدون سیگنال زنده</span></div><div class="signal"><div class="pair"><div class="coin">€</div><div><b>EURUSD</b><small>منتظر اتصال بازار</small></div></div><span class="pill">بدون سیگنال زنده</span></div></div></section>
 <section id="page-news" class="page">
  <div class="card">
   <div class="section-head"><h3>نبض خبری بازار</h3><span class="pill" id="news-feed-status">فید خبری · متصل نیست</span></div>
   <div class="grid" style="margin-top:0">
    <article class="card"><div class="metric-top"><span>مثبت</span><span class="metric-icon">↗</span></div><div class="metric-value green" id="news-positive">0</div><div class="metric-foot">احساسات بازار</div></article>
    <article class="card"><div class="metric-top"><span>خنثی</span><span class="metric-icon">→</span></div><div class="metric-value" id="news-neutral">0</div><div class="metric-foot">احساسات بازار</div></article>
    <article class="card"><div class="metric-top"><span>منفی</span><span class="metric-icon">↘</span></div><div class="metric-value red" id="news-negative">0</div><div class="metric-foot">احساسات بازار</div></article>
    <article class="card"><div class="metric-top"><span>تعداد خبرهای در دسترس</span><span class="metric-icon">▤</span></div><div class="metric-value" id="news-count">0</div><div class="metric-foot">خبرهای تأییدشده</div></article>
   </div>
   <div class="actions" style="margin-top:16px"><input id="news-search" class="field" placeholder="جستجو در خبرها" oninput="renderNews()"><select id="news-category" class="field" onchange="renderNews()"><option value="all">همه دسته‌ها</option><option value="forex">فارکس</option><option value="gold">طلا</option><option value="macro">اقتصاد کلان</option><option value="central_banks">بانک‌های مرکزی</option><option value="economic_calendar">تقویم اقتصادی</option><option value="inflation">تورم و CPI</option><option value="employment">اشتغال و NFP</option><option value="analysis">تحلیل بازار</option></select><select id="news-impact" class="field" onchange="renderNews()"><option value="all">همه اهمیت‌ها</option><option value="high">زیاد</option><option value="medium">متوسط</option><option value="low">کم</option></select></div>
   <div id="news-list" style="margin-top:14px"><div class="notice">هنوز منبع خبری متصل نشده است.</div></div>
   <div class="notice">پس از اتصال منبع معتبر، خبرها همراه با تیتر، خلاصه، تحلیل، زمان انتشار، منبع و احساسات بازار نمایش داده می‌شوند.</div>
  </div>
 </section>
 <section id="page-performance" class="page">
  <div class="card">
   <div class="section-head"><h3>عملکرد سیگنال‌ها</h3><span class="pill" id="performance-status">تاریخچه معاملات متصل نیست</span></div>
   <div class="grid" style="margin-top:0">
    <article class="card"><div class="metric-top"><span>نرخ برد</span><span class="metric-icon">％</span></div><div class="metric-value" id="perf-win-rate">—</div><div class="metric-foot">فقط معاملات بسته‌شده</div></article>
    <article class="card"><div class="metric-top"><span>میانگین سود</span><span class="metric-icon">↗</span></div><div class="metric-value" id="perf-average">—</div><div class="metric-foot">سود خالص هر معامله</div></article>
    <article class="card"><div class="metric-top"><span>سود خالص</span><span class="metric-icon">◈</span></div><div class="metric-value" id="perf-net">—</div><div class="metric-foot">پس از هزینه‌ها</div></article>
    <article class="card"><div class="metric-top"><span>Profit Factor</span><span class="metric-icon">◇</span></div><div class="metric-value" id="perf-factor">—</div><div class="metric-foot">سود ناخالص تقسیم بر زیان ناخالص</div></article>
   </div>
   <div class="notice" id="performance-empty">برای محاسبه عملکرد، تاریخچه معاملات بسته‌شده و نتیجه خالص هر معامله باید متصل شود.</div>
  </div>
  <div class="content-grid">
   <article class="card"><div class="section-head"><h3>شاخص ترس و طمع</h3><span class="pill" id="fear-greed-status">داده کافی نیست</span></div>
    <div style="display:flex;align-items:center;justify-content:center;gap:22px;padding:24px 8px;flex-wrap:wrap">
     <div id="fear-greed-gauge" style="width:150px;height:150px;border-radius:50%;display:grid;place-items:center;background:conic-gradient(var(--line) 0deg 360deg)"><div style="width:116px;height:116px;border-radius:50%;background:var(--panel);display:grid;place-items:center;text-align:center"><b id="fear-greed-score" style="font-size:30px">—</b><small>0–100</small></div></div>
     <div><h3 id="fear-greed-label">در انتظار داده بازار</h3><p class="eyebrow">مومنتوم، پهنای بازار، نوسان و تقاضای دارایی امن</p></div>
    </div><div class="notice">شاخص فقط پس از دریافت مؤلفه‌های معتبر بازار محاسبه می‌شود؛ مقدار نمایشی یا حدسی نداریم.</div>
   </article>
   <article class="card"><div class="section-head"><h3>نقشه زنده بازار</h3><span class="pill" id="market-map-status">فید قیمت متصل نیست</span></div><div id="live-market-map" class="notice">با اتصال قیمت لحظه‌ای نمادها، نقشه تغییرات بازار اینجا نمایش داده می‌شود.</div></article>
  </div>
  <article class="card"><div class="section-head"><h3>نقشه حرارتی عملکرد سیگنال‌ها</h3><span class="pill">بر اساس سود خالص میانگین</span></div><div id="signal-heatmap" class="notice">پس از ثبت معاملات بسته‌شده، عملکرد مثبت و منفی هر نماد در این نقشه نمایش داده می‌شود.</div></article>
  <article class="card"><div class="section-head"><h3>جدول رتبه‌بندی نمادها</h3><span class="eyebrow">مرتب‌شده بر اساس میانگین سود</span></div>
   <div class="table-wrap"><table class="data-table"><thead><tr><th>رتبه</th><th>نماد</th><th>تعداد معاملات</th><th>نرخ برد</th><th>میانگین سود</th><th>سود خالص</th></tr></thead><tbody id="symbol-ranking"><tr><td colspan="6">هنوز تاریخچه معاملات متصل نشده است.</td></tr></tbody></table></div>
  </article>
 </section>

 <section id="page-mgx" class="page">
  <div class="card">
   <div class="section-head"><h3>دفتر هوشمندی و ممیزی MGX</h3><span class="pill" id="mgx-chain-status">در حال بررسی زنجیره</span></div>
   <p class="eyebrow">نمای فقط‌خواندنی از خروجی سرویس‌های پژوهشی و کنترل ریسک. این دفتر سفارش معاملاتی ثبت یا اجرا نمی‌کند.</p>
   <div class="grid" style="margin-top:0">
    <article class="card"><div class="metric-top"><span>دفتر محلی</span><span class="metric-icon">▤</span></div><div class="metric-value" id="mgx-storage-status">—</div><div class="metric-foot">SQLite محلی</div></article>
    <article class="card"><div class="metric-top"><span>احراز هویت سازمانی</span><span class="metric-icon">♙</span></div><div class="metric-value" id="mgx-identity-status">—</div><div class="metric-foot">MFA / IdP مستقل</div></article>
    <article class="card"><div class="metric-top"><span>تأیید امضاشده مالک</span><span class="metric-icon">⌑</span></div><div class="metric-value" id="mgx-approval-status">—</div><div class="metric-foot">مجوز حساس و امضاشده</div></article>
    <article class="card"><div class="metric-top"><span>اجرای زنده</span><span class="metric-icon">⛨</span></div><div class="metric-value" id="mgx-live-status">—</div><div class="metric-foot">همیشه غیرفعال</div></article>
   </div>
   <div class="actions" style="margin-top:14px"><button class="ghost" onclick="loadMgx()">بازخوانی دفتر</button><span class="eyebrow" id="mgx-head-hash">هش سر دفتر: —</span></div>
   <div id="mgx-event-list" style="margin-top:14px"><div class="notice">در انتظار دریافت رویدادهای پژوهشی…</div></div>
  </div>
  <article class="card" style="margin-top:14px">
   <div class="section-head"><h3>اتاق فکر مرکزی OMNIBRAIN</h3><span class="pill">پژوهش و هماهنگی</span></div>
   <div class="grid" style="margin-top:0">
    <article class="card"><div class="metric-top"><span>میزهای تخصصی</span></div><div class="metric-value" id="omnibrain-desk-count">—</div></article>
    <article class="card"><div class="metric-top"><span>پرونده‌های پژوهشی ثبت‌شده</span></div><div class="metric-value" id="omnibrain-run-count">—</div></article>
    <article class="card"><div class="metric-top"><span>خروجی‌های میزها</span></div><div class="metric-value" id="omnibrain-output-count">—</div></article>
    <article class="card"><div class="metric-top"><span>پیش‌بینی‌های حل‌شده</span></div><div class="metric-value" id="omnibrain-forecast-status">—</div></article>
    <article class="card"><div class="metric-top"><span>وضعیت میزهای کاری</span></div><div class="metric-value" id="omnibrain-task-status">—</div></article>
   </div>
   <div class="actions"><button class="ghost" onclick="loadOmniBrain()">بازخوانی OMNIBRAIN</button><span class="eyebrow" id="omnibrain-safety-status">معاملات زنده غیرفعال</span></div>
   <div class="section-head"><h3>۲۴ میز فرماندهی تخصصی</h3><span class="eyebrow">مالکیت از دپارتمان‌های اصلی MGX</span></div>
   <div id="omnibrain-desk-registry" class="modules"><div class="notice">در حال دریافت فهرست میزها…</div></div>
  </article>
 </section>
 <section id="page-analysis" class="page"><div class="card"><div class="section-head"><h3>تحلیل چندتایم‌فریمی</h3><span class="pill">در انتظار داده بازار</span></div><div class="modules"><div class="module"><b>ساختار قیمت</b><small>Market Structure</small></div><div class="module"><b>SMC / ICT</b><small>مفاهیم نقدینگی و نواحی</small></div><div class="module"><b>رژیم بازار</b><small>تشخیص روند و نوسان</small></div></div><div class="notice">تا زمان اتصال فید معتبر قیمت، هیچ تحلیل یا جهت بازار به‌عنوان نتیجه زنده ارائه نمی‌شود.</div></div></section>
 <section id="page-simulator" class="page"><div class="card"><div class="section-head"><h3>شبیه‌ساز تصمیم</h3><span class="pill">آزمایشی</span></div><p class="eyebrow">این ابزار صرفاً منطق محافظتی را در شرایط نمونه نشان می‌دهد.</p><div class="actions"><select class="field" id="symbol"><option>XAUUSD</option><option>EURUSD</option><option>GBPUSD</option><option>USDJPY</option></select><button class="primary" onclick="preview()">اجرای پیش‌نمایش</button></div><div id="preview" class="status">برای شروع، نماد را انتخاب کنید.</div></div></section>
 <section id="page-modules" class="page"><div class="card"><div class="section-head"><h3>ماژول‌های هوش مصنوعی</h3><span class="pill">نمای معماری</span></div><div class="modules"><div class="module"><b>Market Scanner</b><small>اسکن نمادها و شرایط بازار</small></div><div class="module"><b>News Guard</b><small>فیلتر رویدادهای خبری</small></div><div class="module"><b>Adaptive AI</b><small>انتخاب رژیم و استراتژی</small></div><div class="module"><b>Ensemble AI</b><small>ترکیب مدل‌های تحلیلی</small></div><div class="module"><b>Smart Exit</b><small>مدیریت خروج و اهداف</small></div><div class="module"><b>Risk Manager</b><small>کنترل سرمایه و محدودیت‌ها</small></div></div></div></section>
 <section id="page-ftmo" class="page">
  <div class="card"><div class="section-head"><h3>مدیریت حساب‌های FTMO</h3><span class="pill">ثبت چند حساب</span></div>
   <p class="eyebrow">برای هر حساب، محصول، مرحله و نوع حساب را جداگانه ثبت کن. رمز ورود MT5 یا رمز FTMO را وارد نکن.</p>
   <form id="ftmo-account-form" onsubmit="saveFtmoAccount(event)" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:10px">
    <input class="field" id="ftmo-label" placeholder="نام دلخواه حساب" required maxlength="80"><input class="field" id="ftmo-number" placeholder="شماره حساب (اختیاری)" maxlength="80">
    <select class="field" id="ftmo-product" required onchange="refreshFtmoOptions()"><option value="">انتخاب محصول</option></select>
    <select class="field" id="ftmo-phase" required><option value="">انتخاب مرحله</option></select><select class="field" id="ftmo-type" required><option value="">نوع حساب معاملاتی</option></select>
    <select class="field" id="ftmo-platform"><option value="mt5">MetaTrader 5</option><option value="mt4">MetaTrader 4</option><option value="ctrader">cTrader</option><option value="tradingview">TradingView</option><option value="other">سایر</option></select>
    <input class="field" id="ftmo-capital" type="number" min="1" max="100000000" step="any" placeholder="سرمایه اولیه" required>
    <select class="field" id="ftmo-currency"><option>USD</option><option>EUR</option><option>GBP</option><option>CHF</option><option>CZK</option><option>CAD</option><option>AUD</option></select><button class="primary" type="submit">＋ افزودن حساب</button>
   </form><div id="ftmo-message" class="status" aria-live="polite"></div>
  </div>
  <div class="card" style="margin-top:14px"><div class="section-head"><h3>حساب‌های ثبت‌شده</h3><button class="ghost" onclick="loadFtmoAccounts()">بروزرسانی</button></div><div id="ftmo-account-list" class="status">در حال دریافت...</div></div>
  <div class="card" style="margin-top:14px">
   <div class="section-head"><h3>جست‌وجوی بروکر و سرورهای MT4 / MT5</h3><span class="pill">Demo / Live</span></div>
   <p class="eyebrow">نام بروکر را جست‌وجو کن؛ سرور دقیق Demo یا Live را انتخاب یا ثبت کن. پیشنهادهای ثبت‌شده فقط برای حساب کاربری خودت ذخیره می‌شوند.</p>
   <form id="broker-server-form" onsubmit="saveBrokerServer(event)" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:10px">
    <input class="field" id="broker-search" list="broker-suggestions" placeholder="جست‌وجوی نام بروکر..." autocomplete="off" required maxlength="100" oninput="searchBrokerNames()" onchange="loadBrokerServers()">
    <datalist id="broker-suggestions"></datalist>
    <select class="field" id="broker-platform" onchange="loadBrokerServers()"><option value="mt5">MetaTrader 5</option><option value="mt4">MetaTrader 4</option></select>
    <select class="field" id="broker-environment" onchange="loadBrokerServers()"><option value="demo">Demo (آزمایشی)</option><option value="live">Live (واقعی)</option></select>
    <input class="field" id="broker-server-search" list="broker-server-suggestions" placeholder="نام دقیق سرور بروکر..." autocomplete="off" required maxlength="160">
    <datalist id="broker-server-suggestions"></datalist>
    <button class="primary" type="submit">＋ ذخیره سرور</button>
   </form>
   <div id="broker-directory-message" class="status" aria-live="polite"></div>
   <div id="broker-server-list" class="status">برای دیدن پیشنهادهای سرور، بروکر را جست‌وجو کن.</div>
  </div>
  <div class="notice">این بخش فعلاً مشخصات حساب را ذخیره می‌کند؛ اتصال زنده MT5 و ارسال سفارش هنوز فعال نیست.</div>
 </section>
 <section id="page-mobile" class="page"><div class="card"><div class="section-head"><h3>جفت‌سازی موبایل</h3><span class="pill">فقط خواندنی · mobile:read</span></div><p class="eyebrow">QR را با اپ MGX Mobile اسکن کنید. کد یک‌بارمصرف است و حداکثر ۱۲۰ ثانیه اعتبار دارد. گوشی فقط وضعیت را می‌بیند و هیچ فرمان معاملاتی یا کنترلی ندارد.</p><div class="actions"><button class="primary" id="mobile-pair-btn" onclick="createMobilePairing()">ساخت QR جدید</button><button class="ghost" onclick="cancelMobilePairing()">لغو QR</button></div><div id="mobile-qr-box" class="status" hidden><img id="mobile-qr-img" alt="MGX pairing QR" width="264" height="264" style="background:#fff;border-radius:12px;padding:8px;image-rendering:pixelated"><div id="mobile-qr-count" class="eyebrow"></div><div id="mobile-qr-gw" class="eyebrow" dir="ltr"></div></div><div id="mobile-pair-msg" class="status"></div></div><div class="card"><div class="section-head"><h3>گوشی‌های جفت‌شده</h3><button class="ghost" onclick="loadMobileDevices()">به‌روزرسانی</button></div><div id="mobile-devices" class="status"></div></div></section>
 <section id="page-users" class="page"><div class="card"><div class="section-head"><h3>مدیریت کاربران</h3><span class="pill">مدیر سیستم</span></div><div class="actions"><input class="field" id="new-username" placeholder="نام کاربری"><input class="field" id="new-password" type="password" autocomplete="new-password" placeholder="رمز حداقل ۱۴ نویسه"><select class="field" id="new-role"><option value="trader">معامله‌گر</option><option value="analyst">تحلیل‌گر</option><option value="viewer">فقط مشاهده</option></select><button class="primary" onclick="createUser()">ایجاد کاربر</button></div><div id="users-list" class="status"></div></div></section>
 <footer>Forex AI Hybrid Scalper · ابزار تحلیلی و آموزشی. داده زنده، تقویم اقتصادی معتبر، اتصال بروکر و ارسال سفارش در این نسخه فعال نیست. نمودارها و مقادیر نمونه صرفاً برای نمایش رابط کاربری هستند. معامله‌گری ریسک بالایی دارد.</footer>
</main></div>
<script>
const I18N = __I18N_CATALOG__;
let activeLocale = "fa";
function t(source){return (I18N[source]&&I18N[source][activeLocale])||source;}
const originalTextNodes=new WeakMap();
function applyLanguage(locale){activeLocale=["fa","en","ar","tr"].includes(locale)?locale:"fa";const rtl=["fa","ar"].includes(activeLocale);document.documentElement.lang=activeLocale;document.documentElement.dir=rtl?"rtl":"ltr";["language-select","login-language"].forEach(id=>{const select=document.getElementById(id);if(select)select.value=activeLocale;});const walker=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);let node;while(node=walker.nextNode()){if(!node.parentElement||["SCRIPT","STYLE"].includes(node.parentElement.tagName))continue;if(!originalTextNodes.has(node))originalTextNodes.set(node,node.nodeValue);const original=originalTextNodes.get(node);const trimmed=original.trim();if(!trimmed)continue;const translated=t(trimmed);node.nodeValue=original.replace(trimmed,translated);}
 document.querySelectorAll("[placeholder],[title],[aria-label]").forEach(el=>{for(const attr of ["placeholder","title","aria-label"]){if(!el.hasAttribute(attr))continue;const key="i18n"+attr[0].toUpperCase()+attr.slice(1);if(!el.dataset[key])el.dataset[key]=el.getAttribute(attr);el.setAttribute(attr,t(el.dataset[key]));}});
 const title=document.getElementById("page-title");if(title&&currentPage)title.textContent=t(pageTitles[currentPage]);const crumb=document.getElementById("crumb");if(crumb&&currentPage)crumb.textContent=t(pageTitles[currentPage]);try{localStorage.setItem("forexai-locale",activeLocale);}catch(e){} }
function setLanguage(locale){applyLanguage(locale);if(currentUser){document.getElementById("role-label").textContent=t("نقش: ")+t(currentUser.role);refreshStatus();if(currentPage==="news")loadNews();if(currentPage==="performance")loadPerformance();if(currentPage==="mgx")loadMgx();if(currentPage==="users")loadUsers();}}
let currentPage="overview";
const pageTitles={performance:"عملکرد و نبض بازار",mgx:"دفتر هوشمندی MGX",news:"اخبار بازار",overview:"داشبورد معاملاتی",signals:"سیگنال‌های معاملاتی",analysis:"تحلیل بازار",simulator:"شبیه‌ساز تصمیم",modules:"ماژول‌های هوش مصنوعی",ftmo:"حساب‌های FTMO",users:"مدیریت کاربران",mobile:"جفت‌سازی موبایل"};
let csrfToken='',currentUser=null;
async function api(path,options={}){const headers=Object.assign({"X-UI-Language":activeLocale},options.headers||{});if(options.method&&options.method!=='GET')headers['X-CSRF-Token']=csrfToken;return fetch(path,Object.assign({credentials:'same-origin'},options,{headers}));}
async function login(){const msg=document.getElementById('login-message');try{const r=await fetch('/api/auth/login',{method:'POST',headers:{'Content-Type':'application/json','X-UI-Language':activeLocale},body:JSON.stringify({username:document.getElementById('login-user').value,password:document.getElementById('login-pass').value})});const d=await r.json();if(!r.ok)throw Error(t('ورود ناموفق بود')+(d.detail?' · '+d.detail:''));csrfToken=d.csrf_token;document.getElementById('login-pass').value='';showApp(d.user);}catch(e){msg.textContent=e.message;}}
function showApp(user){currentUser=user;document.getElementById('login-screen').hidden=true;document.getElementById('app-shell').hidden=false;document.getElementById('account-label').textContent=user.username;document.getElementById('role-label').textContent=t('نقش: ')+t(user.role);document.getElementById('avatar').textContent=(user.username||'U').slice(0,1).toUpperCase();document.getElementById('users-nav').hidden=user.role!=='admin';document.getElementById('mobile-nav').hidden=user.role!=='admin';refreshStatus();loadFtmoProducts();loadFtmoAccounts();if(user.role==='admin')loadUsers();}
async function restoreSession(){try{const r=await fetch('/api/auth/me',{credentials:'same-origin'});if(!r.ok)return;const d=await r.json();csrfToken=d.csrf_token;showApp(d.user);}catch(e){}}
function goPage(name,button){currentPage=name;if((name==='users'||name==='mobile')&&(!currentUser||currentUser.role!=='admin'))return;document.querySelectorAll('.page').forEach(p=>p.classList.remove('active'));document.getElementById('page-'+name).classList.add('active');document.querySelectorAll('.nav button').forEach(b=>b.classList.remove('active'));if(button)button.classList.add('active');if(name==='news')loadNews();if(name==='mobile')loadMobileDevices();if(name==='performance')loadPerformance();if(name==='mgx')loadMgx();if(name==='ftmo'){loadFtmoProducts();loadFtmoAccounts();}document.getElementById('page-title').textContent=t(pageTitles[name]);document.getElementById('crumb').textContent=t(pageTitles[name]);}
function toggleTheme(){document.documentElement.classList.toggle('light');}
async function logout(){try{await api('/api/auth/logout',{method:'POST'});}finally{csrfToken='';location.reload();}}
let brokerSearchTimer=null;
async function searchBrokerNames(){
 const input=document.getElementById('broker-search');const q=input.value.trim();
 clearTimeout(brokerSearchTimer);
 brokerSearchTimer=setTimeout(async()=>{try{
  const r=await fetch('/api/brokers/search?q='+encodeURIComponent(q),{headers:{'X-UI-Language':activeLocale}});
  const d=await r.json();if(!r.ok)throw Error(d.detail||'خطا');
  const list=document.getElementById('broker-suggestions');list.replaceChildren();
  (d.brokers||[]).forEach(b=>{const o=document.createElement('option');o.value=b.name;list.appendChild(o);});
 }catch(e){document.getElementById('broker-directory-message').textContent=e.message;}},120);
}
async function loadBrokerServers(){
 const broker=document.getElementById('broker-search').value.trim();const platform=document.getElementById('broker-platform').value;const environment=document.getElementById('broker-environment').value;
 const list=document.getElementById('broker-server-suggestions');const view=document.getElementById('broker-server-list');
 list.replaceChildren();if(!broker){view.textContent='ابتدا نام بروکر را جست‌وجو کن.';return;}
 try{
  const url='/api/brokers/servers?broker='+encodeURIComponent(broker)+'&platform='+platform+'&environment='+environment;
  const r=await fetch(url,{headers:{'X-UI-Language':activeLocale}});const d=await r.json();if(!r.ok)throw Error(d.detail||'خطا');
  (d.servers||[]).forEach(server=>{const o=document.createElement('option');o.value=server.server_name;list.appendChild(o);});
  view.textContent=d.servers&&d.servers.length?'سرورهای ذخیره‌شده '+(environment==='demo'?'آزمایشی':'واقعی')+': '+d.servers.map(x=>x.server_name).join(' · '):'هنوز سروری برای این بروکر و نوع حساب ذخیره نشده؛ نام دقیق را از پنل بروکر وارد و ذخیره کن.';
 }catch(e){view.textContent=e.message;}
}
async function saveBrokerServer(e){
 e.preventDefault();const msg=document.getElementById('broker-directory-message');
 const payload={broker_name:document.getElementById('broker-search').value.trim(),platform:document.getElementById('broker-platform').value,environment:document.getElementById('broker-environment').value,server_name:document.getElementById('broker-server-search').value.trim()};
 try{
  const r=await api('/api/brokers/servers',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
  const d=await r.json();if(!r.ok)throw Error(d.detail||'ذخیره سرور ناموفق بود');
  msg.textContent='سرور ذخیره شد و از این پس در پیشنهادهای همین بروکر نمایش داده می‌شود.';
  document.getElementById('broker-server-search').value='';await searchBrokerNames();await loadBrokerServers();
 }catch(err){msg.textContent='خطا: '+err.message;}
}
let ftmoProducts={};
const ftmoLabels={cfd_1_step:"FTMO Challenge 1-Step",cfd_2_step:"FTMO Challenge 2-Step",cfd_instant:"FTMO Instant",futures:"FTMO Futures",free_trial:"Free Trial"};
const ftmoPhaseLabels={challenge:"Challenge",verification:"Verification",funded:"FTMO Account / Funded",instant:"Instant Account",evaluation:"Evaluation",sim_funded:"Sim-Funded",trial:"Free Trial"};
const ftmoTypeLabels={standard:"Standard",swing:"Swing",growth:"Growth",classic:"Classic"};
async function loadFtmoProducts(){try{const r=await fetch('/api/ftmo/products',{headers:{'X-UI-Language':activeLocale}});const d=await r.json();if(!r.ok)throw Error(d.detail||'خطا');ftmoProducts=d.products||{};const s=document.getElementById('ftmo-product');if(s.options.length<=1)Object.entries(ftmoProducts).forEach(([k,p])=>{const o=document.createElement('option');o.value=k;o.textContent=ftmoLabels[k]||p.label;s.appendChild(o);});refreshFtmoOptions();}catch(e){document.getElementById('ftmo-message').textContent=e.message;}}
function refreshFtmoOptions(){const spec=ftmoProducts[document.getElementById('ftmo-product').value]||{phases:[],account_types:[]};const p=document.getElementById('ftmo-phase'),t=document.getElementById('ftmo-type');p.replaceChildren();t.replaceChildren();const p0=document.createElement('option');p0.value='';p0.textContent='انتخاب مرحله';p.appendChild(p0);spec.phases.forEach(v=>{const o=document.createElement('option');o.value=v;o.textContent=ftmoPhaseLabels[v]||v;p.appendChild(o);});const t0=document.createElement('option');t0.value='';t0.textContent='نوع حساب معاملاتی';t.appendChild(t0);spec.account_types.forEach(v=>{const o=document.createElement('option');o.value=v;o.textContent=ftmoTypeLabels[v]||v;t.appendChild(o);});}
async function saveFtmoAccount(e){e.preventDefault();const msg=document.getElementById('ftmo-message');const payload={label:document.getElementById('ftmo-label').value,account_number:document.getElementById('ftmo-number').value||null,product:document.getElementById('ftmo-product').value,phase:document.getElementById('ftmo-phase').value,account_type:document.getElementById('ftmo-type').value,platform:document.getElementById('ftmo-platform').value,initial_capital:Number(document.getElementById('ftmo-capital').value),currency:document.getElementById('ftmo-currency').value};try{const r=await api('/api/ftmo/accounts',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});const d=await r.json();if(!r.ok)throw Error(d.detail||'ثبت حساب ناموفق بود');msg.textContent='حساب با موفقیت ثبت شد.';document.getElementById('ftmo-account-form').reset();refreshFtmoOptions();await loadFtmoAccounts();}catch(e){msg.textContent='خطا: '+e.message;}}
async function loadFtmoAccounts(){const el=document.getElementById('ftmo-account-list');if(!el)return;try{const r=await fetch('/api/ftmo/accounts',{headers:{'X-UI-Language':activeLocale}});const d=await r.json();if(!r.ok)throw Error(d.detail||'خطا');el.replaceChildren();if(!d.accounts.length){el.textContent='هنوز حسابی ثبت نشده است.';return;}d.accounts.forEach(a=>{const row=document.createElement('div');row.className='user-row';const info=document.createElement('span');info.textContent=a.label+' · '+(ftmoLabels[a.product]||a.product)+' · '+(ftmoPhaseLabels[a.phase]||a.phase)+' · '+(ftmoTypeLabels[a.account_type]||a.account_type)+' · '+Number(a.initial_capital).toLocaleString(activeLocale)+' '+a.currency+(a.account_number?' · #'+a.account_number:'')+' · '+a.platform;const badge=document.createElement('span');badge.className='pill'+(a.active?' ok':'');badge.textContent=a.active?'فعال':'غیرفعال';row.append(info,badge);el.appendChild(row);});}catch(e){el.textContent=e.message;}}
let mobileTimer=null;
function mobileCountdown(exp){clearInterval(mobileTimer);const box=document.getElementById('mobile-qr-box'),c=document.getElementById('mobile-qr-count');const tick=()=>{const left=Math.max(0,exp-Math.floor(Date.now()/1000));c.textContent=t('اعتبار QR: ')+left+t(' ثانیه');if(left<=0){clearInterval(mobileTimer);box.hidden=true;document.getElementById('mobile-qr-img').removeAttribute('src');document.getElementById('mobile-pair-msg').textContent=t('QR منقضی شد؛ برای جفت‌سازی، QR جدید بسازید.');loadMobileDevices();}};tick();mobileTimer=setInterval(tick,1000);}
async function createMobilePairing(){const msg=document.getElementById('mobile-pair-msg');msg.textContent='';try{const r=await api('/api/mobile/pairing-sessions',{method:'POST'});const d=await r.json();if(!r.ok)throw Error(d.detail==='mobile_gateway_not_configured'?t('درگاه LAN موبایل هنوز اجرا یا تنظیم نشده است (mobile_gateway).'):(d.detail||'خطا'));document.getElementById('mobile-qr-img').src='data:image/png;base64,'+d.qr_png_base64;document.getElementById('mobile-qr-gw').textContent=d.gateway.host+':'+d.gateway.port+' · TLS '+d.gateway.fp.slice(0,16)+'…';document.getElementById('mobile-qr-box').hidden=false;mobileCountdown(d.expires_at);}catch(e){msg.textContent=e.message;}}
async function cancelMobilePairing(){try{await api('/api/mobile/pairing-sessions',{method:'DELETE'});}finally{clearInterval(mobileTimer);document.getElementById('mobile-qr-box').hidden=true;document.getElementById('mobile-qr-img').removeAttribute('src');document.getElementById('mobile-pair-msg').textContent=t('QR لغو شد.');}}
async function loadMobileDevices(){const el=document.getElementById('mobile-devices');try{const r=await fetch('/api/mobile/devices',{headers:{'X-UI-Language':activeLocale}});const d=await r.json();if(!r.ok)throw Error(d.detail||'خطا');el.replaceChildren();if(!d.devices.length){el.textContent=t('هنوز گوشی‌ای جفت نشده است.');return;}d.devices.forEach(x=>{const row=document.createElement('div');row.className='user-row';const label=document.createElement('span');const seen=x.last_seen_at?new Date(x.last_seen_at*1000).toLocaleString():'—';label.textContent=x.device_name+' · '+x.device_id+' · '+t(x.state)+' · '+t('آخرین دسترسی: ')+seen;row.appendChild(label);if(x.state==='ACTIVE'){const b=document.createElement('button');b.className='ghost';b.textContent=t('لغو دسترسی');b.onclick=()=>revokeMobileDevice(x.device_id);row.appendChild(b);}el.appendChild(row);});}catch(e){el.textContent=e.message;}}
async function revokeMobileDevice(id){if(!confirm(t('دسترسی این گوشی لغو شود؟')))return;try{const r=await api('/api/mobile/devices/'+encodeURIComponent(id),{method:'DELETE'});const d=await r.json();if(!r.ok)throw Error(d.detail||'خطا');}catch(e){document.getElementById('mobile-devices').textContent=e.message;return;}loadMobileDevices();}
async function loadUsers(){const el=document.getElementById('users-list');try{const r=await fetch('/api/users',{headers:{'X-UI-Language':activeLocale}});const d=await r.json();if(!r.ok)throw Error(d.detail||'خطا');el.replaceChildren();d.users.forEach(u=>{const row=document.createElement('div');row.className='user-row';const label=document.createElement('span');label.textContent=u.username+' · '+t(u.role)+' · '+(u.active?t('فعال'):t('غیرفعال'));row.appendChild(label);if(u.role!=='admin'){const b=document.createElement('button');b.className='ghost';b.textContent=u.active?t('غیرفعال‌کردن'):t('فعال‌کردن');b.onclick=()=>setUserActive(u.id,!u.active);row.appendChild(b);}el.appendChild(row);});}catch(e){el.textContent=e.message;}}
async function createUser(){try{const r=await api('/api/users',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({username:document.getElementById('new-username').value,password:document.getElementById('new-password').value,role:document.getElementById('new-role').value})});const d=await r.json();if(!r.ok)throw Error(d.detail||'خطا');document.getElementById('new-password').value='';await loadUsers();}catch(e){document.getElementById('users-list').textContent=e.message;}}
async function setUserActive(id,active){try{const r=await api('/api/users/'+id+'/active?active='+active,{method:'PATCH'});const d=await r.json();if(!r.ok)throw Error(d.detail||'خطا');await loadUsers();}catch(e){document.getElementById('users-list').textContent=e.message;}}
async function refreshStatus(){const el=document.getElementById('status');try{const r=await fetch('/api/status',{headers:{'X-UI-Language':activeLocale}});if(!r.ok)throw Error('HTTP '+r.status);const d=await r.json();el.textContent=t('توقف اضطراری: ')+(d.emergency_stop?t('فعال'):t('غیرفعال'))+' · '+t('فیلتر خبر: ')+(d.news_filter_enabled?t('روشن'):t('خاموش'))+' · MT5: '+t('متصل نیست')+' · '+t('اجرای واقعی: غیرفعال');}catch(e){el.textContent=t('وضعیت سرویس دریافت نشد: ')+e.message;}}
async function activateStop(){const b=document.getElementById('stop'),toastEl=document.getElementById('toast');b.disabled=true;try{const r=await api('/api/emergency-stop',{method:'POST'});if(!r.ok)throw Error('HTTP '+r.status);toastEl.textContent=t('قفل توقف اضطراری فعال شد.');await refreshStatus();}catch(e){toastEl.textContent=t('خطا: ')+e.message;}finally{b.disabled=false;}}
async function preview(){const s=document.getElementById('symbol').value,el=document.getElementById('preview');try{const r=await fetch('/api/decision-preview?symbol='+encodeURIComponent(s),{headers:{'X-UI-Language':activeLocale}});const d=await r.json();if(!r.ok)throw Error(d.detail||'خطا');el.textContent=s+' · '+t('رژیم: ')+d.regime+' · '+t('استراتژی: ')+d.strategy+' · '+t('مجوز اجرا: خیر')+' · '+d.guard_reason+' · '+t('پیش‌نمایش غیرزنده');}catch(e){el.textContent=t('پیش‌نمایش در دسترس نیست: ')+e.message;}}
async function loadMgx(){
 const list=document.getElementById("mgx-event-list");
 const chain=document.getElementById("mgx-chain-status");
 loadOmniBrain();
 try{
  const [rr,er]=await Promise.all([api("/api/mgx/readiness"),api("/api/mgx/events?limit=100")]);
  const readiness=await rr.json(),data=await er.json();
  if(!rr.ok)throw Error(readiness.detail||"Readiness unavailable");
  if(!er.ok)throw Error(data.detail||"Event journal unavailable");
  const set=(id,value)=>{const el=document.getElementById(id);if(el)el.textContent=value??"—";};
  set("mgx-storage-status",readiness.local_journal==="ready"?"آماده":"غیرفعال");
  set("mgx-identity-status",readiness.authentication_provider==="not_integrated"?"تکمیل‌نشده":"متصل");
  set("mgx-approval-status",readiness.signed_owner_approvals==="not_integrated"?"تکمیل‌نشده":"متصل");
  set("mgx-live-status",readiness.live_trading===false?"غیرفعال":"نامشخص");
  set("mgx-head-hash","هش سر دفتر: "+(data.head_hash||"—"));
  chain.textContent=data.chain_valid?"زنجیره هش معتبر":"هشدار: اعتبار زنجیره تأیید نشد";
  list.replaceChildren();
  if(!Array.isArray(data.events)||!data.events.length){
   const empty=document.createElement("div");empty.className="notice";empty.textContent="هنوز رویداد پژوهشی ثبت نشده است.";list.appendChild(empty);return;
  }
  data.events.slice().reverse().forEach(event=>{
   const card=document.createElement("article");card.className="card";card.style.marginBottom="10px";
   const head=document.createElement("div");head.className="section-head";
   const title=document.createElement("b");title.textContent=event.event_type+" · "+event.subject_id;
   const seq=document.createElement("span");seq.className="pill";seq.textContent="#"+event.sequence;head.append(title,seq);
   const meta=document.createElement("div");meta.className="eyebrow";meta.textContent=[event.recorded_at_utc,event.actor_ref,event.event_id].filter(Boolean).join(" · ");
   const payload=document.createElement("pre");payload.style.whiteSpace="pre-wrap";payload.style.overflowWrap="anywhere";payload.textContent=JSON.stringify(event.payload,null,2).slice(0,2400);
   const hash=document.createElement("small");hash.className="eyebrow";hash.textContent="SHA-256: "+event.event_hash;
   card.append(head,meta,payload,hash);list.appendChild(card);
  });
 }catch(e){
  chain.textContent="دفتر در دسترس نیست";
  list.replaceChildren();const err=document.createElement("div");err.className="notice";err.textContent="خطا در خواندن دفتر MGX: "+e.message;list.appendChild(err);
 }
}
async function loadOmniBrain(){
 const registryEl=document.getElementById("omnibrain-desk-registry");
 try{
  const [sr,rr]=await Promise.all([api("/api/mgx/omnibrain/registry"),api("/api/mgx/omnibrain/dashboard")]);
  const registry=await sr.json(),summary=await rr.json();
  if(!sr.ok)throw Error(registry.detail||"Registry unavailable");
  if(!rr.ok)throw Error(summary.detail||"Dashboard unavailable");
  const set=(id,value)=>{const el=document.getElementById(id);if(el)el.textContent=String(value??"—");};
  set("omnibrain-desk-count",summary.registry?.desk_count??registry.desks?.length??0);
  set("omnibrain-run-count",summary.run_count??0);
  set("omnibrain-output-count",summary.desk_output_count??0);
  const fm=summary.forecast_metrics||{};
  set("omnibrain-forecast-status",(fm.resolved_count??0)+" / "+(fm.forecast_count??0));
  const tc=summary.task_counts||{};
  set("omnibrain-task-status","در انتظار "+(tc.PENDING??0)+" · در حال انجام "+(tc.IN_PROGRESS??0)+" · مسدود "+(tc.BLOCKED??0)+" · تکمیل "+(tc.COMPLETED??0));
  set("omnibrain-safety-status",summary.execution_allowed===false&&summary.live_trading===false?"معاملات و اجرای زنده غیرفعال":"وضعیت ایمنی نامشخص");
  registryEl.replaceChildren();
  (registry.desks||[]).forEach(d=>{
   const card=document.createElement("article");card.className="module";
   const name=document.createElement("b");name.textContent=d.desk_id+" · "+d.name;
   const owner=document.createElement("small");owner.textContent="مالک اصلی: "+d.primary_department_id;
   const mandate=document.createElement("small");mandate.textContent=d.mandate;
   card.append(name,owner,mandate);registryEl.appendChild(card);
  });
 }catch(e){
  registryEl.replaceChildren();const err=document.createElement("div");err.className="notice";
  err.textContent="خطا در دریافت وضعیت OMNIBRAIN: "+e.message;registryEl.appendChild(err);
 }
}
async function loadPerformance(){
 try{
  const r=await fetch("/api/analytics/overview",{headers:{"X-UI-Language":activeLocale}});
  const d=await r.json();if(!r.ok)throw Error(d.detail||"");
  const p=d.signal_performance||{},available=!!p.available;
  document.getElementById("performance-status").textContent=t(available?"آمار آماده است":"تاریخچه معاملات متصل نیست");
  document.getElementById("perf-win-rate").textContent=available?p.win_rate_pct+"%":"—";
  document.getElementById("perf-average").textContent=available?formatMetric(p.average_profit):"—";
  document.getElementById("perf-net").textContent=available?formatMetric(p.net_profit):"—";
  document.getElementById("perf-factor").textContent=available?(p.profit_factor==="inf"?"∞":p.profit_factor):"—";
  document.getElementById("performance-empty").hidden=available;
  const fg=d.fear_greed||{};
  document.getElementById("fear-greed-status").textContent=t(fg.available?"شاخص محاسبه شد":"داده کافی نیست");
  document.getElementById("fear-greed-score").textContent=fg.available?fg.score:"—";
  document.getElementById("fear-greed-label").textContent=fg.available?t(fg.label):t("در انتظار داده بازار");
  if(fg.available)document.getElementById("fear-greed-gauge").style.background="conic-gradient(var(--green) "+(fg.score*3.6)+"deg,var(--line) 0deg)";
  document.getElementById("market-map-status").textContent=t(d.market_data_status==="not_connected"?"فید قیمت متصل نیست":"بازار زنده");
  renderMarketMap(d.market_heatmap||[]);renderSignalHeatmap(p.heatmap||[]);renderSymbolRanking(p.symbols||[]);
 }catch(e){document.getElementById("performance-empty").textContent=t("خطا: ")+e.message;}
}
function formatMetric(v){if(v===null||v===undefined)return "—";return new Intl.NumberFormat(activeLocale,{maximumFractionDigits:4}).format(v);}
function renderMarketMap(rows){
 const el=document.getElementById("live-market-map");el.replaceChildren();
 if(!rows.length){el.textContent=t("با اتصال قیمت لحظه‌ای نمادها، نقشه تغییرات بازار اینجا نمایش داده می‌شود.");return;}
 rows.forEach(row=>{const item=document.createElement("span");item.className="module";item.style.display="inline-flex";item.style.flexDirection="column";item.style.margin="4px";item.style.minWidth="112px";item.style.padding="16px";item.style.background=row.direction==="up"?"#16a34a22":row.direction==="down"?"#ef444422":"var(--panel2)";item.style.borderColor=row.direction==="up"?"var(--green)":row.direction==="down"?"var(--red)":"var(--line)";const symbol=document.createElement("b");symbol.textContent=row.symbol;const change=document.createElement("small");change.textContent=formatMetric(row.change_pct)+"%";item.append(symbol,change);el.appendChild(item);});
}
function renderSignalHeatmap(rows){
 const el=document.getElementById("signal-heatmap");el.replaceChildren();
 if(!rows.length){el.textContent=t("پس از ثبت معاملات بسته‌شده، عملکرد مثبت و منفی هر نماد در این نقشه نمایش داده می‌شود.");return;}
 rows.forEach(row=>{const item=document.createElement("div");item.className="module";item.style.display="inline-flex";item.style.margin="4px";item.style.borderColor=row.performance==="positive"?"var(--green)":row.performance==="negative"?"var(--red)":"var(--line)";item.style.background=row.performance==="positive"?"#16a34a22":row.performance==="negative"?"#ef444422":"var(--panel2)";const title=document.createElement("b");title.textContent=row.symbol;const detail=document.createElement("small");detail.textContent=formatMetric(row.average_profit);item.append(title,detail);el.appendChild(item);});
}
function renderSymbolRanking(rows){
 const body=document.getElementById("symbol-ranking");body.replaceChildren();
 if(!rows.length){const tr=document.createElement("tr"),td=document.createElement("td");td.colSpan=6;td.textContent=t("هنوز تاریخچه معاملات متصل نشده است.");tr.appendChild(td);body.appendChild(tr);return;}
 rows.forEach((row,index)=>{const tr=document.createElement("tr");[index+1,row.symbol,row.closed_trades,formatMetric(row.win_rate_pct)+"%",formatMetric(row.average_profit),formatMetric(row.net_profit)].forEach(value=>{const td=document.createElement("td");td.textContent=String(value);tr.appendChild(td);});body.appendChild(tr);});
}
let newsArticles=[];
async function loadNews(){const list=document.getElementById("news-list");try{const r=await fetch("/api/news",{headers:{"X-UI-Language":activeLocale}});const d=await r.json();if(!r.ok)throw Error(d.detail||"");newsArticles=d.articles||[];document.getElementById("news-feed-status").textContent=t("فید خبری")+" · "+t(d.feed_status==="not_connected"?"متصل نیست":"آماده");document.getElementById("news-positive").textContent=d.sentiment?.positive??0;document.getElementById("news-neutral").textContent=d.sentiment?.neutral??0;document.getElementById("news-negative").textContent=d.sentiment?.negative??0;document.getElementById("news-count").textContent=newsArticles.length;renderNews();}catch(e){list.textContent=t("خطا: ")+e.message;}}
function renderNews(){const list=document.getElementById("news-list");if(!list)return;list.replaceChildren();const q=(document.getElementById("news-search")?.value||"").toLowerCase();const impact=document.getElementById("news-impact")?.value||"all";const category=document.getElementById("news-category")?.value||"all";const rows=newsArticles.filter(a=>(impact==="all"||a.impact===impact)&&(category==="all"||a.category===category)&&[a.title,a.summary,a.analysis,a.source,a.category].join(" ").toLowerCase().includes(q));if(!rows.length){const empty=document.createElement("div");empty.className="notice";empty.textContent=t("هنوز منبع خبری متصل نشده است.");list.appendChild(empty);return;}rows.forEach(a=>{const card=document.createElement("article");card.className="card";card.style.marginBottom="12px";const head=document.createElement("div");head.className="section-head";const title=document.createElement("h3");title.textContent=a.title;const badge=document.createElement("span");badge.className="pill";badge.textContent=t(a.impact||"متوسط");head.append(title,badge);const meta=document.createElement("div");meta.className="eyebrow";meta.textContent=[a.source,a.category,new Date(a.published_at).toLocaleString(activeLocale),t(a.sentiment||"خنثی")].filter(Boolean).join(" · ");const summary=document.createElement("p");summary.textContent=a.summary||"";if(a.translation_fallback){const fallback=document.createElement("small");fallback.className="eyebrow";fallback.textContent=t("محتوا به زبان دیگری نمایش داده می‌شود.")+" ("+(a.content_locale||"")+")";card.append(fallback);}const analysis=document.createElement("p");analysis.textContent=a.analysis||"";const link=document.createElement("a");link.href=a.url;link.target="_blank";link.rel="noopener noreferrer";link.textContent=t("مشاهده منبع");card.append(head,meta,summary,analysis,link);list.appendChild(card);});}
let deferredInstallPrompt=null;
window.addEventListener('beforeinstallprompt',event=>{event.preventDefault();deferredInstallPrompt=event;const b=document.getElementById('install-app');if(b)b.hidden=false;});
async function installPwa(){if(!deferredInstallPrompt)return;deferredInstallPrompt.prompt();await deferredInstallPrompt.userChoice;deferredInstallPrompt=null;const b=document.getElementById('install-app');if(b)b.hidden=true;}
if('serviceWorker' in navigator){window.addEventListener('load',()=>navigator.serviceWorker.register('/service-worker.js').catch(()=>{}));}
try{applyLanguage(localStorage.getItem('forexai-locale')||'fa');}catch(e){applyLanguage('fa');}
restoreSession();
</script>
</body></html>
"""

HTML = HTML.replace("__I18N_CATALOG__", json.dumps(catalog_for_frontend(), ensure_ascii=False))
