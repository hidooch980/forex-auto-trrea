"""Provider-neutral, fail-closed validation for MGX asset snapshots.

Metadata validation only: no market-data fetching, invented symbols, paid
provider selection, credentials, or order submission.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import re
from typing import Any, Iterable, Mapping


_CODE = re.compile(r"^[A-Z0-9]{2,12}$")
_FX_CODE = re.compile(r"^[A-Z]{3}$")
_EVM_ADDRESS = re.compile(r"^0x[0-9a-fA-F]{40}$")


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
        if not isinstance(raw, Mapping):
            raise RegistryValidationError("record must be a mapping")
        allowed = set(cls.__dataclass_fields__)
        unknown = set(raw) - allowed
        if unknown:
            raise RegistryValidationError(f"unknown fields: {sorted(unknown)}")
        try:
            return cls(**dict(raw))
        except TypeError as exc:
            raise RegistryValidationError(f"invalid record shape: {exc}") from exc


def _required_text(name: str, value: Any) -> None:
    if not isinstance(value, str) or not value.strip():
        raise RegistryValidationError(f"{name} must be a non-empty string")


def _utc_timestamp(value: Any) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise RegistryValidationError("as_of must be an ISO-8601 UTC timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise RegistryValidationError("as_of is not valid ISO-8601") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise RegistryValidationError("as_of must include UTC timezone")
    return parsed.astimezone(timezone.utc)


def validate_asset(record: AssetRecord) -> None:
    if not isinstance(record, AssetRecord):
        raise RegistryValidationError("record must be an AssetRecord")

    for name in ("asset_id", "canonical_symbol", "provider",
                 "provider_symbol", "venue", "source"):
        _required_text(name, getattr(record, name))

    if not _CODE.fullmatch(record.canonical_symbol):
        raise RegistryValidationError(
            "canonical_symbol must be normalized uppercase alphanumeric"
        )
    if record.status not in {"active", "quarantined", "inactive"}:
        raise RegistryValidationError("status must be active, quarantined, or inactive")
    _utc_timestamp(record.as_of)

    if record.asset_class == "forex":
        if not isinstance(record.base, str) or not isinstance(record.quote, str):
            raise RegistryValidationError("forex requires base and quote currencies")
        if not _FX_CODE.fullmatch(record.base) or not _FX_CODE.fullmatch(record.quote):
            raise RegistryValidationError("forex base/quote must be three-letter uppercase codes")
        if record.base == record.quote:
            raise RegistryValidationError("forex base and quote must differ")
        if record.canonical_symbol != record.base + record.quote:
            raise RegistryValidationError("forex canonical_symbol must equal base + quote")
        if record.network is not None or record.contract_address is not None or record.rank is not None:
            raise RegistryValidationError("forex cannot contain crypto identity/rank fields")
    elif record.asset_class == "crypto":
        _required_text("network", record.network)
        _required_text("contract_address", record.contract_address)
        if record.rank is not None and (
            isinstance(record.rank, bool) or not isinstance(record.rank, int) or record.rank < 1
        ):
            raise RegistryValidationError("crypto rank must be a positive integer")
        if record.base is not None or record.quote is not None:
            raise RegistryValidationError("crypto must not use forex base/quote fields")
        if record.status != "active" and record.rank is not None:
            raise RegistryValidationError("quarantined/inactive crypto cannot hold an eligible rank")
        if record.network.casefold() in {"ethereum", "ethereum-mainnet", "polygon", "arbitrum", "optimism", "base", "bsc"}:
            if not _EVM_ADDRESS.fullmatch(record.contract_address):
                raise RegistryValidationError("EVM network requires a 0x-prefixed 20-byte contract address")
    else:
        raise RegistryValidationError("asset_class must be forex or crypto")


def validate_snapshot(
    records: Iterable[AssetRecord], *, expected_crypto_count: int | None = None
) -> list[AssetRecord]:
    """Validate a point-in-time instrument snapshot; duplicates fail closed.

    When expected_crypto_count is set, exactly that many ACTIVE, uniquely
    ranked crypto instruments (ranks 1..N) must be present. Quarantined and
    inactive records are retained for audit but never count toward eligibility.
    """
    if expected_crypto_count is not None and (
        isinstance(expected_crypto_count, bool)
        or not isinstance(expected_crypto_count, int)
        or expected_crypto_count < 1
    ):
        raise RegistryValidationError("expected_crypto_count must be a positive integer")

    try:
        items = list(records)
    except TypeError as exc:
        raise RegistryValidationError("records must be iterable") from exc
    if not items:
        raise RegistryValidationError("snapshot is empty")

    asset_ids: set[str] = set()
    provider_keys: set[tuple[str, str, str]] = set()
    active_crypto_ranks: set[int] = set()
    active_crypto_count = 0

    for item in items:
        validate_asset(item)
        normalized_asset_id = item.asset_id.casefold()
        if normalized_asset_id in asset_ids:
            raise RegistryValidationError(f"duplicate asset_id: {item.asset_id}")
        asset_ids.add(normalized_asset_id)

        provider_key = (
            item.provider.casefold(), item.venue.casefold(),
            item.provider_symbol.casefold(),
        )
        if provider_key in provider_keys:
            raise RegistryValidationError(
                f"duplicate provider instrument: {item.provider}/{item.venue}/{item.provider_symbol}"
            )
        provider_keys.add(provider_key)

        if item.asset_class == "crypto" and item.status == "active":
            active_crypto_count += 1
            if item.rank is not None:
                if item.rank in active_crypto_ranks:
                    raise RegistryValidationError(f"duplicate active crypto rank: {item.rank}")
                active_crypto_ranks.add(item.rank)

    if expected_crypto_count is not None:
        if active_crypto_count != expected_crypto_count:
            raise RegistryValidationError(
                f"incomplete eligible crypto snapshot: expected {expected_crypto_count} active, got {active_crypto_count}"
            )
        if len(active_crypto_ranks) != expected_crypto_count:
            raise RegistryValidationError("every eligible crypto asset must have a unique rank")
        if active_crypto_ranks != set(range(1, expected_crypto_count + 1)):
            raise RegistryValidationError("eligible crypto ranks must cover the complete expected range")

    return items
