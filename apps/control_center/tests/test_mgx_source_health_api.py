from __future__ import annotations

import secrets

import pytest
from pydantic import ValidationError

from backend import app as app_module
from backend import auth
from mgx.integrated_store import MGXIntegratedStore


def make_request(role: str, method: str = "GET", monkeypatch=None):
    account_role = "trader" if role == "admin" else role
    user = auth.add_user(
        "source_api_" + role + "_" + secrets.token_hex(4),
        "a-long-test-password-2026", account_role,
    )
    if role == "admin":
        # Promote only this isolated test account in the test database;
        # production account provisioning remains unchanged.
        with auth._connect() as db:
            db.execute("UPDATE users SET role = 'admin' WHERE id = ?", (user["id"],))
    token, csrf, _ = auth.create_session(user["id"])
    return type("Request", (), {
        "cookies": {"forex_session": token},
        "headers": {"x-csrf-token": csrf},
        "method": method,
    })()
def install_store(tmp_path, monkeypatch):
    store = MGXIntegratedStore.create_new(tmp_path / "mgx-integrated.sqlite3")
    monkeypatch.setattr(app_module, "MGX_STORE", store)
    monkeypatch.setattr(app_module, "MGX_JOURNAL", store.phase3)
    return store


def source_payload(**overrides):
    values = dict(
        source_id="manual-feed-a", provider_name="Example Provider",
        source_type="market_data", official_url="https://example.test/quotes",
        data_categories=["spot_quote"], terms_reference="https://example.test/terms",
        cost_class="FREE", rate_limit_reference="published quota",
        coverage=["EURUSD"], auth_method="none", update_cadence_seconds=60,
        status="REVIEWED", reviewed_at_utc="2026-12-05T00:00:00Z",
        expected_revision=0, event_id="source-register-1",
        recorded_at_utc="2026-12-05T00:00:01Z",
        idempotency_key="source-register-idem-1",
    )
    values.update(overrides)
    return app_module.MGXSourcePayload(**values)


def test_admin_can_register_source_and_read_its_revision(tmp_path, monkeypatch):
    install_store(tmp_path, monkeypatch)
    request = make_request("admin", "POST")
    result = app_module.mgx_register_source(source_payload(), request)
    assert result == {
        "ok": True, "source_id": "manual-feed-a", "revision": 1,
        "provider_connected": False, "execution_allowed": False,
    }
    listed = app_module.mgx_sources(make_request("viewer"))
    assert listed["connected_provider_count"] == 0
    assert listed["live_data_available"] is False
    assert listed["sources"][0]["source_id"] == "manual-feed-a"
    history = app_module.mgx_source_history("manual-feed-a", make_request("viewer"))
    assert history["revisions"][0]["revision"] == 1


def test_only_admin_can_register_sources(tmp_path, monkeypatch):
    install_store(tmp_path, monkeypatch)
    with pytest.raises(app_module.HTTPException) as exc:
        app_module.mgx_register_source(source_payload(), make_request("analyst", "POST"))
    assert exc.value.status_code == 403


def test_connected_status_is_not_accepted_by_offline_registry_api():
    with pytest.raises(ValidationError):
        source_payload(status="CONNECTED", reviewed_at_utc="2026-12-05T00:00:00Z")


def test_manual_health_observation_is_audited_but_not_claimed_as_live_check(tmp_path, monkeypatch):
    install_store(tmp_path, monkeypatch)
    app_module.mgx_register_source(source_payload(), make_request("admin", "POST", monkeypatch))
    observation = app_module.MGXSourceObservationPayload(
        outcome="SUCCESS", observed_at_utc="2026-12-05T00:00:02Z",
        latency_ms=35, event_id="health-observation-1",
        recorded_at_utc="2026-12-05T00:00:03Z",
        idempotency_key="health-observation-idem-1",
    )
    result = app_module.mgx_record_source_observation(
        "manual-feed-a", observation, make_request("admin", "POST", monkeypatch),
    )
    assert result["observation_recorded"] is True
    assert result["provider_checked_by_server"] is False

    health = app_module.mgx_source_health(
        make_request("viewer"), as_of_utc="2026-12-05T00:00:10Z",
    )
    assert health["health_states"]["manual-feed-a"] == "RECENT_SUCCESS_REPORTED"
    assert health["provider_checks_are_automatic"] is False


def test_integrity_endpoint_reports_both_local_chains(tmp_path, monkeypatch):
    store = install_store(tmp_path, monkeypatch)
    result = app_module.mgx_integrity(make_request("viewer"))
    assert result["integrity_valid"] is True
    assert result["phase3_event_count"] == 0
    assert result["source_event_count"] == 0
    assert result["execution_allowed"] is False



def provider_batch_payload(**overrides):
    record = dict(
        record_id="record-1", source_id="manual-feed-a", source_version="v1",
        symbol="EURUSD", asset_class="FX", category="spot_quote",
        event_time_utc="2026-12-05T00:00:05Z",
        receive_time_utc="2026-12-05T00:00:06Z",
        processing_time_utc="2026-12-05T00:00:07Z",
        timezone_name="UTC", value=1.1, unit="price",
        quality_status="VALID", confidence_metadata={"method": "fixture"},
        version="1", market_scope="BROKER_A_SPOT", rights_basis="public_terms",
    )
    values = dict(
        request={
            "request_id": "request-1", "symbol": "EURUSD", "asset_class": "FX",
            "category": "spot_quote", "market_scope": "BROKER_A_SPOT",
            "as_of_utc": "2026-12-05T00:00:10Z", "max_age_seconds": 30,
        },
        request_id="request-1", source_id="manual-feed-a", source_revision=1,
        adapter_id="fixture-adapter", adapter_version="1.0", source_version="v1",
        rights_basis="public_terms", received_at_utc="2026-12-05T00:00:08Z",
        complete=True, records=[record], recorded_at_utc="2026-12-05T00:00:09Z",
    )
    values.update(overrides)
    return app_module.MGXProviderBatchPayload(**values)


def test_admin_can_ingest_provider_batch_and_read_replay_without_health_claim(tmp_path, monkeypatch):
    install_store(tmp_path, monkeypatch)
    app_module.mgx_register_source(source_payload(), make_request("admin", "POST"))
    result = app_module.mgx_ingest_provider_batch(
        provider_batch_payload(), make_request("admin", "POST"),
    )
    assert result["ok"] is True
    assert result["persisted"] is True
    assert result["disposition"] == "ACCEPTED"
    assert result["source_health_observation_created"] is False
    assert result["provider_connected"] is False

    batches = app_module.mgx_list_provider_batches(make_request("viewer"))
    assert len(batches["batches"]) == 1
    assert batches["batches"][0]["record_count"] == 1

    replay = app_module.mgx_replay_provider_records(
        make_request("analyst"), as_of_utc="2026-12-05T00:00:10Z",
    )
    assert replay["record_count"] == 1
    assert replay["records"][0]["record_id"] == "record-1"
    health = app_module.mgx_source_health(
        make_request("viewer"), as_of_utc="2026-12-05T00:00:10Z",
    )
    assert health["health_states"]["manual-feed-a"] == "NO_OBSERVATION"


def test_viewer_cannot_read_raw_provider_records(tmp_path, monkeypatch):
    install_store(tmp_path, monkeypatch)
    with pytest.raises(app_module.HTTPException) as exc:
        app_module.mgx_replay_provider_records(
            make_request("viewer"), as_of_utc="2026-12-05T00:00:10Z",
        )
    assert exc.value.status_code == 403


def test_only_admin_can_ingest_provider_batches(tmp_path, monkeypatch):
    install_store(tmp_path, monkeypatch)
    app_module.mgx_register_source(source_payload(), make_request("admin", "POST"))
    with pytest.raises(app_module.HTTPException) as exc:
        app_module.mgx_ingest_provider_batch(
            provider_batch_payload(), make_request("analyst", "POST"),
        )
    assert exc.value.status_code == 403


def test_partial_provider_batch_is_not_persisted_by_control_center(tmp_path, monkeypatch):
    install_store(tmp_path, monkeypatch)
    app_module.mgx_register_source(source_payload(), make_request("admin", "POST"))
    result = app_module.mgx_ingest_provider_batch(
        provider_batch_payload(complete=False), make_request("admin", "POST"),
    )
    assert result["persisted"] is False
    assert result["disposition"] == "PARTIAL"
    assert app_module.mgx_list_provider_batches(make_request("viewer"))["batches"] == []


def test_control_center_rejects_stale_provider_source_revision(tmp_path, monkeypatch):
    install_store(tmp_path, monkeypatch)
    app_module.mgx_register_source(source_payload(), make_request("admin", "POST"))
    with pytest.raises(app_module.HTTPException) as exc:
        app_module.mgx_ingest_provider_batch(
            provider_batch_payload(source_revision=2),
            make_request("admin", "POST"),
        )
    assert exc.value.status_code == 400


def test_provider_batch_api_pagination_advances_across_non_market_events(tmp_path, monkeypatch):
    store = install_store(tmp_path, monkeypatch)
    app_module.mgx_register_source(source_payload(), make_request("admin", "POST"))
    store.phase3.append(
        event_id="before-market-event", event_type="research_artifact",
        subject_id="research-1", actor_ref="test:admin",
        recorded_at_utc="2026-12-05T00:00:01Z",
        idempotency_key="before-market-event-idem",
        payload={"kind": "test"},
    )
    app_module.mgx_ingest_provider_batch(
        provider_batch_payload(), make_request("admin", "POST"),
    )
    store.phase3.append(
        event_id="after-market-event", event_type="analysis_run",
        subject_id="analysis-1", actor_ref="test:admin",
        recorded_at_utc="2026-12-05T00:00:10Z",
        idempotency_key="after-market-event-idem",
        payload={"kind": "test"},
    )

    first = app_module.mgx_list_provider_batches(
        make_request("viewer"), after_sequence=0, limit=1,
    )
    assert first["batches"] == []
    assert first["next_after_sequence"] == 1
    assert first["has_more"] is True

    second = app_module.mgx_list_provider_batches(
        make_request("viewer"), after_sequence=first["next_after_sequence"], limit=1,
    )
    assert len(second["batches"]) == 1
    assert second["batches"][0]["sequence"] == 2
    assert second["next_after_sequence"] == 2
    assert second["has_more"] is True

    third = app_module.mgx_list_provider_batches(
        make_request("viewer"), after_sequence=second["next_after_sequence"], limit=1,
    )
    assert third["batches"] == []
    assert third["next_after_sequence"] == 3
    assert third["has_more"] is False


def _append_research_gate_event(
    store, *, event_id="research-gate-1", sequence_time="2026-12-05T00:00:02Z",
    execution_allowed=False, row_execution_allowed=None,
):
    store.phase3.append(
        event_id=event_id, event_type="research_gate_decision",
        subject_id=event_id, actor_ref="local-user:test",
        recorded_at_utc=sequence_time, idempotency_key=event_id,
        payload={
            "schema_version": "MGX_RESEARCH_GATE_DECISION_V1",
            "evaluation_count": 1,
            "human_approval_required": True,
            "execution_allowed": execution_allowed,
            "evaluations": [{
                "opportunity_id": "opp-1",
                "scan_disposition": "CANDIDATE_FOR_HUMAN_REVIEW",
                "research_disposition": "INSUFFICIENT_DATA",
                "reasons": ["strategy_validation_report_missing"],
                "human_approval_required": True,
                "execution_allowed": (
                    execution_allowed if row_execution_allowed is None else row_execution_allowed
                ),
                "strategy_validation": {
                    "report_hash": "a" * 64, "strategy_id": "strategy-v1",
                    "source_ids": ["private-source"], "evidence_ids": ["private-evidence"],
                },
                "pre_trade_council": {
                    "report_hash": "b" * 64, "status": "READY_FOR_HUMAN_REVIEW",
                },
                "account_risk": {
                    "account_id": "private-account", "guard_status": "BLOCKED",
                },
            }],
        },
    )


def test_viewer_can_read_redacted_research_gate_audit_decisions(tmp_path, monkeypatch):
    store = install_store(tmp_path, monkeypatch)
    _append_research_gate_event(store)
    result = app_module.mgx_list_research_gate_decisions(make_request("viewer"))
    assert len(result["decisions"]) == 1
    row = result["decisions"][0]["evaluations"][0]
    assert row["opportunity_id"] == "opp-1"
    assert row["research_disposition"] == "INSUFFICIENT_DATA"
    assert row["strategy_validation_hash"] == "a" * 64
    assert row["pre_trade_council_hash"] == "b" * 64
    assert row["account_guard_status"] == "BLOCKED"
    assert row["human_approval_required"] is True
    assert row["execution_allowed"] is False
    assert "account_id" not in row
    assert "source_ids" not in row
    assert "evidence_ids" not in row
    assert result["execution_allowed"] is False
    assert store.verify()


def test_viewer_research_gate_audit_exposes_verified_ranking_reference(tmp_path, monkeypatch):
    store = install_store(tmp_path, monkeypatch)
    store.phase3.append(
        event_id="ranking-api-run", event_type="analysis_run",
        subject_id="ranking-api-run", actor_ref="test",
        recorded_at_utc="2026-12-05T00:00:01Z",
        idempotency_key="ranking-api-run",
        payload={
            "schema_version": "MGX_RESEARCH_OPPORTUNITY_RANKING_V1",
            "run_id": "ranking-api-run",
            "as_of_utc": "2026-12-05T00:00:01Z",
            "opportunity_count": 1,
            "opportunities": [{
                "opportunity_id": "api-candidate",
                "instrument_id": "EURUSD",
                "strategy_id": "strategy-api",
                "as_of_utc": "2026-12-05T00:00:00Z",
            }],
            "human_review_required": True,
            "execution_allowed": False,
        },
    )
    ranking = store.phase3.get_event("ranking-api-run")
    store.phase3.append(
        event_id="gate-api-run", event_type="research_gate_decision",
        subject_id="gate-api-run", actor_ref="test",
        recorded_at_utc="2026-12-05T00:00:02Z",
        idempotency_key="gate-api-run",
        payload={
            "schema_version": "MGX_RESEARCH_GATE_DECISION_V1",
            "evaluation_count": 1,
            "human_approval_required": True,
            "execution_allowed": False,
            "ranking_reference": {
                "event_id": ranking.event_id,
                "event_type": ranking.event_type,
                "sequence": ranking.sequence,
                "event_hash": ranking.event_hash,
            },
            "evaluations": [{
                "opportunity_id": "api-candidate",
                "scan_disposition": "CANDIDATE_FOR_HUMAN_REVIEW",
                "research_disposition": "INSUFFICIENT_DATA",
                "reasons": ["test_blocked"],
                "human_approval_required": True,
                "execution_allowed": False,
                "strategy_validation": None,
                "pre_trade_council": None,
                "account_risk": None,
            }],
        },
    )
    result = app_module.mgx_list_research_gate_decisions(make_request("viewer"))
    assert result["decisions"][0]["ranking_reference"] == {
        "event_id": "ranking-api-run",
        "event_type": "analysis_run",
        "sequence": ranking.sequence,
        "event_hash": ranking.event_hash,
    }


@pytest.mark.parametrize(
    ("top_level_execution", "row_execution"),
    ((True, False), (False, True)),
)
def test_research_gate_audit_api_rejects_execution_authority_flags(
    tmp_path, monkeypatch, top_level_execution, row_execution,
):
    install_store(tmp_path, monkeypatch)
    _append_research_gate_event(
        app_module.MGX_STORE,
        event_id="invalid-authority-event",
        execution_allowed=top_level_execution,
        row_execution_allowed=row_execution,
    )
    with pytest.raises(app_module.HTTPException) as exc:
        app_module.mgx_list_research_gate_decisions(make_request("viewer"))
    assert exc.value.status_code == 503


def test_research_gate_audit_pagination_advances_over_other_event_types(tmp_path, monkeypatch):
    store = install_store(tmp_path, monkeypatch)
    store.phase3.append(
        event_id="before-research-gate", event_type="research_artifact",
        subject_id="research-0", actor_ref="test",
        recorded_at_utc="2026-12-05T00:00:01Z",
        idempotency_key="before-research-gate",
        payload={"kind": "test"},
    )
    _append_research_gate_event(store)
    store.phase3.append(
        event_id="after-research-gate", event_type="analysis_run",
        subject_id="analysis-2", actor_ref="test",
        recorded_at_utc="2026-12-05T00:00:03Z",
        idempotency_key="after-research-gate",
        payload={"kind": "test"},
    )

    first = app_module.mgx_list_research_gate_decisions(
        make_request("viewer"), after_sequence=0, limit=1,
    )
    assert first["decisions"] == []
    assert first["next_after_sequence"] == 1
    assert first["has_more"] is True

    second = app_module.mgx_list_research_gate_decisions(
        make_request("viewer"), after_sequence=first["next_after_sequence"], limit=1,
    )
    assert len(second["decisions"]) == 1
    assert second["decisions"][0]["sequence"] == 2
    assert second["next_after_sequence"] == 2
    assert second["has_more"] is True

    third = app_module.mgx_list_research_gate_decisions(
        make_request("viewer"), after_sequence=second["next_after_sequence"], limit=1,
    )
    assert third["decisions"] == []
    assert third["next_after_sequence"] == 3
    assert third["has_more"] is False


def test_research_gate_audit_api_rejects_invalid_pagination(tmp_path, monkeypatch):
    install_store(tmp_path, monkeypatch)
    with pytest.raises(app_module.HTTPException) as exc:
        app_module.mgx_list_research_gate_decisions(
            make_request("viewer"), after_sequence=-1, limit=10,
        )
    assert exc.value.status_code == 400


def test_provider_batch_page_rejects_invalid_pagination_arguments(tmp_path, monkeypatch):
    store = install_store(tmp_path, monkeypatch)
    with pytest.raises(app_module.IntegratedStoreError):
        store.list_provider_batches_page(after_sequence=True, limit=10)
    with pytest.raises(app_module.IntegratedStoreError):
        store.list_provider_batches_page(after_sequence=0, limit=1000)
