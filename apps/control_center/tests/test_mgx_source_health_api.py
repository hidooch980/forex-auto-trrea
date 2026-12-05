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
    token, csrf, _ = auth.create_session(user["id"])
    if monkeypatch is not None:
        if not hasattr(monkeypatch, "_mgx_admin_sessions"):
            original_get_session = auth.get_session
            admin_sessions = {}
            def get_test_session(supplied):
                if supplied in admin_sessions:
                    return admin_sessions[supplied]
                return original_get_session(supplied)
            monkeypatch.setattr(auth, "get_session", get_test_session)
            monkeypatch._mgx_admin_sessions = admin_sessions
        if role == "admin":
            monkeypatch._mgx_admin_sessions[token] = {
                "user": {"id": user["id"], "username": user["username"], "role": "admin"},
                "csrf": csrf,
            }
    elif role == "admin":
        raise AssertionError("admin test request requires isolated auth override")
    return type("Request", (), {
        "cookies": {"forex_session": token},
        "headers": {"x-csrf-token": csrf},
        "method": method,
    })()


def install_store(tmp_path, monkeypatch):
    store = MGXIntegratedStore(tmp_path / "mgx-integrated.sqlite3")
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
    request = make_request("admin", "POST", monkeypatch)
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
    assert health["health"]["manual-feed-a"]["source_revision"] == 1
    assert health["provider_checks_are_automatic"] is False


def test_integrity_endpoint_reports_both_local_chains(tmp_path, monkeypatch):
    store = install_store(tmp_path, monkeypatch)
    result = app_module.mgx_integrity(make_request("viewer"))
    assert result["integrity_valid"] is True
    assert result["phase3_event_count"] == 0
    assert result["source_event_count"] == 0
    assert result["execution_allowed"] is False
