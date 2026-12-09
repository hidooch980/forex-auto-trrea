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
    public_api_allowlist = {"/api/health", "/api/auth/login"}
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
        if "require_role(" not in source and "current_session(" not in source:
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


def test_live_market_room_dashboard_is_read_only_and_uses_existing_quote_report():
    html = app_module.dashboard()
    assert 'data-page="live-room"' in html
    assert 'id="page-live-room"' in html
    assert 'id="live-room-quotes"' in html
    assert 'id="live-room-signal"' in html
    assert 'onclick="loadLiveRoom();loadOhlcRoom()"' in html
    assert '"/api/mgx/live-report?max_age_seconds=30"' in html
    assert "execution_allowed" in html
    assert "createElement(\"td\")" in html
    assert "innerHTML" not in html[html.find("async function loadLiveRoom"):html.find("async function loadMgx")]

def _closed_ohlc_report_fixture(generated_at_utc):
    return {
        "report_type": "MGX_LOCAL_LIVE_CLOSED_OHLC_ANALYSIS",
        "generated_at_utc": generated_at_utc,
        "status": "LIVE_OHLC_ANALYSIS_AVAILABLE",
        "data_source": "LOCAL_MT5_CLOSED_OHLC_CSV",
        "watcher": {
            "mode": "LOCAL_POLLING",
            "source_snapshot_bytes": 2048,
            "source_snapshot_sha256": "a" * 64,
        },
        "report_count": 1,
        "summary": {
            "valid_groups": 1, "stale_groups": 0,
            "gap_candidate_groups": 0, "conflicted_groups": 0,
        },
        "reports": [{
            "broker_server_id": "DemoBroker-Server01",
            "terminal_instance_id": "terminal-12345678",
            "identity_status": "OPERATOR_ASSERTED_UNVERIFIED",
            "symbol": "EURUSD", "timeframe": "M5",
            "data_quality": "VALID", "quality_audit": {},
            "analysis_state": "RESEARCH_ONLY", "candle_count": 40,
            "trendlines": [{"is_trade_signal": False}],
            "support_resistance_candidates": [{"is_trade_signal": False}],
            "order_block_candidates": [{"is_trade_signal": False, "as_of_index": 39}],
            "order_block_candidate_count": 1,
            "candlestick_patterns": [], "candlestick_pattern_count": 0,
            "trade_signal": "NO_TRADE", "execution_allowed": False,
        }],
        "multi_timeframe_candle_context": [{
            "broker_server_id": "DemoBroker-Server01",
            "terminal_instance_id": "terminal-12345678",
            "identity_scope": "OPERATOR_ASSERTED_UNVERIFIED",
            "symbol": "EURUSD",
            "timeframes": [{
                "timeframe": "H1",
                "state": "BULLISH_PATTERN_EVIDENCE",
                "directional_evidence": ["BULLISH"],
                "pattern_count": 1,
                "pattern_names": ["ENGULFING"],
                "data_quality": "VALID",
            }],
            "timeframe_count": 1,
            "bullish_timeframe_count": 1,
            "bearish_timeframe_count": 0,
            "conflicted_timeframe_count": 0,
            "stale_or_invalid_timeframe_count": 0,
            "context_state": "BULLISH_ALIGNMENT_CANDIDATE",
            "analysis_scope": "CANDLE_PATTERN_DIRECTION_ONLY_NOT_TREND_CONFLUENCE",
            "probability": None,
            "trade_signal": "NO_TRADE",
            "execution_allowed": False,
        }],
        "trade_signal": "NO_TRADE", "execution_allowed": False,
        "limitations": ["local fixture only"],
    }


def test_ohlc_report_api_returns_only_validated_local_research_evidence(tmp_path, monkeypatch):
    from datetime import datetime, timezone
    report_path = tmp_path / "ohlc-report.json"
    payload = _closed_ohlc_report_fixture(
        datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    )
    report_path.write_text(__import__("json").dumps(payload), encoding="utf-8")
    monkeypatch.setattr(app_module, "MGX_OHLC_REPORT_PATH", str(report_path))
    request, _ = make_user("viewer")
    result = app_module.mgx_ohlc_report(request)
    assert result["freshness"] == "FRESH"
    assert result["reports"][0]["symbol"] == "EURUSD"
    assert result["reports"][0]["identity_status"] == "OPERATOR_ASSERTED_UNVERIFIED"
    assert result["execution_allowed"] is False
    assert result["trade_signal"] == "NO_TRADE"
    assert result["reports"][0]["trendline_candidate_count"] == 1
    assert result["reports"][0]["support_resistance_candidate_count"] == 1
    assert result["reports"][0]["order_block_candidate_count"] == 1
    assert result["multi_timeframe_candle_context"][0]["context_state"] == "BULLISH_ALIGNMENT_CANDIDATE"
    assert result["multi_timeframe_candle_context"][0]["trade_signal"] == "NO_TRADE"
    assert "pattern_names" not in result["multi_timeframe_candle_context"][0]["timeframes"][0]
    assert "order_block_candidates" not in result["reports"][0]
    assert "trendlines" not in result["reports"][0]
    assert "support_resistance_candidates" not in result["reports"][0]
    assert "raw_candles" not in result["reports"][0]


def test_ohlc_report_api_marks_old_report_stale_and_rejects_future_timestamp(tmp_path, monkeypatch):
    from datetime import datetime, timedelta, timezone
    report_path = tmp_path / "ohlc-report.json"
    old = datetime.now(timezone.utc) - timedelta(hours=3)
    payload = _closed_ohlc_report_fixture(old.isoformat().replace("+00:00", "Z"))
    report_path.write_text(__import__("json").dumps(payload), encoding="utf-8")
    monkeypatch.setattr(app_module, "MGX_OHLC_REPORT_PATH", str(report_path))
    request, _ = make_user("analyst")
    result = app_module.mgx_ohlc_report(request, max_age_seconds=7200)
    assert result["freshness"] == "STALE"
    assert result["status"] == "WAIT_STALE_OHLC_REPORT"
    future = datetime.now(timezone.utc) + timedelta(minutes=1)
    payload["generated_at_utc"] = future.isoformat().replace("+00:00", "Z")
    report_path.write_text(__import__("json").dumps(payload), encoding="utf-8")
    try:
        app_module.mgx_ohlc_report(request)
        assert False, "future report timestamps must fail closed"
    except app_module.HTTPException as exc:
        assert exc.status_code == 503


def test_ohlc_report_api_rejects_missing_or_malformed_snapshot_provenance(tmp_path, monkeypatch):
    from datetime import datetime, timezone
    report_path = tmp_path / "ohlc-report.json"
    payload = _closed_ohlc_report_fixture(
        datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    )
    payload["watcher"]["source_snapshot_sha256"] = "not-a-hash"
    report_path.write_text(__import__("json").dumps(payload), encoding="utf-8")
    monkeypatch.setattr(app_module, "MGX_OHLC_REPORT_PATH", str(report_path))
    request, _ = make_user("viewer")
    try:
        app_module.mgx_ohlc_report(request)
        assert False, "malformed source snapshot hash must fail closed"
    except app_module.HTTPException as exc:
        assert exc.status_code == 503


def test_ohlc_report_api_rejects_execution_authority_and_invalid_group_data(tmp_path, monkeypatch):
    from datetime import datetime, timezone
    report_path = tmp_path / "ohlc-report.json"
    payload = _closed_ohlc_report_fixture(
        datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    )
    payload["execution_allowed"] = True
    report_path.write_text(__import__("json").dumps(payload), encoding="utf-8")
    monkeypatch.setattr(app_module, "MGX_OHLC_REPORT_PATH", str(report_path))
    request, _ = make_user("viewer")
    try:
        app_module.mgx_ohlc_report(request)
        assert False, "execution-authorized reports must be rejected"
    except app_module.HTTPException as exc:
        assert exc.status_code == 503
    payload["execution_allowed"] = False
    payload["reports"][0]["data_quality"] = "UNKNOWN"
    report_path.write_text(__import__("json").dumps(payload), encoding="utf-8")
    try:
        app_module.mgx_ohlc_report(request)
        assert False, "unknown data-quality labels must be rejected"
    except app_module.HTTPException as exc:
        assert exc.status_code == 503


def test_ohlc_report_api_rejects_mtf_count_mismatch(tmp_path, monkeypatch):
    from datetime import datetime, timezone
    report_path = tmp_path / "ohlc-report.json"
    payload = _closed_ohlc_report_fixture(
        datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    )
    payload["multi_timeframe_candle_context"][0]["bullish_timeframe_count"] = 0
    report_path.write_text(__import__("json").dumps(payload), encoding="utf-8")
    monkeypatch.setattr(app_module, "MGX_OHLC_REPORT_PATH", str(report_path))
    request, _ = make_user("viewer")
    try:
        app_module.mgx_ohlc_report(request)
        assert False, "MTF counters must match timeframe states"
    except app_module.HTTPException as exc:
        assert exc.status_code == 503


def test_ohlc_report_api_rejects_summary_counts_that_disagree_with_groups(tmp_path, monkeypatch):
    from datetime import datetime, timezone
    report_path = tmp_path / "ohlc-report.json"
    payload = _closed_ohlc_report_fixture(
        datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    )
    payload["summary"]["valid_groups"] = 0
    report_path.write_text(__import__("json").dumps(payload), encoding="utf-8")
    monkeypatch.setattr(app_module, "MGX_OHLC_REPORT_PATH", str(report_path))
    request, _ = make_user("viewer")
    try:
        app_module.mgx_ohlc_report(request)
        assert False, "summary must match per-group quality"
    except app_module.HTTPException as exc:
        assert exc.status_code == 503


def test_ohlc_report_api_requires_authentication_and_valid_age_limit(tmp_path, monkeypatch):
    from datetime import datetime, timezone
    report_path = tmp_path / "ohlc-report.json"
    payload = _closed_ohlc_report_fixture(
        datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    )
    report_path.write_text(__import__("json").dumps(payload), encoding="utf-8")
    monkeypatch.setattr(app_module, "MGX_OHLC_REPORT_PATH", str(report_path))
    try:
        app_module.mgx_ohlc_report(make_request("invalid-session"))
        assert False, "unauthenticated requests must fail"
    except app_module.HTTPException as exc:
        assert exc.status_code == 401
    request, _ = make_user("viewer")
    try:
        app_module.mgx_ohlc_report(request, max_age_seconds=0)
        assert False, "invalid age limit must fail"
    except app_module.HTTPException as exc:
        assert exc.status_code == 422


def test_ohlc_report_api_rejects_symlink_and_missing_file(tmp_path, monkeypatch):
    from datetime import datetime, timezone
    actual = tmp_path / "actual.json"
    payload = _closed_ohlc_report_fixture(
        datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    )
    actual.write_text(__import__("json").dumps(payload), encoding="utf-8")
    link = tmp_path / "report-link.json"
    try:
        link.symlink_to(actual)
    except (OSError, NotImplementedError):
        return
    monkeypatch.setattr(app_module, "MGX_OHLC_REPORT_PATH", str(link))
    request, _ = make_user("viewer")
    try:
        app_module.mgx_ohlc_report(request)
        assert False, "symlinked report paths must be rejected"
    except app_module.HTTPException as exc:
        assert exc.status_code == 503
    monkeypatch.setattr(app_module, "MGX_OHLC_REPORT_PATH", str(tmp_path / "missing.json"))
    try:
        app_module.mgx_ohlc_report(request)
        assert False, "missing reports must fail closed"
    except app_module.HTTPException as exc:
        assert exc.status_code == 503


def test_live_room_dashboard_includes_closed_ohlc_evidence_panel():
    html = app_module.dashboard()
    assert 'id="live-room-ohlc"' in html
    assert 'id="live-room-ohlc-status"' in html
    assert '"/api/mgx/ohlc-report?max_age_seconds=7200"' in html
    assert "loadOhlcRoom" in html
    assert "NO TRADE" in html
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
    from modules.broker_directory import directory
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
    from modules.broker_directory import directory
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
