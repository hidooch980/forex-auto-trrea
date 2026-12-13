import json
from types import SimpleNamespace
import inspect
import secrets

from fastapi.routing import APIRoute

from backend import app as app_module
from backend import auth


def make_request(token, csrf="", method="GET"):
    return SimpleNamespace(
        cookies={"forex_session": token},
        headers={"x-csrf-token": csrf},
        method=method,
    )


def make_user(role):
    user = auth.add_user("test_" + role + "_" + secrets.token_hex(4), "a-long-test-password-2026", role)
    token, csrf, _ = auth.create_session(user["id"])
    return make_request(token, csrf), csrf


def test_every_api_route_has_an_explicit_authentication_boundary():
    # The mobile redeem route is authenticated by the one-time, short-lived QR
    # pairing code itself (see backend/mobile_pairing.py), not by a session.
    public_api_allowlist = {"/api/health", "/api/auth/login", "/api/mobile/v1/pair/redeem"}
    unguarded = []
    for route in app_module.app.routes:
        if not isinstance(route, APIRoute):
            continue
        if not route.path.startswith("/api/"):
            continue
        if route.path in public_api_allowlist:
            continue
        try:
            source = inspect.getsource(route.endpoint)
        except (OSError, TypeError):
            unguarded.append(route.path)
            continue
        if ("require_role(" not in source and "current_session(" not in source
                and "require_mobile_read_scope(" not in source
                and "require_mobile_device_token(" not in source):
            unguarded.append(route.path)
    assert unguarded == []


def test_unauthenticated_api_request_is_rejected():
    request = make_request("invalid-session-token")
    try:
        app_module.status(request)
        assert False, "unauthenticated API request must be rejected"
    except app_module.HTTPException as exc:
        assert exc.status_code == 401


def test_mutating_api_request_requires_csrf_even_for_allowed_role():
    request, _ = make_user("trader")
    request.method = "POST"
    request.headers = {"x-csrf-token": ""}
    try:
        app_module.activate_emergency_stop(request)
        assert False, "missing CSRF token must be rejected"
    except app_module.HTTPException as exc:
        assert exc.status_code == 403
        assert exc.detail


def test_user_administration_is_admin_only():
    request, _ = make_user("viewer")
    try:
        app_module.users(request)
        assert False, "viewer must not list user accounts"
    except app_module.HTTPException as exc:
        assert exc.status_code == 403


def test_login_endpoint_applies_source_and_pair_throttles(monkeypatch):
    checked = []
    monkeypatch.setattr(
        app_module.auth, "login_rate_limit_identities",
        lambda peer, username: ("ip:" + peer, "pair:" + peer + "|" + username.casefold()),
    )
    monkeypatch.setattr(
        app_module.auth, "login_is_blocked",
        lambda identity: (checked.append(identity) or identity.startswith("pair:"), 120),
    )
    monkeypatch.setattr(
        app_module.auth, "authenticate",
        lambda username, password: (_ for _ in ()).throw(AssertionError("must not authenticate while blocked")),
    )
    request = SimpleNamespace(
        client=SimpleNamespace(host="192.0.2.25"),
        headers={"x-ui-language": "en"},
    )
    try:
        app_module.login(app_module.LoginPayload(username="TraderA", password="wrong"), request, app_module.Response())
        assert False, "throttled login must be rejected"
    except app_module.HTTPException as exc:
        assert exc.status_code == 429
        assert exc.headers["Retry-After"] == "120"
    assert checked == ["ip:192.0.2.25", "pair:192.0.2.25|tradera"]


def test_status_is_safe_by_default():
    request, _ = make_user("viewer")
    result = app_module.status(request)
    assert result["live_trading_enabled"] is False
    assert result["emergency_stop"] is True
    assert result["integrations"]["order_execution"] == "disabled"


def test_control_center_uses_one_canonical_mgx_core_without_execution():
    request, _ = make_user("viewer")
    result = app_module.mgx_core_status(request)
    assert result["core_loaded"] is True
    assert result["capability_count"] == 12
    assert result["capability_ids"] == list(app_module.MGX_CORE.capability_ids)
    assert result["research_inputs_required"] is True
    assert result["execution_allowed"] is False
    assert result["command"] is None


def test_control_center_research_run_fails_closed_without_operator_snapshots():
    request, csrf = make_user("analyst")
    request.method = "POST"
    request.headers = {"x-csrf-token": csrf}
    payload = app_module.MGXResearchRunPayload(
        request_id="empty-snapshot-test",
        instrument_id="EURUSD",
        hall_id="forex-research",
        as_of_utc="2026-12-10T20:00:00Z",
    )
    result = app_module.mgx_research_run(payload, request)
    assert result["canonical_state"] == "NO_TRADE"
    assert len(result["failed_capabilities"]) == 12
    assert result["result_event_sequence"] is not None
    stored = app_module.MGX_STORE.phase3.get_event("mgx-research-result:empty-snapshot-test")
    assert stored is not None
    assert stored.event_type == "analysis_run"
    assert stored.payload["canonical_state"] == "NO_TRADE"
    assert stored.payload["execution_allowed"] is False
    replay = app_module.mgx_research_run(payload, request)
    assert replay["result_event_sequence"] == result["result_event_sequence"]
    changed = payload.model_dump()
    changed["instrument_id"] = "GBPUSD"
    try:
        app_module.mgx_research_run(app_module.MGXResearchRunPayload(**changed), request)
        assert False, "reusing a research request id with different inputs must conflict"
    except app_module.HTTPException as exc:
        assert exc.status_code == 409
    assert result["execution_allowed"] is False
    assert result["command"] is None


def test_mgx_research_ingests_typed_mt5_closed_ohlc_snapshot_into_core():
    request, csrf = make_user("analyst")
    request.method = "POST"
    request.headers = {"x-csrf-token": csrf}
    row = {
        "schema_version": "2",
        "source": "MT5_TERMINAL",
        "broker_server_id": "BROKER-LIVE-01",
        "terminal_instance_id": "terminal-12345678",
        "symbol": "EURUSD",
        "timeframe": "H1",
        "bar_open_utc": "2026-12-10T10:00:00Z",
        "server_utc_offset_seconds": "7200",
        "offset_evidence_ref": "operator-evidence-2026-12-10",
        "offset_verified_at_utc": "2026-12-10T09:00:00Z",
        "offset_valid_from_utc": "2026-12-10T00:00:00Z",
        "offset_valid_until_utc": "2026-12-11T00:00:00Z",
        "open": "1.0800",
        "high": "1.0850",
        "low": "1.0780",
        "close": "1.0830",
        "tick_volume": "120",
        "volume_kind": "BROKER_TICK",
        "bar_closed": "true",
        "captured_at_utc": "2026-12-10T11:00:05Z",
    }
    payload = app_module.MGXResearchRunPayload(
        request_id="typed-mt5-ingestion-test",
        instrument_id="EURUSD",
        hall_id="forex-research",
        as_of_utc="2026-12-10T11:01:00Z",
        market_snapshot={
            "market_source_id": "operator-mt5-terminal",
            "market_dataset_id": "eurusd-h1-snapshot-001",
            "symbol": "EURUSD",
            "timeframe": "H1",
            "rows": [row],
        },
    )
    result = app_module.mgx_research_run(payload, request)
    assert result["market_snapshot_ingestion"] == "VALIDATED_OPERATOR_SUPPLIED_UNAUTHENTICATED"
    assert result["accepted_closed_bar_count"] == 1
    assert result["snapshot_event_sequence"] is not None
    assert result["snapshot_event_hash"]
    stored = app_module.MGX_STORE.phase3.get_event(
        "mgx-research-inputs:typed-mt5-ingestion-test"
    )
    assert stored is not None
    assert stored.payload["trust_status"] == "OPERATOR_SUPPLIED_UNAUTHENTICATED"
    assert len(stored.payload["market_snapshot"]["raw_rows"]) == 1
    assert "market_data_quality" not in result["failed_capabilities"]
    replay = app_module.mgx_research_run(payload, request)
    assert replay["snapshot_event_sequence"] == result["snapshot_event_sequence"]
    changed = payload.model_dump()
    changed["market_snapshot"]["rows"][0]["close"] = "1.0820"
    conflicting_payload = app_module.MGXResearchRunPayload(**changed)
    try:
        app_module.mgx_research_run(conflicting_payload, request)
        assert False, "reusing a request id with different snapshot data must conflict"
    except app_module.HTTPException as exc:
        assert exc.status_code == 409
    assert result["execution_allowed"] is False
    assert result["command"] is None


def test_mgx_research_ingests_typed_news_snapshot_and_persists_provenance():
    request, csrf = make_user("analyst")
    request.method = "POST"
    request.headers = {"x-csrf-token": csrf}
    payload = app_module.MGXResearchRunPayload(
        request_id="typed-news-ingestion-test",
        instrument_id="EURUSD",
        hall_id="forex-research",
        as_of_utc="2026-12-10T11:01:00Z",
        news_snapshot={
            "news_dataset_id": "eurusd-news-test-001",
            "articles": [{
                "article_id": "synthetic-article-001",
                "url": "https://example.invalid/research/article-001",
                "title": "Synthetic test headline",
                "summary": "Synthetic test summary",
                "currencies": ["EUR", "USD"],
                "published_at_utc": "2026-12-10T10:50:00Z",
                "impact": "high",
                "source_id": "synthetic-test-source",
            }],
        },
    )
    result = app_module.mgx_research_run(payload, request)
    assert result["news_snapshot_ingestion"] == "STRUCTURED_OPERATOR_SUPPLIED_UNAUTHENTICATED"
    assert result["market_snapshot_ingestion"] == "NOT_SUPPLIED"
    assert "news_context" not in result["failed_capabilities"]
    stored = app_module.MGX_STORE.phase3.get_event(
        "mgx-research-inputs:typed-news-ingestion-test"
    )
    assert stored is not None
    assert stored.payload["trust_status"] == "OPERATOR_SUPPLIED_UNAUTHENTICATED"
    assert stored.payload["news_snapshot"]["articles"][0]["source_id"] == "synthetic-test-source"
    assert result["execution_allowed"] is False
    assert result["command"] is None


def test_mgx_research_rejects_unclosed_mt5_snapshot_before_core():
    row = {
        "schema_version": "2", "source": "MT5_TERMINAL",
        "broker_server_id": "BROKER-LIVE-01",
        "terminal_instance_id": "terminal-12345678",
        "symbol": "EURUSD", "timeframe": "H1",
        "bar_open_utc": "2026-12-10T10:00:00Z",
        "server_utc_offset_seconds": "7200",
        "offset_evidence_ref": "operator-evidence-2026-12-10",
        "offset_verified_at_utc": "2026-12-10T09:00:00Z",
        "offset_valid_from_utc": "2026-12-10T00:00:00Z",
        "offset_valid_until_utc": "2026-12-11T00:00:00Z",
        "open": "1.0800", "high": "1.0850", "low": "1.0780",
        "close": "1.0830", "tick_volume": "120",
        "volume_kind": "BROKER_TICK", "bar_closed": "false",
        "captured_at_utc": "2026-12-10T11:00:05Z",
    }
    try:
        app_module.MGXResearchRunPayload(
            request_id="unclosed-mt5-ingestion-test",
            instrument_id="EURUSD", hall_id="forex-research",
            as_of_utc="2026-12-10T11:01:00Z",
            market_snapshot={
                "market_source_id": "operator-mt5-terminal",
                "market_dataset_id": "eurusd-h1-snapshot-invalid",
                "symbol": "EURUSD", "timeframe": "H1", "rows": [row],
            },
        )
        assert False, "unclosed bars must be rejected by the typed request model"
    except ValueError:
        pass


def test_mgx_research_payload_rejects_unrecognized_snapshot_fields():
    try:
        app_module.MGXResearchRunPayload(
            request_id="unknown-field-test", instrument_id="EURUSD",
            hall_id="forex-research", as_of_utc="2026-12-10T20:00:00Z",
            market_context={"fake": "must-not-be-silently-ignored"},
        )
        assert False, "unrecognized snapshot data must be rejected"
    except ValueError:
        pass


def test_mgx_research_accepts_timezone_aware_offset_and_fails_closed():
    request, csrf = make_user("analyst")
    request.method = "POST"
    request.headers = {"x-csrf-token": csrf}
    payload = app_module.MGXResearchRunPayload(
        request_id="offset-asof-test", instrument_id="EURUSD",
        hall_id="forex-research", as_of_utc="2026-12-10T22:00:00+02:00",
    )
    result = app_module.mgx_research_run(payload, request)
    assert result["canonical_state"] == "NO_TRADE"
    assert result["execution_allowed"] is False
    assert result["command"] is None


def test_mgx_research_rejects_invalid_or_timezone_naive_asof():
    for value in ("not-a-date-invalid-input", "2026-12-10T20:00:00.000"):
        request, _ = make_user("analyst")
        request.method = "POST"
        payload = app_module.MGXResearchRunPayload(
            request_id="invalid-asof-test", instrument_id="EURUSD",
            hall_id="forex-research", as_of_utc=value,
        )
        try:
            app_module.mgx_research_run(payload, request)
            assert False, "invalid or timezone-naive as_of must be rejected"
        except app_module.HTTPException as exc:
            assert exc.status_code == 400


def test_viewer_cannot_run_mgx_research():
    request, _ = make_user("viewer")
    request.method = "POST"
    payload = app_module.MGXResearchRunPayload(
        request_id="viewer-denied", instrument_id="EURUSD",
        hall_id="forex-research", as_of_utc="2026-12-10T20:00:00Z",
    )
    try:
        app_module.mgx_research_run(payload, request)
        assert False, "viewer must not run research"
    except app_module.HTTPException as exc:
        assert exc.status_code == 403


def test_emergency_stop_requires_authorized_role_and_csrf():
    request, _ = make_user("trader")
    request.method = "POST"
    result = app_module.activate_emergency_stop(request)
    assert result["ok"] is True
    assert app_module.status(make_user("viewer")[0])["emergency_stop"] is True


def test_viewer_cannot_activate_emergency_stop():
    request, _ = make_user("viewer")
    request.method = "POST"
    try:
        app_module.activate_emergency_stop(request)
        assert False, "viewer must not have write permission"
    except app_module.HTTPException as exc:
        assert exc.status_code == 403


def test_decision_preview_never_authorizes_execution():
    request, _ = make_user("analyst")
    result = app_module.decision_preview(request=request, symbol="XAUUSD")
    assert result["execution_allowed"] is False
    assert result["guard_reason"]


def test_dashboard_has_login_and_user_management():
    html = app_module.dashboard()
    assert "/api/auth/login" in html
    assert "createUser" in html
    assert "حالت امن" in html


def test_news_feed_does_not_fabricate_live_news():
    request, _ = make_user("viewer")
    result = app_module.news_feed(request)
    assert result["available"] is False
    assert result["feed_status"] == "not_connected"
    assert result["articles"] == []


def test_analytics_overview_is_explicitly_unavailable_without_providers():
    request, _ = make_user("viewer")
    result = app_module.analytics_overview(request)
    assert result["available"] is False
    assert result["market_data_status"] == "not_connected"
    assert result["trade_history_status"] == "not_connected"
    assert result["fear_greed"]["score"] is None
    assert result["market_heatmap"] == []
    assert result["signal_performance"]["win_rate_pct"] is None


def test_dashboard_contains_analytics_page_and_localized_navigation():
    html = app_module.dashboard()
    assert 'id="page-performance"' in html
    assert 'id="fear-greed-score"' in html
    assert 'id="symbol-ranking"' in html
    assert "loadPerformance" in html


def test_public_site_and_pwa_manifest_are_served():
    site = app_module.public_site()
    manifest = app_module.pwa_manifest()
    assert "Forex AI" in site
    assert 'href="/manifest.webmanifest"' in site
    assert 'href="/app"' in site
    assert manifest.media_type == "application/manifest+json"
    assert '"start_url": "/app"' in manifest.body.decode()


def test_pwa_service_worker_does_not_cache_private_api_responses():
    worker = app_module.service_worker()
    source = worker.body.decode()
    assert 'url.pathname.startsWith("/api/")' in source
    assert '"/manifest.webmanifest"' in source
    assert '"/offline"' in source


def test_app_route_contains_installable_pwa_metadata_and_ftmo_management():
    html = app_module.dashboard()
    assert 'rel="manifest"' in html
    assert 'id="install-app"' in html
    assert 'id="page-ftmo"' in html
    assert "saveFtmoAccount" in html


def test_dashboard_has_broker_server_autocomplete():
    html = app_module.dashboard()
    assert 'id="broker-search"' in html
    assert 'id="broker-suggestions"' in html
    assert 'id="broker-environment"' in html
    assert 'id="broker-server-search"' in html
    assert "searchBrokerNames" in html
    assert "loadBrokerServers" in html


def test_broker_directory_api_search_and_user_server_suggestions(tmp_path, monkeypatch):
    from mgx.broker_directory import directory
    monkeypatch.setattr(directory, "DB_PATH", tmp_path / "broker-directory.sqlite3")
    request, _ = make_user("trader")
    found = app_module.search_brokers(request, q="pepper")
    assert any(item["name"] == "Pepperstone" for item in found["brokers"])

    request.method = "POST"
    payload = app_module.BrokerServerPayload(
        broker_name="Example Broker", platform="mt5",
        environment="demo", server_name="ExampleBroker-Demo01",
    )
    saved = app_module.add_broker_server(payload, request)
    assert saved["server"]["server_name"] == "ExampleBroker-Demo01"

    request.method = "GET"
    servers = app_module.broker_servers(request, broker="Example Broker", platform="mt5", environment="demo")
    assert [item["server_name"] for item in servers["servers"]] == ["ExampleBroker-Demo01"]


def test_viewer_cannot_add_broker_server(tmp_path, monkeypatch):
    from mgx.broker_directory import directory
    monkeypatch.setattr(directory, "DB_PATH", tmp_path / "broker-directory.sqlite3")
    request, _ = make_user("viewer")
    request.method = "POST"
    payload = app_module.BrokerServerPayload(
        broker_name="Example Broker", platform="mt5",
        environment="live", server_name="ExampleBroker-Live01",
    )
    try:
        app_module.add_broker_server(payload, request)
        assert False, "viewer must not be allowed to write broker servers"
    except app_module.HTTPException as exc:
        assert exc.status_code == 403

def test_portfolio_risk_preview_is_authenticated_and_never_executes():
    request, _ = make_user("trader")
    request.method = "POST"
    payload = app_module.PortfolioRiskPreviewPayload(
        equity_usd=10000,
        positions=[
            app_module.RiskPositionPayload(
                market="forex", instrument="EURUSD", side="long",
                notional_usd=1000, stop_risk_usd=50, margin_usd=100,
                liquidity_usd_1pct=50000, spread_bps=2,
            )
        ],
        proposed_order=app_module.RiskTradePayload(
            market="crypto_futures", instrument="BTCUSDT", side="short",
            notional_usd=1000, stop_risk_usd=50, margin_usd=250,
            liquidity_usd_1pct=50000, spread_bps=5,
        ),
    )
    result = app_module.portfolio_risk_preview(payload, request)
    assert result["available"] is True
    assert result["execution_allowed"] is False
    assert result["live_positions_connected"] is False
    assert result["emergency_stop"] is True
    assert "portfolio_emergency_stop" in result["reasons"]
    assert result["metrics"]["total_open_risk_pct"] == 1.0


def test_viewer_cannot_call_portfolio_risk_preview():
    request, _ = make_user("viewer")
    request.method = "POST"
    payload = app_module.PortfolioRiskPreviewPayload(
        equity_usd=10000,
        proposed_order=app_module.RiskTradePayload(
            market="crypto_spot", instrument="BTCUSDT", side="long",
            notional_usd=500, stop_risk_usd=10, margin_usd=0,
            liquidity_usd_1pct=10000, spread_bps=5,
        ),
    )
    try:
        app_module.portfolio_risk_preview(payload, request)
        assert False, "viewer must not call portfolio risk preview"
    except app_module.HTTPException as exc:
        assert exc.status_code == 403

def test_mgx_phase3_service_output_api_is_authenticated_and_persistent(tmp_path, monkeypatch):
    from mgx.phase3_runtime import Phase3Journal
    monkeypatch.setattr(app_module, "MGX_JOURNAL", Phase3Journal.create_new(tmp_path / "mgx.sqlite3"))
    request, _ = make_user("analyst")
    request.method = "POST"
    payload = app_module.MGXServiceOutputPayload(
        service="stress_testing", event_id="api-stress-1",
        subject_id="portfolio-demo", recorded_at_utc="2026-12-04T10:00:00Z",
        idempotency_key="api-stress-idem",
        result={"scenario": "rate_shock", "loss_pct": 1.2},
    )
    saved = app_module.mgx_record_service_output(payload, request)
    assert saved["ok"] is True
    assert saved["execution_allowed"] is False
    assert app_module.MGX_JOURNAL.count == 1

    request.method = "GET"
    events = app_module.mgx_events(request)
    assert events["chain_valid"] is True
    assert events["events"][0]["event_type"] == "stress_test"
    assert events["events"][0]["actor_ref"].startswith("local-user:")


def test_mgx_phase3_api_denies_viewer_writes_and_allows_readiness(tmp_path, monkeypatch):
    from mgx.phase3_runtime import Phase3Journal
    monkeypatch.setattr(app_module, "MGX_JOURNAL", Phase3Journal.create_new(tmp_path / "mgx.sqlite3"))
    request, _ = make_user("viewer")
    readiness = app_module.mgx_readiness(request)
    assert readiness["live_trading"] is False
    assert readiness["authentication_provider"] == "not_integrated"

    request.method = "POST"
    payload = app_module.MGXServiceOutputPayload(
        service="research_library", event_id="viewer-event",
        subject_id="EURUSD:H1", recorded_at_utc="2026-12-04T10:00:00Z",
        idempotency_key="viewer-idem", result={"artifact": "test"},
    )
    try:
        app_module.mgx_record_service_output(payload, request)
        assert False, "viewer must not write MGX research events"
    except app_module.HTTPException as exc:
        assert exc.status_code == 403


def test_mgx_phase3_api_rejects_unknown_service_and_idempotency_conflict(tmp_path, monkeypatch):
    from mgx.phase3_runtime import Phase3Journal
    monkeypatch.setattr(app_module, "MGX_JOURNAL", Phase3Journal.create_new(tmp_path / "mgx.sqlite3"))
    request, _ = make_user("analyst")
    request.method = "POST"
    payload = app_module.MGXServiceOutputPayload(
        service="live_order", event_id="bad-event",
        subject_id="EURUSD", recorded_at_utc="2026-12-04T10:00:00Z",
        idempotency_key="bad-idem", result={"order": "not-allowed"},
    )
    try:
        app_module.mgx_record_service_output(payload, request)
        assert False, "unknown service must be rejected"
    except app_module.HTTPException as exc:
        assert exc.status_code == 400



def test_mgx_phase3_dashboard_exposes_read_only_ledger_and_clear_gaps():
    html = app_module.dashboard()
    assert 'data-page="mgx"' in html
    assert 'id="page-mgx"' in html
    assert 'id="mgx-chain-status"' in html
    assert 'id="mgx-event-list"' in html
    assert "loadMgx" in html
    assert "/api/mgx/readiness" in html
    assert "/api/mgx/events?limit=100" in html
    assert "MFA / IdP مستقل" in html


def _omnibrain_fixture_envelope():
    return {
        "subject_id": "EURUSD:H1",
        "asset_class": "forex",
        "venue": "offline-test-fixture",
        "timeframe": "H1",
        "as_of_utc": "2026-12-04T10:00:00Z",
        "source_ids": ["source-a", "source-b"],
        "evidence_ids": ["evidence-a", "evidence-b"],
        "dataset_hash": "a" * 64,
        "quality_status": "PASS",
        "license_basis": "offline synthetic test fixture",
        "fact_interpretation_separated": True,
    }


def test_mgx_omnibrain_registry_and_dashboard_are_read_only(tmp_path, monkeypatch):
    from mgx.phase3_runtime import Phase3Journal
    monkeypatch.setattr(app_module, "MGX_JOURNAL", Phase3Journal.create_new(tmp_path / "mgx-omnibrain.sqlite3"))
    request, _ = make_user("viewer")
    registry = app_module.mgx_omnibrain_registry(request)
    dashboard = app_module.mgx_omnibrain_dashboard(request)
    assert len(registry["desks"]) == 24
    assert len(registry["workflow_stages"]) == 12
    assert registry["agents_deployed"] is False
    assert dashboard["registry"]["desk_count"] == 24
    assert dashboard["live_trading"] is False
    assert dashboard["execution_allowed"] is False


def test_mgx_omnibrain_plan_api_persists_idempotently_and_denies_viewer_writes(tmp_path, monkeypatch):
    from mgx.phase3_runtime import Phase3Journal
    monkeypatch.setattr(app_module, "MGX_JOURNAL", Phase3Journal.create_new(tmp_path / "mgx-omnibrain.sqlite3"))
    request, _ = make_user("analyst")
    request.method = "POST"
    payload = app_module.MGXOmniBrainPlanPayload(
        run_id="api-run-1", recorded_at_utc="2026-12-04T10:01:00Z",
        envelope=_omnibrain_fixture_envelope(), requested_desk_ids=["C03"],
    )
    first = app_module.mgx_omnibrain_plan(payload, request)
    second = app_module.mgx_omnibrain_plan(payload, request)
    assert first["sequence"] == second["sequence"]
    assert first["plan"]["execution_allowed"] is False
    assert {d["desk_id"] for d in first["plan"]["desk_assignments"]} == {"C03", "C11", "C18", "C23"}
    assert app_module.MGX_JOURNAL.count == 1

    viewer, _ = make_user("viewer")
    viewer.method = "POST"
    try:
        app_module.mgx_omnibrain_plan(payload, viewer)
        assert False, "viewer must not create research plans"
    except app_module.HTTPException as exc:
        assert exc.status_code == 403


def test_mgx_omnibrain_plan_api_rejects_bad_provenance(tmp_path, monkeypatch):
    from mgx.phase3_runtime import Phase3Journal
    monkeypatch.setattr(app_module, "MGX_JOURNAL", Phase3Journal.create_new(tmp_path / "mgx-omnibrain.sqlite3"))
    request, _ = make_user("analyst")
    request.method = "POST"
    envelope = _omnibrain_fixture_envelope()
    envelope["dataset_hash"] = "fake"
    payload = app_module.MGXOmniBrainPlanPayload(
        run_id="api-run-bad", recorded_at_utc="2026-12-04T10:01:00Z", envelope=envelope,
    )
    try:
        app_module.mgx_omnibrain_plan(payload, request)
        assert False, "bad dataset hash must fail closed"
    except app_module.HTTPException as exc:
        assert exc.status_code == 400
    assert app_module.MGX_JOURNAL.count == 0


def test_mgx_omnibrain_forecast_api_and_resolution_are_audited(tmp_path, monkeypatch):
    from mgx.phase3_runtime import Phase3Journal
    monkeypatch.setattr(app_module, "MGX_JOURNAL", Phase3Journal.create_new(tmp_path / "mgx-omnibrain.sqlite3"))
    request, _ = make_user("analyst")
    request.method = "POST"
    payload = app_module.MGXOmniBrainForecastPayload(
        forecast_id="api-forecast-1", subject_id="EURUSD",
        recorded_at_utc="2026-12-04T10:03:00Z", horizon="24h",
        event_definition="offline fixture event", probability=0.7,
        baseline_probability=0.5, source_ids=["source-a"], dataset_hash="a" * 64,
    )
    saved = app_module.mgx_omnibrain_record_forecast(payload, request)
    assert saved["ok"] is True
    resolved = app_module.mgx_omnibrain_resolve_forecast(
        "api-forecast-1",
        app_module.MGXOmniBrainResolutionPayload(
            outcome=1, actor_reason="verified by fixture", recorded_at_utc="2026-12-05T10:03:00Z",
            resolution_source_ids=["resolution-source"],
        ),
        request,
    )
    assert resolved["ok"] is True
    assert app_module.MGX_JOURNAL.verify()
    assert app_module.MGX_JOURNAL.count == 2


def test_mgx_omnibrain_dashboard_includes_registry_and_operational_status():
    html = app_module.dashboard()
    assert 'id="omnibrain-desk-registry"' in html
    assert 'id="omnibrain-run-count"' in html
    assert 'id="omnibrain-forecast-status"' in html
    assert "/api/mgx/omnibrain/dashboard" in html
    assert "/api/mgx/omnibrain/registry" in html


def test_mgx_omnibrain_desk_output_api_requires_evidence_and_limits(tmp_path, monkeypatch):
    from mgx.phase3_runtime import Phase3Journal
    monkeypatch.setattr(app_module, "MGX_JOURNAL", Phase3Journal.create_new(tmp_path / "mgx-omnibrain.sqlite3"))
    request, _ = make_user("analyst")
    request.method = "POST"
    plan_payload = app_module.MGXOmniBrainPlanPayload(
        run_id="run-output-api", recorded_at_utc="2026-12-04T10:01:00Z",
        envelope=_omnibrain_fixture_envelope(), requested_desk_ids=["C03"],
    )
    app_module.mgx_omnibrain_plan(plan_payload, request)
    payload = app_module.MGXOmniBrainDeskOutputPayload(
        run_id="run-output-api", desk_id="C03", output_id="output-api-1",
        recorded_at_utc="2026-12-04T10:02:00Z",
        evidence_ids=["evidence-1"], result={"hypothesis": "fixture only"},
        limitations=["no live market data"],
    )
    saved = app_module.mgx_omnibrain_record_desk_output(payload, request)
    assert saved["ok"] is True
    assert saved["execution_allowed"] is False
    assert app_module.MGX_JOURNAL.count == 2
    assert app_module.MGX_JOURNAL.verify()


def test_mgx_omnibrain_task_status_api_enforces_output_before_completion(tmp_path, monkeypatch):
    from mgx.phase3_runtime import Phase3Journal
    monkeypatch.setattr(app_module, "MGX_JOURNAL", Phase3Journal.create_new(tmp_path / "mgx-omnibrain.sqlite3"))
    request, _ = make_user("analyst")
    request.method = "POST"
    app_module.mgx_omnibrain_plan(
        app_module.MGXOmniBrainPlanPayload(
            run_id="status-api-run", recorded_at_utc="2026-12-04T10:01:00Z",
            envelope=_omnibrain_fixture_envelope(), requested_desk_ids=["C03"],
        ), request,
    )
    started = app_module.mgx_omnibrain_update_desk_status(
        "status-api-run", "C03",
        app_module.MGXOmniBrainTaskStatusPayload(
            transition_id="api-status-start", status="IN_PROGRESS",
            recorded_at_utc="2026-12-04T10:02:00Z", note="analyst started",
        ), request,
    )
    assert started["status"] == "IN_PROGRESS"
    completed_payload = app_module.MGXOmniBrainTaskStatusPayload(
        transition_id="api-status-complete", status="COMPLETED",
        recorded_at_utc="2026-12-04T10:03:00Z", note="should be blocked",
    )
    try:
        app_module.mgx_omnibrain_update_desk_status(
            "status-api-run", "C03", completed_payload, request,
        )
        assert False, "completion requires persisted desk output"
    except app_module.HTTPException as exc:
        assert exc.status_code == 400
    assert app_module.MGX_JOURNAL.verify()


def _specialist_council_payload(as_of, *, include_all=True):
    specialist_ids = [
        "market_data_sentinel", "independent_critic", "technical_structure",
        "market_sentiment", "news_intelligence",
    ]
    if not include_all:
        specialist_ids = specialist_ids[:-1]
    outputs = []
    for agent_id in specialist_ids:
        outputs.append({
            "agent_id": agent_id,
            "schema_version": "1.0",
            "scope": "EURUSD:H1",
            "as_of": as_of,
            "source_ids": ["fixture-source-1"],
            "data_quality": "valid",
            "confidence": 0.5,
            "stance": "neutral",
            "rationale": "Synthetic test fixture only.",
            "invalidations": ["Synthetic invalidation review."]
            if agent_id == "independent_critic" else [],
            "limitations": ["Synthetic fixture; not market evidence."],
        })
    return {
        "request_id": "council-api-test-complete" if include_all else "council-api-test-incomplete",
        "expected_scope": "EURUSD:H1",
        "as_of_utc": as_of,
        "max_age_seconds": 900,
        "outputs": outputs,
    }


def test_specialist_council_api_routes_through_single_core_and_fails_closed_when_missing():
    from datetime import datetime, timezone
    request, csrf = make_user("analyst")
    request.method = "POST"
    request.headers = {"x-csrf-token": csrf}
    as_of = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    payload = app_module.MGXSpecialistCouncilPayload(
        **_specialist_council_payload(as_of, include_all=False)
    )
    result = app_module.mgx_assess_specialist_council(payload, request)
    assert result["status"] == "NO_TRADE"
    assert any(flag.startswith("missing_specialist:") for flag in result["unresolved_flags"])
    assert result["execution_allowed"] is False
    assert result["command"] is None


def test_specialist_council_api_complete_council_waits_for_human_review_only():
    from datetime import datetime, timezone
    request, csrf = make_user("trader")
    request.method = "POST"
    request.headers = {"x-csrf-token": csrf}
    as_of = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    payload = app_module.MGXSpecialistCouncilPayload(
        **_specialist_council_payload(as_of)
    )
    result = app_module.mgx_assess_specialist_council(payload, request)
    assert result["status"] == "WAIT_HUMAN_REVIEW"
    assert len(result["specialist_ids"]) == 5
    assert result["event_sequence"] is not None
    stored = app_module.MGX_STORE.phase3.get_event(
        "mgx-specialist-council:council-api-test-complete"
    )
    assert stored is not None
    assert stored.event_type == "decision_review"
    assert stored.payload["status"] == "WAIT_HUMAN_REVIEW"
    replay = app_module.mgx_assess_specialist_council(payload, request)
    assert replay["event_sequence"] == result["event_sequence"]
    changed = payload.model_dump()
    changed["expected_scope"] = "GBPUSD:H1"
    try:
        app_module.mgx_assess_specialist_council(
            app_module.MGXSpecialistCouncilPayload(**changed), request,
        )
        assert False, "reusing a council request id with different inputs must conflict"
    except app_module.HTTPException as exc:
        assert exc.status_code == 409
    assert result["execution_allowed"] is False
    assert result["command"] is None


def test_viewer_cannot_assess_specialist_council():
    from datetime import datetime, timezone
    request, _ = make_user("viewer")
    request.method = "POST"
    as_of = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    payload = app_module.MGXSpecialistCouncilPayload(
        **_specialist_council_payload(as_of)
    )
    try:
        app_module.mgx_assess_specialist_council(payload, request)
        assert False, "viewer must not assess specialist council"
    except app_module.HTTPException as exc:
        assert exc.status_code == 403


def test_specialist_council_payload_rejects_unrecognized_fields():
    from datetime import datetime, timezone
    as_of = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    payload = _specialist_council_payload(as_of)
    payload["outputs"][0]["order_send"] = True
    try:
        app_module.MGXSpecialistCouncilPayload(**payload)
        assert False, "unknown specialist fields must be rejected"
    except ValueError:
        pass


# HTTP-level tests exercise the ASGI application without introducing an
# unpinned test-client dependency into the hash-locked CI environment.
def _asgi_request(method, path, *, payload=None, token=None, csrf=None):
    import asyncio
    import json
    from urllib.parse import urlsplit

    parsed = urlsplit(path)
    body = b"" if payload is None else json.dumps(payload).encode("utf-8")
    headers = [(b"host", b"testserver"), (b"content-length", str(len(body)).encode())]
    if payload is not None:
        headers.append((b"content-type", b"application/json"))
    if token:
        headers.append((b"cookie", ("forex_session=" + token).encode()))
    if csrf:
        headers.append((b"x-csrf-token", csrf.encode()))

    messages = []
    sent_body = False

    async def receive():
        nonlocal sent_body
        if not sent_body:
            sent_body = True
            return {"type": "http.request", "body": body, "more_body": False}
        return {"type": "http.disconnect"}

    async def send(message):
        messages.append(message)

    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": method.upper(),
        "scheme": "http",
        "path": parsed.path,
        "raw_path": parsed.path.encode(),
        "query_string": parsed.query.encode(),
        "root_path": "",
        "headers": headers,
        "client": ("127.0.0.1", 54321),
        "server": ("testserver", 80),
    }
    asyncio.run(app_module.app(scope, receive, send))
    start = next(message for message in messages if message["type"] == "http.response.start")
    response_body = b"".join(
        message.get("body", b"")
        for message in messages
        if message["type"] == "http.response.body"
    )
    decoded_headers = {
        key.decode("latin-1").lower(): value.decode("latin-1")
        for key, value in start.get("headers", [])
    }
    try:
        decoded_body = json.loads(response_body) if response_body else None
    except (ValueError, UnicodeDecodeError):
        decoded_body = response_body.decode("utf-8", errors="replace")
    return SimpleNamespace(
        status_code=start["status"],
        headers=decoded_headers,
        json=lambda: decoded_body,
        text=decoded_body if isinstance(decoded_body, str) else response_body.decode("utf-8", errors="replace"),
    )


def _http_identity(role):
    user = auth.add_user(
        "http_" + role + "_" + secrets.token_hex(4),
        "a-long-http-test-password-2026",
        role,
    )
    token, csrf, _ = auth.create_session(user["id"])
    return token, csrf


def test_http_api_health_and_core_status_are_served_through_asgi():
    health = _asgi_request("GET", "/api/health")
    assert health.status_code == 200
    assert health.json()["ok"] is True
    assert health.headers["x-content-type-options"] == "nosniff"
    assert health.headers["cache-control"] == "no-store"

    token, _ = _http_identity("viewer")
    status = _asgi_request("GET", "/api/mgx/core/status", token=token)
    assert status.status_code == 200
    body = status.json()
    assert body["core_loaded"] is True
    assert body["execution_allowed"] is False
    assert body["command"] is None


def test_http_research_endpoint_enforces_session_role_csrf_and_schema():
    token, csrf = _http_identity("analyst")
    unauthenticated = _asgi_request(
        "POST", "/api/mgx/research/run",
        payload={
            "request_id": "http-unauth-" + secrets.token_hex(8),
            "instrument_id": "EURUSD",
            "hall_id": "forex-research",
            "as_of_utc": "2026-12-10T20:00:00Z",
        },
    )
    assert unauthenticated.status_code == 401

    payload = {
        "request_id": "http-research-" + secrets.token_hex(8),
        "instrument_id": "EURUSD",
        "hall_id": "forex-research",
        "as_of_utc": "2026-12-10T20:00:00Z",
    }
    no_csrf = _asgi_request(
        "POST", "/api/mgx/research/run", payload=payload, token=token,
    )
    assert no_csrf.status_code == 403

    invalid = _asgi_request(
        "POST", "/api/mgx/research/run",
        payload=dict(payload, order_send=True), token=token, csrf=csrf,
    )
    assert invalid.status_code == 422

    accepted = _asgi_request(
        "POST", "/api/mgx/research/run",
        payload=payload, token=token, csrf=csrf,
    )
    assert accepted.status_code == 200
    body = accepted.json()
    assert body["canonical_state"] == "NO_TRADE"
    assert body["execution_allowed"] is False
    assert body["command"] is None


def test_http_research_endpoint_denies_viewer_write_role():
    token, csrf = _http_identity("viewer")
    response = _asgi_request(
        "POST", "/api/mgx/research/run",
        payload={
            "request_id": "http-viewer-" + secrets.token_hex(8),
            "instrument_id": "EURUSD",
            "hall_id": "forex-research",
            "as_of_utc": "2026-12-10T20:00:00Z",
        },
        token=token, csrf=csrf,
    )
    assert response.status_code == 403


def test_http_specialist_council_endpoint_returns_human_review_not_execution():
    from datetime import datetime, timezone

    token, csrf = _http_identity("trader")
    as_of = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    payload = _specialist_council_payload(as_of)
    payload["request_id"] = "http-council-" + secrets.token_hex(8)
    response = _asgi_request(
        "POST", "/api/mgx/agents/council/assess",
        payload=payload, token=token, csrf=csrf,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "WAIT_HUMAN_REVIEW"
    assert len(body["specialist_ids"]) == 5
    assert body["execution_allowed"] is False
    assert body["command"] is None


def test_http_research_endpoint_rejects_timezone_naive_timestamp_with_400():
    token, csrf = _http_identity("analyst")
    response = _asgi_request(
        "POST", "/api/mgx/research/run",
        payload={
            "request_id": "http-naive-" + secrets.token_hex(8),
            "instrument_id": "EURUSD",
            "hall_id": "forex-research",
            "as_of_utc": "2026-12-10T20:00:00.000",
        },
        token=token, csrf=csrf,
    )
    assert response.status_code == 400
    assert response.json()["detail"] == "research_as_of_must_include_timezone"


def test_http_service_output_idempotency_conflict_returns_409():
    token, csrf = _http_identity("analyst")
    event_id = "http-idempotency-" + secrets.token_hex(8)
    recorded_at = "2026-12-10T20:00:00Z"
    payload = {
        "service": "asset_lifecycle",
        "event_id": event_id,
        "subject_id": "EURUSD",
        "recorded_at_utc": recorded_at,
        "idempotency_key": event_id,
        "result": {"state": "RESEARCH_ONLY"},
    }
    first = _asgi_request(
        "POST", "/api/mgx/service-outputs",
        payload=payload, token=token, csrf=csrf,
    )
    assert first.status_code == 200
    assert first.json()["execution_allowed"] is False

    conflicting = dict(payload, result={"state": "UNEXPECTED_DIFFERENT_PAYLOAD"})
    second = _asgi_request(
        "POST", "/api/mgx/service-outputs",
        payload=conflicting, token=token, csrf=csrf,
    )
    assert second.status_code == 409


def test_mgx_news_article_payload_rejects_malformed_or_credential_urls():
    from pydantic import ValidationError

    base = {
        "article_id": "article-1",
        "title": "Fixture headline",
        "currencies": ["USD"],
        "published_at_utc": "2026-12-10T20:00:00Z",
        "impact": "medium",
        "source_id": "fixture-source",
    }
    for url in ("https://", "https:///missing-host", "https://user:pass@example.com/story", "https://example.com:bad/story", "https://example.com:65536/story", "http://example.com/story"):
        try:
            app_module.MGXNewsArticlePayload(**dict(base, url=url))
            assert False, f"invalid article URL accepted: {url}"
        except ValidationError:
            pass


def test_mgx_news_article_payload_rejects_coerced_duplicate_and_malformed_currencies():
    from pydantic import ValidationError

    base = {
        "article_id": "article-2",
        "url": "https://example.com/story",
        "title": "Fixture headline",
        "published_at_utc": "2026-12-10T20:00:00Z",
        "impact": "medium",
        "source_id": "fixture-source",
    }
    for currencies in ([7], ["USD", "usd"], ["U S D"], ["€UR"]):
        try:
            app_module.MGXNewsArticlePayload(**dict(base, currencies=currencies))
            assert False, f"invalid currencies accepted: {currencies!r}"
        except ValidationError:
            pass


def test_specialist_api_payload_rejects_boolean_and_non_finite_confidence():
    from datetime import datetime, timezone
    from pydantic import ValidationError

    payload = _specialist_council_payload(
        datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    )
    for invalid_confidence in (True, False, float("nan"), float("inf"), float("-inf")):
        candidate = json.loads(json.dumps(payload))
        candidate["outputs"][0]["confidence"] = invalid_confidence
        try:
            app_module.MGXSpecialistCouncilPayload(**candidate)
            assert False, f"invalid confidence accepted: {invalid_confidence!r}"
        except ValidationError:
            pass


def test_specialist_api_payload_rejects_boolean_max_age():
    from datetime import datetime, timezone
    from pydantic import ValidationError

    payload = _specialist_council_payload(
        datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    )
    payload["max_age_seconds"] = True
    try:
        app_module.MGXSpecialistCouncilPayload(**payload)
        assert False, "boolean max_age_seconds must not be coerced to integer"
    except ValidationError:
        pass


def test_source_registry_status_is_read_only_and_all_candidates_are_unconfigured():
    request, _ = make_user("viewer")
    result = app_module.mgx_source_registry_status(request)
    assert result["collection_enabled"] is False
    assert result["network_requests_enabled"] is False
    assert len(result["sources"]) == 25
    assert all(source["status"] == "NOT_CONFIGURED" for source in result["sources"])
    assert result["status_summary"]["NOT_CONFIGURED"] == 25
    assert result["status_summary"]["CONNECTED"] == 0
    assert all(source["connectivity_verified"] is False for source in result["sources"])



def test_source_registry_status_requires_authenticated_role():
    request = make_request("invalid-session-token")
    try:
        app_module.mgx_source_registry_status(request)
        assert False, "source registry must not be public"
    except app_module.HTTPException as exc:
        assert exc.status_code == 401
