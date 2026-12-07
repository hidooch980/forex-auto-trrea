from __future__ import annotations

import unittest
from dataclasses import replace

from mgx.gfimac import (
    CostClass, DataRecord, DataStatus, DomainState, FreshnessPolicy,
    GFIMACError, SourceContract, SourceRegistry, SourceStatus, DOMAINS,
    assess_record, fuse_evidence, validate_domain_registry,
)


def source(source_id="src-a", *, status=SourceStatus.REVIEWED):
    return SourceContract(
        source_id=source_id, provider_name="Example Provider",
        source_type="market_data", official_url="https://example.com/data",
        data_categories=("spot_quote",), terms_reference="https://example.com/terms",
        cost_class=CostClass.FREE, rate_limit_reference="published quota",
        coverage=("EURUSD",), auth_method="none", update_cadence_seconds=1,
        status=status, reviewed_at_utc="2026-12-04T09:00:00Z" if status in (SourceStatus.REVIEWED, SourceStatus.CONNECTED) else None,
        connected_at_utc="2026-12-04T09:01:00Z" if status is SourceStatus.CONNECTED else None,
    )


def record(record_id="r1", source_id="src-a", value=1.1, **kwargs):
    values = dict(
        record_id=record_id, source_id=source_id, source_version="v1",
        symbol="EURUSD", asset_class="FX", category="spot_quote",
        event_time_utc="2026-12-04T09:59:58Z",
        receive_time_utc="2026-12-04T09:59:59Z",
        processing_time_utc="2026-12-04T10:00:00Z",
        timezone_name="UTC", value=value, unit="price",
        quality_status=DataStatus.VALID, confidence_metadata={"method": "direct"},
        version="1", market_scope="BROKER_A_SPOT", rights_basis="public_terms",
    )
    values.update(kwargs)
    return DataRecord(**values)




def fuse_with_healthy_fixture_sources(records, **kwargs):
    rows = tuple(records)
    kwargs.setdefault(
        "source_health_by_id",
        {row.source_id: "RECENT_SUCCESS_REPORTED" for row in rows},
    )
    return fuse_evidence(rows, **kwargs)


class GFIMACTests(unittest.TestCase):
    def setUp(self):
        self.policy = FreshnessPolicy("spot_quote", 10)
        self.now = "2026-12-04T10:00:00Z"

    def test_source_health_is_required_by_default_in_fusion(self):
        registry = SourceRegistry([source()])
        result = fuse_evidence(
            [record()], policies={"spot_quote": self.policy}, as_of_utc=self.now,
            source_registry=registry,
        )
        self.assertEqual(result.status, "INSUFFICIENT_DATA")
        self.assertEqual(result.rejected_record_ids, ("r1",))

    def test_source_health_state_controls_fusion_freshness(self):
        registry = SourceRegistry([source()])
        stale = fuse_evidence(
            [record()], policies={"spot_quote": self.policy}, as_of_utc=self.now,
            source_registry=registry, source_health_by_id={"src-a": "OBSERVATION_STALE"},
        )
        healthy = fuse_evidence(
            [record()], policies={"spot_quote": self.policy}, as_of_utc=self.now,
            source_registry=registry, source_health_by_id={"src-a": "RECENT_SUCCESS_REPORTED"},
        )
        self.assertEqual(stale.status, "INSUFFICIENT_DATA")
        self.assertEqual(healthy.accepted_record_ids, ("r1",))

    def test_failed_or_future_source_observation_is_invalid(self):
        registry = SourceRegistry([source()])
        for state in ("FAILURE_REPORTED", "INVALID_FUTURE_OBSERVATION", "DISABLED"):
            with self.subTest(state=state):
                result = fuse_evidence(
                    [record()], policies={"spot_quote": self.policy},
                    as_of_utc=self.now, source_registry=registry,
                    source_health_by_id={"src-a": state},
                )
                self.assertEqual(result.status, "INSUFFICIENT_DATA")
                self.assertEqual(result.rejected_record_ids, ("r1",))

    def test_fusion_health_bypass_requires_explicit_opt_out(self):
        registry = SourceRegistry([source()])
        result = fuse_evidence(
            [record()], policies={"spot_quote": self.policy}, as_of_utc=self.now,
            source_registry=registry, require_source_health=False,
        )
        self.assertEqual(result.accepted_record_ids, ("r1",))

    def test_exactly_twenty_unique_domains_and_no_false_active_provider_claim(self):
        validate_domain_registry()
        self.assertEqual(len(DOMAINS), 20)
        self.assertEqual(len({d.domain_id for d in DOMAINS}), 20)
        self.assertTrue(any(d.state is DomainState.CONTRACT_ONLY for d in DOMAINS))

    def test_sessions_domain_points_to_dst_safe_calendar_without_claiming_live_feed(self):
        sessions = next(domain for domain in DOMAINS if domain.domain_id == "SESSIONS")
        self.assertEqual(sessions.state, DomainState.PARTIAL)
        self.assertIn("mgx/session_calendar.py", sessions.existing_modules)
        self.assertIn("ambiguous_dst_boundary_without_explicit_fold", sessions.hard_stops)

    def test_source_registry_rejects_duplicate_ids_and_non_https_official_url(self):
        registry = SourceRegistry([source()])
        with self.assertRaisesRegex(GFIMACError, "already_registered"):
            registry.register(source())
        with self.assertRaisesRegex(GFIMACError, "must_be_https"):
            replace(source(), official_url="http://example.com").validate()

    def test_direct_assessment_without_source_is_unverified(self):
        status = assess_record(record(), policy=self.policy, as_of_utc=self.now)
        self.assertEqual(status, DataStatus.UNVERIFIED)

    def test_unspecified_market_scope_is_rejected(self):
        with self.assertRaisesRegex(GFIMACError, "market_scope_must_be_explicit"):
            replace(record(), market_scope="UNSPECIFIED").validate()

    def test_reviewed_source_assessment_passes(self):
        status = assess_record(record(), policy=self.policy, as_of_utc=self.now, source=source(), source_health_state="RECENT_SUCCESS_REPORTED")
        self.assertEqual(status, DataStatus.VALID)

    def test_source_coverage_must_include_record_symbol(self):
        uncovered = replace(source(), coverage=("GBPUSD",))
        self.assertEqual(
            assess_record(
                record(), policy=self.policy, as_of_utc=self.now,
                source=uncovered, source_health_state="RECENT_SUCCESS_REPORTED",
            ),
            DataStatus.INVALID,
        )

    def test_future_source_review_or_connection_timestamp_is_rejected(self):
        future_review = replace(source(), reviewed_at_utc="2026-12-04T10:00:01Z")
        future_connection = replace(
            source(status=SourceStatus.CONNECTED),
            connected_at_utc="2026-12-04T10:00:01Z",
        )
        for candidate in (future_review, future_connection):
            with self.subTest(candidate=candidate.status):
                self.assertEqual(
                    assess_record(
                        record(), policy=self.policy, as_of_utc=self.now,
                        source=candidate, source_health_state="RECENT_SUCCESS_REPORTED",
                    ),
                    DataStatus.INVALID,
                )

    def test_unverified_source_and_unknown_cost_are_not_valid(self):
        unreviewed = source(status=SourceStatus.REGISTERED_UNVERIFIED)
        self.assertEqual(assess_record(record(), policy=self.policy, as_of_utc=self.now, source=unreviewed, source_health_state="RECENT_SUCCESS_REPORTED"), DataStatus.UNVERIFIED)
        paid_unknown = replace(source(), cost_class=CostClass.UNKNOWN)
        self.assertEqual(assess_record(record(), policy=self.policy, as_of_utc=self.now, source=paid_unknown, source_health_state="RECENT_SUCCESS_REPORTED"), DataStatus.UNVERIFIED)

    def test_disabled_source_and_category_mismatch_rejected(self):
        disabled = replace(source(), status=SourceStatus.DISABLED, reviewed_at_utc=None)
        self.assertEqual(assess_record(record(), policy=self.policy, as_of_utc=self.now, source=disabled), DataStatus.INVALID)
        mismatch = replace(source(), data_categories=("news",))
        self.assertEqual(assess_record(record(), policy=self.policy, as_of_utc=self.now, source=mismatch), DataStatus.INVALID)

    def test_stale_and_future_records_rejected(self):
        stale = record(event_time_utc="2026-12-04T09:00:00Z", receive_time_utc="2026-12-04T09:00:01Z", processing_time_utc="2026-12-04T10:00:00Z")
        future = record(event_time_utc="2026-12-04T10:01:00Z", receive_time_utc="2026-12-04T10:01:01Z", processing_time_utc="2026-12-04T10:01:02Z")
        self.assertEqual(assess_record(stale, policy=self.policy, as_of_utc=self.now, source=source(), source_health_state="RECENT_SUCCESS_REPORTED"), DataStatus.STALE)
        self.assertEqual(assess_record(future, policy=self.policy, as_of_utc=self.now, source=source(), source_health_state="RECENT_SUCCESS_REPORTED"), DataStatus.INVALID)

    def test_invalid_timezone_and_quality_enum_are_rejected(self):
        with self.assertRaisesRegex(GFIMACError, "valid_iana_zone"):
            replace(record(), timezone_name="Mars/Olympus").validate()
        with self.assertRaisesRegex(GFIMACError, "supported_enum"):
            replace(record(), quality_status="VALID").validate()

    def test_invalid_source_enum_and_embedded_url_credentials_rejected(self):
        with self.assertRaisesRegex(GFIMACError, "supported_enums"):
            replace(source(), status="REVIEWED").validate()
        with self.assertRaisesRegex(GFIMACError, "embedded_credentials"):
            replace(source(), official_url="https://user:pass@example.com/data").validate()

    def test_invalid_conflict_tolerance_is_rejected_even_without_conflict(self):
        with self.assertRaisesRegex(GFIMACError, "conflict_tolerance_invalid"):
            fuse_with_healthy_fixture_sources(
                [record()], policies={"spot_quote": self.policy}, as_of_utc=self.now,
                source_registry=SourceRegistry([source()]),
                conflict_tolerance={"spot_quote": float("nan")},
            )

    def test_timestamp_order_and_nonfinite_values_rejected(self):
        with self.assertRaisesRegex(GFIMACError, "event_time_after_receive"):
            replace(record(), event_time_utc="2026-12-04T10:00:01Z").validate()
        with self.assertRaises(GFIMACError):
            replace(record(), value=float("nan")).validate()

    def test_fusion_detects_conflicting_same_market_records(self):
        registry = SourceRegistry([source("src-a"), source("src-b")])
        result = fuse_with_healthy_fixture_sources(
            [record("a", "src-a", 1.1000), record("b", "src-b", 1.1050)],
            policies={"spot_quote": self.policy}, as_of_utc=self.now,
            source_registry=registry, conflict_tolerance={"spot_quote": 0.001},
        )
        self.assertEqual(result.status, "CONFLICTED")
        self.assertFalse(result.accepted_record_ids)
        self.assertEqual(set(result.rejected_record_ids), {"a", "b"})
        self.assertEqual(result.conflicts[0].disposition, "WAIT_REVIEW_REQUIRED")

    def test_time_series_movement_is_not_misclassified_as_source_conflict(self):
        later = record(
            "b", "src-b", 1.2,
            event_time_utc="2026-12-04T10:00:20Z",
            receive_time_utc="2026-12-04T10:00:21Z",
            processing_time_utc="2026-12-04T10:00:22Z",
        )
        result = fuse_with_healthy_fixture_sources(
            [record("a", "src-a", 1.1), later],
            policies={"spot_quote": FreshnessPolicy("spot_quote", 120)},
            as_of_utc="2026-12-04T10:00:22Z",
            source_registry=SourceRegistry([source("src-a"), source("src-b")]),
            time_tolerance_seconds={"spot_quote": 2},
        )
        self.assertEqual(result.status, "VALID")
        self.assertFalse(result.conflicts)
        self.assertEqual(set(result.accepted_record_ids), {"a", "b"})

    def test_same_source_repeated_observations_are_not_cross_source_conflicts(self):
        later = record(
            "later", "src-a", 1.2,
            event_time_utc="2026-12-04T09:59:59Z",
            receive_time_utc="2026-12-04T10:00:00Z",
            processing_time_utc="2026-12-04T10:00:00Z",
        )
        result = fuse_with_healthy_fixture_sources(
            [record("first", "src-a", 1.1), later],
            policies={"spot_quote": self.policy},
            as_of_utc=self.now,
            source_registry=SourceRegistry([source("src-a")]),
            time_tolerance_seconds={"spot_quote": 2},
        )
        self.assertEqual(result.status, "VALID")
        self.assertFalse(result.conflicts)

    def test_cross_source_conflict_requires_time_alignment_window(self):
        near = record(
            "near", "src-b", 1.105,
            event_time_utc="2026-12-04T09:59:59Z",
            receive_time_utc="2026-12-04T10:00:00Z",
            processing_time_utc="2026-12-04T10:00:00Z",
        )
        result = fuse_with_healthy_fixture_sources(
            [record("base", "src-a", 1.1), near],
            policies={"spot_quote": self.policy},
            as_of_utc=self.now,
            source_registry=SourceRegistry([source("src-a"), source("src-b")]),
            conflict_tolerance={"spot_quote": 0.001},
            time_tolerance_seconds={"spot_quote": 2},
        )
        self.assertEqual(result.status, "CONFLICTED")
        self.assertEqual(set(result.rejected_record_ids), {"base", "near"})

    def test_unlike_market_scopes_are_not_compared_as_conflicts(self):
        result = fuse_with_healthy_fixture_sources(
            [record("a", value=1.1, market_scope="BROKER_A_SPOT"),
             record("b", source_id="src-b", value=1.2, market_scope="BROKER_B_CFD")],
            policies={"spot_quote": self.policy}, as_of_utc=self.now,
            source_registry=SourceRegistry([source("src-a"), source("src-b")]),
        )
        self.assertEqual(result.status, "VALID")
        self.assertEqual(set(result.accepted_record_ids), {"a", "b"})

    def test_duplicate_record_ids_are_rejected(self):
        row = record()
        result = fuse_with_healthy_fixture_sources([row, row], policies={"spot_quote": self.policy}, as_of_utc=self.now, source_registry=SourceRegistry([source()]))
        self.assertEqual(result.accepted_record_ids, ())
        self.assertEqual(result.rejected_record_ids, ("r1",))

    def test_missing_source_registry_makes_evidence_unverified(self):
        result = fuse_with_healthy_fixture_sources([record()], policies={"spot_quote": self.policy}, as_of_utc=self.now)
        self.assertEqual(result.status, "INSUFFICIENT_DATA")
        self.assertEqual(result.rejected_record_ids, ("r1",))

    def test_missing_policy_is_rejected(self):
        result = fuse_with_healthy_fixture_sources([record()], policies={}, as_of_utc=self.now)
        self.assertEqual(result.status, "INSUFFICIENT_DATA")
        self.assertEqual(result.rejected_record_ids, ("r1",))

    def test_fusion_hash_is_deterministic_and_input_order_independent(self):
        rows = [record("a", value=1.1), record("b", source_id="src-b", value=1.1)]
        kwargs = dict(policies={"spot_quote": self.policy}, as_of_utc=self.now, source_registry=SourceRegistry([source("src-a"), source("src-b")]))
        first = fuse_with_healthy_fixture_sources(rows, **kwargs)
        second = fuse_with_healthy_fixture_sources(list(reversed(rows)), **kwargs)
        self.assertEqual(first.evidence_hash, second.evidence_hash)

    def test_warning_is_visible_without_claiming_clean_data(self):
        warning = replace(record(), quality_status=DataStatus.VALID_WITH_WARNING)
        result = fuse_with_healthy_fixture_sources([warning], policies={"spot_quote": self.policy}, as_of_utc=self.now, source_registry=SourceRegistry([source()]))
        self.assertEqual(result.status, "VALID_WITH_WARNINGS")
        self.assertEqual(result.warning_record_ids, ("r1",))


    def test_health_state_matrix_fails_closed_for_all_non_success_states(self):
        registry = SourceRegistry([source()])
        blocked_states = (
            None, "NO_OBSERVATION", "SOURCE_UNREVIEWED", "OBSERVATION_STALE",
            "FAILURE_REPORTED", "INVALID_FUTURE_OBSERVATION", "DISABLED",
            "UNKNOWN", "LIVE_CONNECTED",
        )
        for state in blocked_states:
            with self.subTest(state=state):
                health = {} if state is None else {"src-a": state}
                result = fuse_evidence(
                    [record()], policies={"spot_quote": self.policy},
                    as_of_utc=self.now, source_registry=registry,
                    source_health_by_id=health,
                )
                self.assertEqual(result.status, "INSUFFICIENT_DATA")
                self.assertEqual(result.accepted_record_ids, ())
                self.assertEqual(result.rejected_record_ids, ("r1",))

    def test_health_state_matrix_allows_only_recent_success_reported(self):
        registry = SourceRegistry([source()])
        for state in ("RECENT_SUCCESS_REPORTED",):
            with self.subTest(state=state):
                result = fuse_evidence(
                    [record()], policies={"spot_quote": self.policy},
                    as_of_utc=self.now, source_registry=registry,
                    source_health_by_id={"src-a": state},
                )
                self.assertEqual(result.status, "VALID")
                self.assertEqual(result.accepted_record_ids, ("r1",))

    def test_health_mapping_rejects_non_string_values_and_invalid_keys(self):
        registry = SourceRegistry([source()])
        invalid_mappings = (
            {"src-a": None}, {"src-a": 1}, {"": "RECENT_SUCCESS_REPORTED"},
            {None: "RECENT_SUCCESS_REPORTED"},
        )
        for mapping in invalid_mappings:
            with self.subTest(mapping=mapping):
                with self.assertRaisesRegex(GFIMACError, "source_health_by_id"):
                    fuse_evidence(
                        [record()], policies={"spot_quote": self.policy},
                        as_of_utc=self.now, source_registry=registry,
                        source_health_by_id=mapping,
                    )


if __name__ == "__main__":
    unittest.main()
