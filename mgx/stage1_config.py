"""Fail-closed configuration gate for MGX Stage 1 research-only runtime.

This validates configuration only. It does not read environment variables,
open network connections, initialize providers, or create a runtime.
"""
from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Mapping


class Stage1ConfigError(ValueError):
    """Raised when a Stage 1 configuration violates the research-only boundary."""


_ENV_NAME = re.compile(r"[A-Z_][A-Z0-9_]{0,127}\Z")
_IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}\Z")
_HOST_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\Z")
_ROOT_KEYS = {
    "mode", "broker_access", "order_routing", "ea_bridge",
    "market_data", "news_data", "allowed_egress_hosts",
}
_PROVIDER_KEYS = {
    "provider_id", "enabled", "source_status", "rights_verified",
    "endpoint_host", "credential_env",
}


@dataclass(frozen=True)
class ProviderBinding:
    provider_id: str
    enabled: bool
    source_status: str
    rights_verified: bool
    endpoint_host: str | None
    credential_env: str | None


@dataclass(frozen=True)
class Stage1Config:
    mode: str
    broker_access: bool
    order_routing: bool
    ea_bridge: bool
    market_data: tuple[ProviderBinding, ...]
    news_data: tuple[ProviderBinding, ...]
    allowed_egress_hosts: tuple[str, ...]


def _exact_keys(value: Mapping[str, Any], expected: set[str], field: str) -> None:
    actual = set(value)
    missing = expected - actual
    extra = actual - expected
    if missing:
        raise Stage1ConfigError(f"{field}_missing_keys:{','.join(sorted(missing))}")
    if extra:
        raise Stage1ConfigError(f"{field}_unknown_keys:{','.join(sorted(extra))}")


def _valid_host(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value or len(value) > 253:
        raise Stage1ConfigError(f"{field}_must_be_dns_hostname")
    host = value.lower().rstrip(".")
    if host != value or "://" in host or "/" in host or ":" in host or "@" in host:
        raise Stage1ConfigError(f"{field}_must_be_canonical_hostname")
    labels = host.split(".")
    if len(labels) < 2 or any(not _HOST_LABEL.fullmatch(label) for label in labels):
        raise Stage1ConfigError(f"{field}_must_be_dns_hostname")
    if all(part.isdigit() for part in labels):
        raise Stage1ConfigError(f"{field}_ip_literal_forbidden")
    return host


def _provider(value: Any, *, field: str, allowlist: set[str]) -> ProviderBinding:
    if not isinstance(value, Mapping):
        raise Stage1ConfigError(f"{field}_must_be_object")
    _exact_keys(value, _PROVIDER_KEYS, field)
    provider_id = value["provider_id"]
    if not isinstance(provider_id, str) or not _IDENTIFIER.fullmatch(provider_id):
        raise Stage1ConfigError(f"{field}_provider_id_invalid")
    enabled = value["enabled"]
    rights = value["rights_verified"]
    if type(enabled) is not bool or type(rights) is not bool:
        raise Stage1ConfigError(f"{field}_flags_must_be_boolean")
    source_status = value["source_status"]
    if not isinstance(source_status, str) or source_status not in {"DISABLED", "REGISTERED_UNVERIFIED", "REVIEWED"}:
        raise Stage1ConfigError(f"{field}_source_status_invalid")
    endpoint = value["endpoint_host"]
    credential_env = value["credential_env"]

    if not enabled:
        if endpoint is not None or credential_env is not None:
            raise Stage1ConfigError(f"{field}_disabled_provider_must_not_have_endpoint_or_credential_ref")
        if rights:
            raise Stage1ConfigError(f"{field}_disabled_provider_cannot_claim_verified_rights")
        return ProviderBinding(provider_id, False, source_status, False, None, None)

    if source_status != "REVIEWED" or not rights:
        raise Stage1ConfigError(f"{field}_enabled_provider_requires_reviewed_source_and_verified_rights")
    host = _valid_host(endpoint, f"{field}_endpoint_host")
    if host not in allowlist:
        raise Stage1ConfigError(f"{field}_endpoint_host_not_allowlisted")
    if not isinstance(credential_env, str) or not _ENV_NAME.fullmatch(credential_env):
        raise Stage1ConfigError(f"{field}_credential_env_must_be_environment_variable_name")
    return ProviderBinding(provider_id, True, source_status, True, host, credential_env)


def validate_stage1_config(raw: Mapping[str, Any]) -> Stage1Config:
    """Validate a Stage 1 config and enforce no broker/account/order capability."""
    if not isinstance(raw, Mapping):
        raise Stage1ConfigError("config_must_be_object")
    _exact_keys(raw, _ROOT_KEYS, "config")
    if raw["mode"] != "RESEARCH_ONLY":
        raise Stage1ConfigError("mode_must_be_RESEARCH_ONLY")
    for key in ("broker_access", "order_routing", "ea_bridge"):
        if raw[key] is not False:
            raise Stage1ConfigError(f"{key}_must_remain_disabled")

    hosts_raw = raw["allowed_egress_hosts"]
    if not isinstance(hosts_raw, (list, tuple)):
        raise Stage1ConfigError("allowed_egress_hosts_must_be_list")
    hosts = tuple(_valid_host(item, "allowed_egress_host") for item in hosts_raw)
    if len(set(hosts)) != len(hosts):
        raise Stage1ConfigError("allowed_egress_hosts_must_be_unique")
    allowlist = set(hosts)

    result: dict[str, tuple[ProviderBinding, ...]] = {}
    for key in ("market_data", "news_data"):
        entries = raw[key]
        if not isinstance(entries, (list, tuple)):
            raise Stage1ConfigError(f"{key}_must_be_list")
        bindings = tuple(
            _provider(item, field=f"{key}[{index}]", allowlist=allowlist)
            for index, item in enumerate(entries)
        )
        ids = [item.provider_id for item in bindings]
        if len(set(ids)) != len(ids):
            raise Stage1ConfigError(f"{key}_provider_ids_must_be_unique")
        result[key] = bindings

    enabled_hosts = {
        item.endpoint_host
        for group in result.values()
        for item in group
        if item.enabled
    }
    if enabled_hosts - allowlist:
        raise Stage1ConfigError("enabled_provider_host_missing_from_egress_allowlist")
    return Stage1Config(
        mode="RESEARCH_ONLY",
        broker_access=False,
        order_routing=False,
        ea_bridge=False,
        market_data=result["market_data"],
        news_data=result["news_data"],
        allowed_egress_hosts=hosts,
    )
