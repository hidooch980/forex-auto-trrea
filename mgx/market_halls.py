"""Scalable MGX market-hall and research-work routing contracts.
Architecture only: no message broker, worker fleet, market feed or live venue is connected.
"""
from dataclasses import dataclass
from datetime import datetime
from enum import Enum

class WorkStatus(str, Enum):
    ACCEPTED = "ACCEPTED"
    QUEUED = "QUEUED"
    BLOCKED = "BLOCKED"
    REJECTED = "REJECTED"

@dataclass(frozen=True)
class MarketHall:
    hall_id: str
    name: str
    asset_class: str
    supported_instruments: tuple[str, ...]
    departments: tuple[str, ...]
    max_concurrent_research_jobs: int
    required_data_fields: tuple[str, ...]

@dataclass(frozen=True)
class ResearchJob:
    job_id: str
    hall_id: str
    instrument_id: str
    timeframe: str
    as_of_utc: str
    dataset_id: str
    source_id: str
    quality_status: str
    requested_departments: tuple[str, ...]
    priority: int = 50
    provided_data_fields: tuple[str, ...] = ()

HALLS = (
    MarketHall("H01","Forex Hall","forex",("provider_verified_fx_pairs",),("D01","D02","D03","D04","D05","D06","D07","D09","D10","D11","D12"),100,("bid","ask","timestamp_utc","venue","contract_spec")),
    MarketHall("H02","Digital Assets Hall","crypto",("canonical_crypto_assets",),("D01","D02","D03","D04","D06","D07","D08","D10","D11","D12"),100,("price","volume","timestamp_utc","venue","network","contract_address")),
    MarketHall("H03","Equities Hall","equities",("verified_equity_instruments",),("D01","D02","D03","D04","D05","D06","D07","D10","D11","D12"),100,("price","volume","timestamp_utc","exchange","corporate_action_adjustment")),
    MarketHall("H04","Indices Hall","indices",("verified_index_instruments",),("D01","D02","D03","D04","D05","D06","D07","D10","D11","D12"),100,("level","timestamp_utc","provider","methodology")),
    MarketHall("H05","Commodities Hall","commodities",("verified_commodity_instruments",),("D01","D02","D03","D04","D05","D06","D07","D09","D10","D11","D12"),100,("price","timestamp_utc","venue","contract_month","roll_method")),
    MarketHall("H06","Macro & Rates Hall","macro_rates",("verified_macro_series",),("D02","D03","D05","D07","D10","D11","D12"),100,("observation","period","release_time_utc","source_id","revision_status")),
)

def validate_halls(halls=HALLS):
    errors=[]
    ids=[h.hall_id for h in halls]
    if len(ids)!=len(set(ids)): errors.append("duplicate_hall_id")
    for h in halls:
        if not h.departments or not h.required_data_fields: errors.append(f"{h.hall_id}:incomplete_contract")
        if h.max_concurrent_research_jobs < 1: errors.append(f"{h.hall_id}:invalid_capacity")
        if len(h.departments)!=len(set(h.departments)): errors.append(f"{h.hall_id}:duplicate_department")
    return tuple(errors)

def route_research_job(job, *, active_load, available_departments):
    """Deterministic fail-closed routing decision; does not enqueue or execute work."""
    hall=next((h for h in HALLS if h.hall_id==job.hall_id),None)
    if hall is None: return WorkStatus.REJECTED, ("unknown_hall",)
    identity = (job.job_id, job.instrument_id, job.timeframe, job.as_of_utc, job.dataset_id, job.source_id)
    if any(not isinstance(value, str) or not value.strip() for value in identity):
        return WorkStatus.REJECTED, ("missing_job_provenance",)
    try:
        as_of = datetime.fromisoformat(job.as_of_utc.replace("Z", "+00:00"))
    except ValueError:
        return WorkStatus.REJECTED, ("invalid_asof_timestamp",)
    if as_of.tzinfo is None or as_of.utcoffset() is None or as_of.utcoffset().total_seconds() != 0:
        return WorkStatus.REJECTED, ("asof_timestamp_must_be_utc",)
    if job.quality_status != "PASS": return WorkStatus.BLOCKED, ("data_quality_not_passed",)
    if (not isinstance(job.provided_data_fields, tuple)
            or any(not isinstance(field, str) or not field.strip() for field in job.provided_data_fields)
            or len(job.provided_data_fields) != len(set(job.provided_data_fields))):
        return WorkStatus.REJECTED, ("provided_data_fields_invalid",)
    if not set(hall.required_data_fields).issubset(set(job.provided_data_fields)):
        return WorkStatus.BLOCKED, ("required_hall_data_fields_missing",)
    if (not isinstance(job.requested_departments, tuple)
            or not job.requested_departments
            or any(not isinstance(department, str) or not department.strip() for department in job.requested_departments)
            or len(job.requested_departments) != len(set(job.requested_departments))):
        return WorkStatus.REJECTED, ("requested_departments_invalid",)
    if not set(job.requested_departments).issubset(set(hall.departments)):
        return WorkStatus.REJECTED, ("department_not_authorized_for_hall",)
    if not set(job.requested_departments).issubset(set(available_departments)):
        return WorkStatus.BLOCKED, ("required_department_unavailable",)
    if not isinstance(active_load, int) or isinstance(active_load, bool) or active_load < 0:
        return WorkStatus.REJECTED, ("invalid_active_load",)
    if active_load >= hall.max_concurrent_research_jobs: return WorkStatus.QUEUED, ("hall_capacity_reached",)
    return WorkStatus.ACCEPTED, ("research_only_route",)

def shard_for_instrument(instrument_id, shard_count):
    """Stable deterministic shard assignment for a canonical instrument ID."""
    if not instrument_id or not isinstance(instrument_id,str): raise ValueError("instrument_id_required")
    if not isinstance(shard_count,int) or isinstance(shard_count,bool) or shard_count < 1: raise ValueError("shard_count_must_be_positive_integer")
    # Stable FNV-1a avoids process-randomized Python hash().
    value=2166136261
    for byte in instrument_id.encode("utf-8"):
        value ^= byte
        value = (value * 16777619) & 0xffffffff
    return value % shard_count
