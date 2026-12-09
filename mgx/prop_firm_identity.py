"""Fail-closed prop-firm identity matching and offline rule-update detection.

MT5 company/server strings identify terminal broker metadata, not necessarily
the prop-firm brand. Only exact, owner-reviewed aliases may map those strings
to a firm. This module does not fetch URLs, scrape websites, or activate rules.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
import re
from urllib.parse import urlparse


class IdentityGuardError(ValueError):
    """Invalid identity or rule-document evidence."""


class IdentityStatus(str, Enum):
    OWNER_REVIEWED_MATCH = "OWNER_REVIEWED_MATCH"
    BROKER_METADATA_ONLY = "BROKER_METADATA_ONLY"
    AMBIGUOUS = "AMBIGUOUS"
    UNKNOWN = "UNKNOWN"


class RuleUpdateStatus(str, Enum):
    CURRENT = "CURRENT"
    UPDATE_DETECTED = "UPDATE_DETECTED"
    RULE_UNVERIFIED = "RULE_UNVERIFIED"


def _utc(value: str, field: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise IdentityGuardError(f"{field}_required")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise IdentityGuardError(f"{field}_invalid_iso8601") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise IdentityGuardError(f"{field}_must_be_utc")
    return parsed.astimezone(timezone.utc)


def _normalize(value: str) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(value.strip().casefold().split())


def _valid_domain(value: str) -> bool:
    if not isinstance(value, str) or not value or value != value.strip():
        return False
    parsed = urlparse("https://" + value)
    return bool(parsed.hostname) and parsed.path in {"", "/"} and not parsed.query and not parsed.fragment


def _host_allowed(url: str, domains: tuple[str, ...]) -> bool:
    parsed = urlparse(url)
    host = (parsed.hostname or "").casefold().rstrip(".")
    return parsed.scheme == "https" and any(
        host == domain or host.endswith("." + domain)
        for domain in domains
    )


@dataclass(frozen=True)
class PropFirmAliasRecord:
    firm_id: str
    canonical_name: str
    company_aliases: tuple[str, ...]
    server_aliases: tuple[str, ...]
    official_domains: tuple[str, ...]
    reviewed_by: str
    reviewed_at_utc: str
    evidence_ref: str

    def validate(self) -> None:
        for field in ("firm_id", "canonical_name", "reviewed_by", "evidence_ref"):
            value = getattr(self, field)
            if not isinstance(value, str) or not value.strip():
                raise IdentityGuardError(f"alias_{field}_required")
        if not self.company_aliases and not self.server_aliases:
            raise IdentityGuardError("at_least_one_exact_alias_required")
        for alias in self.company_aliases + self.server_aliases:
            if not _normalize(alias):
                raise IdentityGuardError("empty_alias_not_allowed")
        if not self.official_domains or any(not _valid_domain(x) for x in self.official_domains):
            raise IdentityGuardError("official_domains_invalid")
        _utc(self.reviewed_at_utc, "alias_reviewed_at_utc")


@dataclass(frozen=True)
class TerminalBrokerMetadata:
    company: str
    server: str
    observed_at_utc: str

    def validate(self) -> None:
        if not isinstance(self.company, str) or not isinstance(self.server, str):
            raise IdentityGuardError("terminal_company_and_server_must_be_strings")
        if not self.company.strip() and not self.server.strip():
            raise IdentityGuardError("terminal_broker_metadata_missing")
        _utc(self.observed_at_utc, "terminal_metadata_observed_at_utc")


@dataclass(frozen=True)
class PropFirmIdentityAssessment:
    status: IdentityStatus
    firm_id: str | None
    canonical_name: str | None
    matched_fields: tuple[str, ...]
    reason: str


def identify_prop_firm(
    metadata: TerminalBrokerMetadata,
    aliases: tuple[PropFirmAliasRecord, ...] = (),
) -> PropFirmIdentityAssessment:
    """Resolve only exact owner-reviewed aliases; never fuzzy-match a firm."""
    metadata.validate()
    company = _normalize(metadata.company)
    server = _normalize(metadata.server)
    matches: dict[str, tuple[PropFirmAliasRecord, set[str]]] = {}
    for record in aliases:
        record.validate()
        fields = set()
        if company and company in {_normalize(x) for x in record.company_aliases}:
            fields.add("company")
        if server and server in {_normalize(x) for x in record.server_aliases}:
            fields.add("server")
        if fields:
            existing = matches.get(record.firm_id)
            if existing is None:
                matches[record.firm_id] = (record, fields)
            else:
                existing[1].update(fields)
    if len(matches) > 1:
        return PropFirmIdentityAssessment(
            IdentityStatus.AMBIGUOUS, None, None, (),
            "company_server_aliases_resolve_to_multiple_firms",
        )
    if len(matches) == 1:
        record, fields = next(iter(matches.values()))
        return PropFirmIdentityAssessment(
            IdentityStatus.OWNER_REVIEWED_MATCH, record.firm_id,
            record.canonical_name, tuple(sorted(fields)),
            "exact_owner_reviewed_alias_match; terminal_metadata_is_not_independent_proof",
        )
    if company or server:
        return PropFirmIdentityAssessment(
            IdentityStatus.BROKER_METADATA_ONLY, None, None, (),
            "broker_company_or_server_seen_but_no_owner_reviewed_prop_firm_alias",
        )
    return PropFirmIdentityAssessment(
        IdentityStatus.UNKNOWN, None, None, (),
        "terminal_broker_metadata_unavailable",
    )


@dataclass(frozen=True)
class RuleDocumentSnapshot:
    firm_id: str
    product_id: str
    phase: str
    version: str
    official_source_url: str
    retrieved_at_utc: str
    effective_from_utc: str
    content_sha256: str
    source_document_ref: str
    imported_by: str

    def validate(self, *, official_domains: tuple[str, ...]) -> None:
        for field in (
            "firm_id", "product_id", "phase", "version",
            "official_source_url", "content_sha256",
            "source_document_ref", "imported_by",
        ):
            value = getattr(self, field)
            if not isinstance(value, str) or not value.strip():
                raise IdentityGuardError(f"rule_snapshot_{field}_required")
        if self.phase not in {"challenge", "verification", "funded"}:
            raise IdentityGuardError("rule_snapshot_phase_invalid")
        if not re.fullmatch(r"[0-9a-fA-F]{64}", self.content_sha256):
            raise IdentityGuardError("rule_snapshot_sha256_invalid")
        if not _host_allowed(self.official_source_url, official_domains):
            raise IdentityGuardError("rule_source_not_on_owner_reviewed_official_domain")
        retrieved = _utc(self.retrieved_at_utc, "rule_retrieved_at_utc")
        effective = _utc(self.effective_from_utc, "rule_effective_from_utc")
        if effective < datetime(2000, 1, 1, tzinfo=timezone.utc):
            raise IdentityGuardError("rule_effective_date_out_of_supported_range")
        if retrieved < datetime(2000, 1, 1, tzinfo=timezone.utc):
            raise IdentityGuardError("rule_retrieval_date_out_of_supported_range")


@dataclass(frozen=True)
class RuleUpdateAssessment:
    status: RuleUpdateStatus
    activate_candidate: bool
    execution_allowed: bool
    reason: str


def assess_rule_update(
    identity: PropFirmIdentityAssessment,
    alias_record: PropFirmAliasRecord,
    *,
    current: RuleDocumentSnapshot | None,
    candidate: RuleDocumentSnapshot,
) -> RuleUpdateAssessment:
    """Detect imported rule-document changes; owner approval is always separate."""
    alias_record.validate()
    if (identity.status is not IdentityStatus.OWNER_REVIEWED_MATCH
            or identity.firm_id != alias_record.firm_id):
        return RuleUpdateAssessment(
            RuleUpdateStatus.RULE_UNVERIFIED, False, False,
            "prop_firm_identity_not_owner_reviewed",
        )
    try:
        candidate.validate(official_domains=alias_record.official_domains)
    except IdentityGuardError:
        return RuleUpdateAssessment(
            RuleUpdateStatus.RULE_UNVERIFIED, False, False,
            "candidate_rule_document_invalid_or_untrusted",
        )
    if candidate.firm_id != alias_record.firm_id:
        return RuleUpdateAssessment(
            RuleUpdateStatus.RULE_UNVERIFIED, False, False,
            "candidate_firm_identity_mismatch",
        )
    if current is None:
        return RuleUpdateAssessment(
            RuleUpdateStatus.UPDATE_DETECTED, False, False,
            "initial_rule_snapshot_requires_owner_review",
        )
    try:
        current.validate(official_domains=alias_record.official_domains)
    except IdentityGuardError:
        return RuleUpdateAssessment(
            RuleUpdateStatus.RULE_UNVERIFIED, False, False,
            "current_rule_snapshot_invalid_or_untrusted",
        )
    if (current.firm_id, current.product_id, current.phase) != (
        candidate.firm_id, candidate.product_id, candidate.phase,
    ):
        return RuleUpdateAssessment(
            RuleUpdateStatus.RULE_UNVERIFIED, False, False,
            "candidate_product_or_phase_mismatch",
        )
    if (current.version, current.content_sha256.lower()) == (
        candidate.version, candidate.content_sha256.lower(),
    ):
        return RuleUpdateAssessment(
            RuleUpdateStatus.CURRENT, False, False,
            "no_rule_document_change_detected",
        )
    return RuleUpdateAssessment(
        RuleUpdateStatus.UPDATE_DETECTED, False, False,
        "new_rule_document_detected_pending_owner_review; prior_rules_not_auto_replaced",
    )
