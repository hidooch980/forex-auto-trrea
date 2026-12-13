"""Fail-closed runtime boundary for the five MGX research specialists.

Providers are injected by an explicitly configured application. This module
contains no LLM client, network access, market-data generator, or order API.
Missing, failing, or out-of-scope providers produce NO_TRADE.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timezone
from math import isfinite
from types import MappingProxyType
from typing import Any, Callable, Mapping, Sequence

from mgx.agent_contracts.council import (
    REQUIRED_SPECIALISTS, CouncilAssessment, assess_specialist_council,
)


class AgentRuntimeError(ValueError):
    """Invalid runtime context or provider registration."""


@dataclass(frozen=True)
class ResearchContext:
    scope: str
    as_of: datetime
    source_ids: tuple[str, ...]
    evidence: tuple[Mapping[str, Any], ...]

    def validate(self) -> "ResearchContext":
        if not isinstance(self.scope, str) or not self.scope.strip():
            raise AgentRuntimeError("research_scope_required")
        if not isinstance(self.as_of, datetime) or self.as_of.tzinfo is None or self.as_of.utcoffset() is None:
            raise AgentRuntimeError("research_as_of_must_be_timezone_aware")
        if not isinstance(self.source_ids, tuple) or not self.source_ids:
            raise AgentRuntimeError("research_source_ids_must_be_nonempty_tuple")
        if any(not isinstance(item, str) or not item.strip() for item in self.source_ids):
            raise AgentRuntimeError("research_source_ids_must_be_nonempty_text")
        if len(set(self.source_ids)) != len(self.source_ids):
            raise AgentRuntimeError("research_source_ids_must_be_unique")
        if not isinstance(self.evidence, tuple):
            raise AgentRuntimeError("research_evidence_must_be_tuple")
        if not self.evidence:
            raise AgentRuntimeError("research_evidence_must_be_nonempty")
        evidence_sources: set[str] = set()
        for item in self.evidence:
            if not isinstance(item, Mapping):
                raise AgentRuntimeError("research_evidence_items_must_be_mappings")
            _validate_evidence_value(item)
            source_id = item.get("source_id")
            if not isinstance(source_id, str) or source_id not in self.source_ids:
                raise AgentRuntimeError("research_evidence_source_not_in_context")
            evidence_sources.add(source_id)
        if evidence_sources != set(self.source_ids):
            raise AgentRuntimeError("research_source_ids_must_match_evidence")
        return self


@dataclass(frozen=True)
class RuntimeAssessment:
    council: CouncilAssessment
    provider_status: tuple[tuple[str, str], ...]
    execution_allowed: bool = False
    command: None = None


Provider = Callable[[ResearchContext], Mapping[str, Any]]


def _freeze_evidence_value(value: Any) -> Any:
    """Recursively freeze validated JSON-compatible evidence."""
    if isinstance(value, Mapping):
        return MappingProxyType({
            key: _freeze_evidence_value(item) for key, item in value.items()
        })
    if isinstance(value, (list, tuple)):
        return tuple(_freeze_evidence_value(item) for item in value)
    return value


def _validate_evidence_value(value: Any) -> None:
    """Reject mutable/custom objects and non-finite numbers at the trust boundary."""
    if value is None or isinstance(value, (str, bool, int)):
        return
    if isinstance(value, float):
        if not isfinite(value):
            raise AgentRuntimeError("research_evidence_numbers_must_be_finite")
        return
    if isinstance(value, Mapping):
        for key, item in value.items():
            if not isinstance(key, str):
                raise AgentRuntimeError("research_evidence_mapping_keys_must_be_text")
            _validate_evidence_value(item)
        return
    if isinstance(value, (list, tuple)):
        for item in value:
            _validate_evidence_value(item)
        return
    raise AgentRuntimeError("research_evidence_must_be_json_compatible")


class SpecialistRuntime:
    """Invoke only explicitly registered providers, then apply the council gate."""

    def __init__(self) -> None:
        self._providers: dict[str, Provider] = {}

    def register(self, specialist_id: str, provider: Provider) -> None:
        if specialist_id not in REQUIRED_SPECIALISTS:
            raise AgentRuntimeError("unknown_specialist_id")
        if specialist_id in self._providers:
            raise AgentRuntimeError("specialist_provider_already_registered")
        if not callable(provider):
            raise AgentRuntimeError("specialist_provider_must_be_callable")
        self._providers[specialist_id] = provider

    def run(
        self,
        context: ResearchContext,
        *,
        now: datetime | None = None,
        max_age_seconds: float = 900.0,
    ) -> RuntimeAssessment:
        context.validate()
        if now is not None and (
            not isinstance(now, datetime)
            or now.tzinfo is None
            or now.utcoffset() is None
        ):
            raise AgentRuntimeError("runtime_now_must_be_timezone_aware")
        if (
            isinstance(max_age_seconds, bool)
            or not isinstance(max_age_seconds, (int, float))
            or not isfinite(max_age_seconds)
            or max_age_seconds <= 0
        ):
            raise AgentRuntimeError("runtime_max_age_seconds_must_be_positive_and_finite")
        outputs: list[Mapping[str, Any]] = []
        statuses: list[tuple[str, str]] = []
        failures: list[str] = []
        immutable_context = replace(
            context,
            scope=context.scope.strip(),
            as_of=context.as_of.astimezone(timezone.utc),
            source_ids=tuple(context.source_ids),
            evidence=tuple(_freeze_evidence_value(item) for item in context.evidence),
        )
        for specialist_id in sorted(REQUIRED_SPECIALISTS):
            provider = self._providers.get(specialist_id)
            if provider is None:
                statuses.append((specialist_id, "NOT_CONFIGURED"))
                failures.append(f"provider_not_configured:{specialist_id}")
                continue
            try:
                output = provider(immutable_context)
                if not isinstance(output, Mapping):
                    raise AgentRuntimeError("provider_output_must_be_mapping")
                output_sources = output.get("source_ids")
                if (not isinstance(output_sources, (list, tuple))
                        or not output_sources
                        or any(not isinstance(source, str) or source not in context.source_ids
                               for source in output_sources)
                        or len(set(output_sources)) != len(output_sources)):
                    raise AgentRuntimeError("provider_source_ids_outside_context_or_duplicate")
                if output.get("agent_id") != specialist_id:
                    raise AgentRuntimeError("provider_specialist_identity_mismatch")
                outputs.append(_freeze_evidence_value(output))
                statuses.append((specialist_id, "OUTPUT_RECEIVED"))
            except Exception as exc:
                statuses.append((specialist_id, "FAILED"))
                failures.append(f"provider_failed:{specialist_id}:{type(exc).__name__}")

        council = assess_specialist_council(
            outputs,
            expected_scope=immutable_context.scope,
            as_of=immutable_context.as_of,
            now=now,
            max_age_seconds=max_age_seconds,
        )
        if failures:
            council = replace(
                council,
                status="NO_TRADE",
                disposition="WAIT / NO_TRADE",
                unresolved_flags=tuple(sorted(set(council.unresolved_flags) | set(failures))),
                execution_allowed=False,
                command=None,
            )
        return RuntimeAssessment(
            council=council,
            provider_status=tuple(statuses),
            execution_allowed=False,
            command=None,
        )
