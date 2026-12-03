"""Provider-neutral, fail-closed validation for MGX asset snapshots.

This module validates metadata only. It never fetches prices, invents symbols,
selects a paid provider, or submits orders.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import re
from typing import Iterable, Mapping, Any


_CODE = re.compile(r"^[A-Z0-9]{2,12}$")
_FX_CODE = re.compile(r"^[A-Z]{3}$")


class RegistryValidationError(ValueError):
    """Raised when an asset snapshot is unsafe or internally inconsistent."""


@dataclass(frozen=True)
class AssetRecord:
    asset_id: str
    asset_class: str
    canonical_symbol: str
    provider: str
    provider_symbol: str
    venue: str
    as_of: str
    status: str = "active"
    base: str | None = None
    quote: str | None = None
    network: str | None = None
    contract_address: str | None = None
    rank: int | None = None
    source: str = "provider_snapshot"

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any]) -> "AssetRecord":
        allowed = set(cls.__dataclass_fields__)
        unknown = set(raw) - allowed
        if unknown:
            raise RegistryValidationError(f"unknown fields: {sorted(unknown)}")
        try:
            return cls(**dict(raw))
        except TypeError as exc:
            raise RegistryValidationError(f"invalid record shape: {exc}") from exc


def _utc_timestamp(value: str) -> datetime:
    if not isinstance(value, str) or not value:
        raise RegistryValidationError("as_of must be an ISO-8601 UTC timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise RegistryValidationError("as_of is not valid ISO-8601") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise RegistryValidationError("as_of must include UTC timezone")
    return parsed.astimezone(timezone.utc)


def validate_asset(record: AssetRecord) -> None:
    required = {
        "asset_id": record.asset_id,
        "canonical_symbol": record.canonical_symbol,
        "provider": record.provider,
        "provider_symbol": record.provider_symbol,
        "venue": record.venue,
    }
    missing = [key for key, value in required.items()
               if not isinstance(value, str) or not value.strip()]
    if missing:
        raise RegistryValidationError(f"missing required fields: {missing}")
    if not _CODE.fullmatch(record.canonical_symbol):
        raise RegistryValidationError("canonical_symbol must be normalized uppercase alphanumeric")
    if record.status not in {"active", "quarantined", "inactive"}:
        raise RegistryValidationError("status must be active, quarantined, or inactive")
    _utc_timestamp(record.as_of)

    if record.asset_class == "forex":
        if not record.base or not record.quote:
            raise RegistryValidationError("forex requires base and quote currencies")
        if not _FX_CODE.fullmatch(record.base) or not _FX_CODE.fullmatch(record.quote):
            raise RegistryValidationError("forex base/quote must be three-letter currency codes")
        if record.base == record.quote:
            raise RegistryValidationError("forex base and quote must differ")
        if record.canonical_symbol != record.base + record.quote:
            raise RegistryValidationError("forex canonical_symbol must equal base + quote")
        if any((record.network, record.contract_address, record.rank is not None)):
            raise RegistryValidationError("forex record cannot contain crypto identity/rank fields")
    elif record.asset_class == "crypto":
        if not record.network or not record.contract_address:
            raise RegistryValidationError("crypto requires network and contract_address")
        if record.rank is not None and (not isinstance(record.rank, int) or record.rank < 1):
            raise RegistryValidationError("crypto rank must be a positive integer")
        if record.base is not None or record.quote is not None:
            raise RegistryValidationError("crypto must not use forex base/quote fields")
    else:
        raise RegistryValidationError("asset_class must be forex or crypto")


def validate_snapshot(records: Iterable[AssetRecord], *, expected_crypto_count: int | None = None) -> list[AssetRecord]:
    """Validate a point-in-time snapshot; duplicate identities fail closed.

    A top-100 snapshot can request expected_crypto_count=100. Incomplete
    provider responses must not be silently presented as a complete top 100.
    """
    items = list(records)
    if not items:
        raise RegistryValidationError("snapshot is empty")

    asset_ids: set[str] = set()
    provider_keys: set[tuple[str, str, str]] = set()
    crypto_ranks: set[int] = set()
    crypto_count = 0

    for item in items:
        validate_asset(item)
        if item.asset_id in asset_ids:
            raise RegistryValidationError(f"duplicate asset_id: {item.asset_id}")
        asset_ids.add(item.asset_id)

        provider_key = (item.provider.casefold(), item.venue.casefold(),
                        item.provider_symbol.casefold())
        if provider_key in provider_keys:
            raise RegistryValidationError(
                f"duplicate provider instrument: {item.provider}/{item.venue}/{item.provider_symbol}"
            )
        provider_keys.add(provider_key)

        if item.asset_class == "crypto":
            crypto_count += 1
            if item.rank is not None:
                if item.rank in crypto_ranks:
                    raise RegistryValidationError(f"duplicate crypto rank: {item.rank}")
                crypto_ranks.add(item.rank)

    if expected_crypto_count is not None:
        if crypto_count != expected_crypto_count:
            raise RegistryValidationError(
                f"incomplete crypto snapshot: expected {expected_crypto_count}, got {crypto_count}"
            )
        if len(crypto_ranks) != expected_crypto_count:
            raise RegistryValidationError("every crypto asset must have a unique rank")
        if crypto_ranks != set(range(1, expected_crypto_count + 1)):
            raise RegistryValidationError("crypto ranks must cover the complete expected range")

    return items
