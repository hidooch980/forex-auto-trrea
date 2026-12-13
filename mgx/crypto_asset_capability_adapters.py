"""Offline, evidence-bound crypto asset identity and protocol-risk adapter.

This adapter does not query chains, exchanges, explorers, or token registries.
It validates operator-supplied identity claims and preserves their provenance.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json

from mgx.orchestrator import CapabilityBinding, ResearchRequest
from mgx.think_tank import EvidencePacket, Stance


@dataclass(frozen=True)
class CryptoAssetResearchContext:
    registry_record_id: str
    canonical_asset_id: str
    network_id: str
    contract_address: str
    dataset_id: str
    source_ids: tuple[str, ...]
    evidence_ids: tuple[str, ...]
    protocol_source_ids: tuple[str, ...]
    venue_ids: tuple[str, ...]
    as_of_utc: str
    symbol: str = ""
    concentration_snapshot_id: str | None = None
    top_10_holder_share: float | None = None


def _digest(value: object) -> str:
    payload = json.dumps(value, sort_keys=True, ensure_ascii=False,
                         separators=(",", ":"), default=str, allow_nan=False)
    return "sha256:" + hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _clean_id(value: object, field: str) -> str:
    if (not isinstance(value, str) or not value.strip()
            or len(value) > 256 or any(ch.isspace() for ch in value)):
        raise ValueError(f"crypto_{field}_invalid")
    return value.strip()


def _crypto_asset_research(request: ResearchRequest) -> EvidencePacket:
    context = request.crypto_asset_context
    if not isinstance(context, CryptoAssetResearchContext):
        raise ValueError("crypto_asset_research_context_missing_or_invalid")
    if context.as_of_utc != request.as_of_utc:
        raise ValueError("crypto_asset_asof_mismatch")

    record_id = _clean_id(context.registry_record_id, "registry_record_id")
    asset_id = _clean_id(context.canonical_asset_id, "canonical_asset_id")
    network_id = _clean_id(context.network_id, "network_id")
    contract = _clean_id(context.contract_address, "contract_address")
    dataset_id = _clean_id(context.dataset_id, "dataset_id")

    # Identity is a composite (network, contract); ticker/symbol is never used
    # as a unique key. Validate common address encodings locally, without
    # claiming that the address exists or is verified on the named network.
    if network_id.startswith("eip155:"):
        chain_number = network_id.removeprefix("eip155:")
        if (not chain_number.isdigit() or int(chain_number) < 1
                or len(contract) != 42 or not contract.startswith("0x")
                or any(ch not in "0123456789abcdefABCDEF" for ch in contract[2:])):
            raise ValueError("crypto_evm_network_or_contract_format_invalid")
    elif network_id == "solana:mainnet":
        alphabet = set("123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz")
        if not 32 <= len(contract) <= 44 or any(ch not in alphabet for ch in contract):
            raise ValueError("crypto_solana_contract_format_invalid")
    else:
        raise ValueError("crypto_network_namespace_unsupported")
    if not isinstance(context.source_ids, tuple) or not context.source_ids:
        raise ValueError("crypto_source_ids_missing")
    if not isinstance(context.evidence_ids, tuple) or not context.evidence_ids:
        raise ValueError("crypto_evidence_ids_missing")
    if not isinstance(context.protocol_source_ids, tuple) or not context.protocol_source_ids:
        raise ValueError("crypto_protocol_sources_missing")
    if not isinstance(context.venue_ids, tuple) or not context.venue_ids:
        raise ValueError("crypto_venue_provenance_missing")

    for field, values in (
        ("source_ids", context.source_ids),
        ("evidence_ids", context.evidence_ids),
        ("protocol_source_ids", context.protocol_source_ids),
        ("venue_ids", context.venue_ids),
    ):
        if (any(not isinstance(value, str) or not value.strip()
                or len(value) > 256 or any(ch.isspace() for ch in value)
                for value in values)
                or len(values) != len(set(values))):
            raise ValueError(f"crypto_{field}_invalid")

    if context.symbol and (not isinstance(context.symbol, str)
                           or len(context.symbol) > 64
                           or any(ord(ch) < 33 for ch in context.symbol)):
        raise ValueError("crypto_symbol_label_invalid")
    if context.concentration_snapshot_id is not None:
        _clean_id(context.concentration_snapshot_id, "concentration_snapshot_id")

    concentration = context.top_10_holder_share
    if concentration is not None:
        if (isinstance(concentration, bool)
                or not isinstance(concentration, (int, float))
                or not 0 <= concentration <= 1):
            raise ValueError("crypto_top_10_holder_share_invalid")
        if not context.concentration_snapshot_id:
            raise ValueError("crypto_concentration_snapshot_id_missing")
    elif context.concentration_snapshot_id is not None:
        raise ValueError("crypto_concentration_value_missing")

    identity = {
        "registry_record_id": record_id,
        "canonical_asset_id": asset_id,
        "network_id": network_id,
        "contract_address": contract,
        "symbol": context.symbol,
    }
    payload = {
        "identity": identity,
        "dataset_id": dataset_id,
        "source_ids": context.source_ids,
        "evidence_ids": context.evidence_ids,
        "protocol_source_ids": context.protocol_source_ids,
        "venue_ids": context.venue_ids,
        "concentration_snapshot_id": context.concentration_snapshot_id,
        "top_10_holder_share": concentration,
        "as_of_utc": request.as_of_utc,
    }
    limitations = (
        "operator_supplied_asset_registry_claim_not_independently_verified_on_chain",
        "no_live_chain_explorer_or_exchange_connection",
        "venue_ids_are_provenance_labels_not_verified_listings_or_liquidity",
        "protocol_source_ids_are_not_a_security_audit_or_contract_verification",
        "ticker_is_descriptive_only_network_and_contract_define_identity",
        "human_review_required_no_recommendation_or_execution_authority",
    )
    if concentration is None:
        limitations += ("holder_concentration_not_supplied",)

    return EvidencePacket(
        packet_id=f"{request.request_id}:crypto-asset-identity",
        department_id="D08",
        specialist_role_id="T09",
        stance=Stance.NO_VIEW,
        evidence_ids=(_digest(payload), *context.evidence_ids),
        source_ids=tuple(sorted(set(context.source_ids + context.protocol_source_ids))),
        dataset_id=dataset_id,
        as_of_utc=request.as_of_utc,
        quality_status="PASS",
        limitations=limitations,
    )


def build_crypto_asset_capabilities() -> tuple[CapabilityBinding, ...]:
    return (CapabilityBinding(
        "crypto_asset_identity_and_protocol_research", "D08",
        _crypto_asset_research,
    ),)
