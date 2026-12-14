"""MGX Mobile QR pairing: TTL, single use, rate limit, revocation, read-only scope."""
import base64
import json
import os
import secrets
import time
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qsl, urlsplit

import pytest
from fastapi.routing import APIRoute

from backend import app as app_module
from backend import auth, mobile_api, mobile_pairing
from backend.qr_encoder import encode_matrix, matrix_to_png

FP = "ab" * 32
# A syntactically valid DER SubjectPublicKeyInfo for an Ed25519 key (test vector shape).
PUBKEY = base64.b64encode(bytes.fromhex("302a300506032b6570032100") + secrets.token_bytes(32)).decode()


@pytest.fixture(autouse=True)
def isolated_pairing(tmp_path, monkeypatch):
    monkeypatch.setenv("MOBILE_PAIRING_DB_PATH", str(tmp_path / "mobile_pairing.sqlite3"))
    monkeypatch.setenv("MGX_MOBILE_GATEWAY_HOST", "192.168.1.20")
    monkeypatch.setenv("MGX_MOBILE_GATEWAY_PORT", "8443")
    monkeypatch.setenv("MGX_MOBILE_TLS_CERT_SHA256", FP)
    monkeypatch.delenv("MGX_MT5_COMMON_FILES_DIR", raising=False)
    monkeypatch.delenv("MGX_MT5_AUDIT_CSV_PATH", raising=False)
    yield


def admin_request(method="POST"):
    username = "pair_admin_" + secrets.token_hex(4)
    with auth._connect() as db:
        salt = secrets.token_bytes(16)
        db.execute(
            "INSERT INTO users(username,password_hash,salt,role,active,created_at) VALUES(?,?,?,?,1,?)",
            (username, "00", salt.hex(), "admin", int(time.time())),
        )
        user_id = db.execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone()[0]
    token, csrf, _ = auth.create_session(user_id)
    return SimpleNamespace(cookies={"forex_session": token}, headers={"x-csrf-token": csrf},
                           method=method), user_id


def phone_request(token=None, method="GET", peer="192.168.1.50"):
    headers = {"authorization": f"Bearer {token}"} if token else {}
    return SimpleNamespace(headers=headers, method=method, cookies={},
                           client=SimpleNamespace(host=peer))


def code_of(uri):
    return dict(parse_qsl(urlsplit(uri).query))["code"]


def new_session(user_id=1, now=None):
    return mobile_pairing.create_pairing_session(user_id, now=now)


def test_qr_payload_is_versioned_uri_without_long_lived_secrets():
    session = new_session()
    uri = session["pairing_uri"]
    parts = urlsplit(uri)
    assert parts.scheme == "mgx" and parts.netloc == "pair"
    params = dict(parse_qsl(parts.query))
    assert tuple(params) == mobile_pairing.PAIRING_URI_KEYS
    assert params["v"] == "1" and params["host"] == "192.168.1.20" and params["port"] == "8443"
    assert params["fp"] == FP
    assert len(params["code"]) == 26
    assert int(params["exp"]) == session["expires_at"]
    assert int(params["exp"]) - int(time.time()) <= 120
    lowered = uri.lower()
    for forbidden in ("password", "token", "secret", "api_key", "apikey", "session", "csrf", "bearer"):
        assert forbidden not in lowered
    with mobile_pairing._connect() as db:
        stored = [tuple(r) for r in db.execute("SELECT * FROM pairing_sessions")]
    assert params["code"] not in json.dumps(stored)  # only the hash is stored


def test_pairing_requires_configured_gateway(monkeypatch):
    monkeypatch.delenv("MGX_MOBILE_TLS_CERT_SHA256")
    with pytest.raises(mobile_pairing.PairingNotConfigured):
        new_session()
    monkeypatch.setenv("MGX_MOBILE_TLS_CERT_SHA256", "not-a-fingerprint")
    with pytest.raises(mobile_pairing.PairingNotConfigured):
        new_session()


def test_code_redeems_once_and_issues_read_only_token():
    session = new_session()
    result = mobile_pairing.redeem_pairing_code(code_of(session["pairing_uri"]), "Pixel 9", PUBKEY, "192.168.1.50")
    assert result["scope"] == "mobile:read" and result["token_type"] == "Bearer"
    assert result["access_token"] not in session["pairing_uri"]
    with pytest.raises(mobile_pairing.PairingError):
        mobile_pairing.redeem_pairing_code(code_of(session["pairing_uri"]), "Other phone", PUBKEY, "192.168.1.51")
    with mobile_pairing._connect() as db:
        dump = json.dumps([tuple(r) for r in db.execute("SELECT * FROM paired_devices")])
    assert result["access_token"] not in dump


def test_code_expires_after_ttl():
    now = int(time.time())
    session = new_session(now=now)
    with pytest.raises(mobile_pairing.PairingError):
        mobile_pairing.redeem_pairing_code(code_of(session["pairing_uri"]), "Pixel", PUBKEY,
                                           "192.168.1.50", now=now + 121)


def test_new_session_cancels_previous_pending_code():
    first = new_session(user_id=7)
    new_session(user_id=7)
    with pytest.raises(mobile_pairing.PairingError):
        mobile_pairing.redeem_pairing_code(code_of(first["pairing_uri"]), "Pixel", PUBKEY, "10.0.0.2")


def test_failed_redeems_are_rate_limited_per_source():
    session = new_session()
    for _ in range(mobile_pairing.REDEEM_MAX_FAILURES_PER_SOURCE):
        with pytest.raises(mobile_pairing.PairingError):
            mobile_pairing.redeem_pairing_code("A" * 26, "Pixel", PUBKEY, "192.168.1.66")
    # Even the correct code is refused from the blocked source.
    with pytest.raises(mobile_pairing.PairingRateLimited) as blocked:
        mobile_pairing.redeem_pairing_code(code_of(session["pairing_uri"]), "Pixel", PUBKEY, "192.168.1.66")
    assert blocked.value.retry_after > 0
    # A different source can still pair with the valid code.
    assert mobile_pairing.redeem_pairing_code(code_of(session["pairing_uri"]), "Pixel", PUBKEY, "192.168.1.67")


def test_global_failure_budget_blocks_distributed_guessing():
    for i in range(mobile_pairing.REDEEM_MAX_FAILURES_GLOBAL):
        with pytest.raises(mobile_pairing.PairingError):
            mobile_pairing.redeem_pairing_code("B" * 26, "Pixel", PUBKEY, f"10.1.{i}.9")
    session = new_session()
    with pytest.raises(mobile_pairing.PairingRateLimited):
        mobile_pairing.redeem_pairing_code(code_of(session["pairing_uri"]), "Pixel", PUBKEY, "10.9.9.9")


def test_invalid_public_key_and_device_name_are_rejected():
    session = new_session()
    with pytest.raises(mobile_pairing.PairingError):
        mobile_pairing.redeem_pairing_code(code_of(session["pairing_uri"]), "Pixel", "not base64!!" * 5, "10.0.0.1")
    with pytest.raises(mobile_pairing.PairingError):
        mobile_pairing.redeem_pairing_code(code_of(session["pairing_uri"]), "\x00\x01", PUBKEY, "10.0.0.1")


def test_revoked_device_token_is_rejected_and_listed_as_revoked():
    session = new_session()
    result = mobile_pairing.redeem_pairing_code(code_of(session["pairing_uri"]), "Pixel", PUBKEY, "10.0.0.1")
    assert mobile_api.mobile_me(phone_request(result["access_token"]))["device"]["state"] == "ACTIVE"
    assert mobile_pairing.revoke_device(result["device_id"])
    with pytest.raises(app_module.HTTPException) as exc:
        mobile_api.mobile_status(phone_request(result["access_token"]))
    assert exc.value.status_code == 401
    states = {d["device_id"]: d["state"] for d in mobile_pairing.list_devices()}
    assert states[result["device_id"]] == "REVOKED"
    assert all("token" not in key for d in mobile_pairing.list_devices() for key in d)


def test_expired_device_token_is_rejected():
    session = new_session()
    result = mobile_pairing.redeem_pairing_code(code_of(session["pairing_uri"]), "Pixel", PUBKEY, "10.0.0.1")
    assert mobile_pairing.authenticate_device_token(result["access_token"], now=result["expires_at"] + 1) is None


def test_mobile_token_is_read_only_and_cannot_reach_owner_routes():
    session = new_session()
    token = mobile_pairing.redeem_pairing_code(code_of(session["pairing_uri"]), "Pixel", PUBKEY, "10.0.0.1")["access_token"]
    for method in ("POST", "PUT", "PATCH", "DELETE"):
        with pytest.raises(app_module.HTTPException) as exc:
            mobile_api.require_mobile_read_scope(phone_request(token, method=method))
        assert exc.value.status_code == 403
    # A bearer token is not a Control Center session: owner/admin routes refuse it.
    owner_like = phone_request(token)
    for endpoint in (app_module.status, app_module.list_mobile_devices, app_module.users):
        with pytest.raises(app_module.HTTPException) as exc:
            endpoint(owner_like)
        assert exc.value.status_code == 401
    with pytest.raises(app_module.HTTPException):
        app_module.activate_emergency_stop(phone_request(token, method="POST"))


def test_every_mobile_token_route_is_get_only():
    import inspect
    for route in app_module.app.routes:
        if not isinstance(route, APIRoute):
            continue
        source = inspect.getsource(route.endpoint)
        if "require_mobile_read_scope(" in source:
            assert route.methods <= {"GET", "HEAD"}, route.path


def test_gateway_app_exposes_only_phone_routes():
    gateway = mobile_api.build_mobile_gateway_app()
    paths = {r.path for r in gateway.routes if isinstance(r, APIRoute)}
    assert paths == {"/api/mobile/v1/pair/redeem", "/api/mobile/v1/me", "/api/mobile/v1/status"}


def test_owner_endpoints_require_admin_and_return_scannable_qr():
    request, _ = admin_request()
    result = app_module.create_mobile_pairing_session(request)
    assert result["execution_allowed"] is False
    assert result["qr_svg"].startswith("<svg")
    png = base64.b64decode(result["qr_png_base64"])
    assert png.startswith(b"\x89PNG")
    assert png == matrix_to_png(encode_matrix(result["pairing_uri"], ecl="M"))
    viewer = auth.add_user("pair_viewer_" + secrets.token_hex(4), "a-long-test-password-2026", "viewer")
    token, csrf, _ = auth.create_session(viewer["id"])
    with pytest.raises(app_module.HTTPException) as exc:
        app_module.create_mobile_pairing_session(SimpleNamespace(
            cookies={"forex_session": token}, headers={"x-csrf-token": csrf}, method="POST"))
    assert exc.value.status_code == 403
    no_csrf, _ = admin_request()
    no_csrf.headers = {}
    with pytest.raises(app_module.HTTPException) as exc:
        app_module.create_mobile_pairing_session(no_csrf)
    assert exc.value.status_code == 403


def test_redeem_endpoint_maps_errors_without_leaking_details():
    payload = mobile_api.MobileRedeemPayload(code="C" * 26, device_name="Pixel", public_key=PUBKEY)
    with pytest.raises(app_module.HTTPException) as exc:
        mobile_api.mobile_redeem_pairing_code(payload, phone_request(peer="172.16.0.5"))
    assert exc.value.status_code == 400
    assert exc.value.detail == "pairing_code_invalid_expired_or_used"


def test_status_reports_not_available_when_no_ea_data():
    session = new_session()
    token = mobile_pairing.redeem_pairing_code(code_of(session["pairing_uri"]), "Pixel", PUBKEY, "10.0.0.1")["access_token"]
    snap = mobile_api.mobile_status(phone_request(token))
    assert snap["read_only"] is True and snap["execution_allowed"] is False
    assert snap["terminals"] == "NOT_AVAILABLE"
    assert snap["risk_state_files"] == "NOT_AVAILABLE"
    assert snap["audit"] == "NOT_AVAILABLE"


def _write_status(directory: Path, generated: str, **extra):
    doc = {"schema": "MGX_STATUS_V1", "generated_at_utc": generated,
           "account": {"login": 123, "balance": 1000.5, "currency": "USD"},
           "locks": {"start_enabled": False, "allow_new_entries": False},
           "execution_allowed": True, "evil": {"nested": {"x": 1}}}
    doc.update(extra)
    (directory / "MGX_Status_123_777.json").write_text(json.dumps(doc), encoding="utf-8")


def test_status_file_is_allowlisted_fresh_or_stale_and_never_grants_execution(tmp_path, monkeypatch):
    monkeypatch.setenv("MGX_MT5_COMMON_FILES_DIR", str(tmp_path))
    from datetime import datetime, timezone
    now = time.time()
    _write_status(tmp_path, datetime.fromtimestamp(now - 3, timezone.utc).isoformat())
    snap = mobile_api.build_status_snapshot(now=now)
    term = snap["terminals"][0]
    assert term["state"] == "FRESH"
    assert term["account"]["balance"] == 1000.5
    assert term["execution_allowed"] is False
    assert "evil" not in term
    assert term["risk"] == "NOT_AVAILABLE"  # missing section is not invented
    _write_status(tmp_path, datetime.fromtimestamp(now - 600, timezone.utc).isoformat())
    assert mobile_api.build_status_snapshot(now=now)["terminals"][0]["state"] == "STALE"
    (tmp_path / "MGX_Status_123_777.json").write_text("{not json", encoding="utf-8")
    assert mobile_api.build_status_snapshot(now=now)["terminals"][0]["state"] == "INVALID"


def test_audit_tail_is_read_from_configured_csv(tmp_path, monkeypatch):
    path = tmp_path / "MGX_Audit_777_XAUUSD_PERIOD_M15.csv"
    rows = ["time_server,symbol,magic,event,details"] + [
        f"2025.10.06 10:00:{i:02d},XAUUSD,777,EVENT_{i},detail {i}" for i in range(30)]
    path.write_text("\n".join(rows) + "\n", encoding="ascii")
    monkeypatch.setenv("MGX_MT5_AUDIT_CSV_PATH", str(path))
    audit = mobile_api.read_audit_tail()
    assert audit["state"] == "VALID" and audit["rows_seen"] == 30
    assert len(audit["events"]) == 20 and audit["events"][-1]["event"] == "EVENT_29"


def test_mobile_modules_never_touch_execution_locks():
    root = Path(mobile_api.__file__).parent
    for name in ("mobile_api.py", "mobile_pairing.py", "qr_encoder.py"):
        text = (root / name).read_text(encoding="utf-8")
        for forbidden in ("OrderSend", "_emergency_stop_active", "InpStartEnabled = true",
                          "MGX_EXECUTION_BUILD_ENABLED=true", "execution_allowed\": True"):
            assert forbidden not in text


def test_phone_can_unpair_itself_and_token_stops_working():
    session = new_session()
    token = mobile_pairing.redeem_pairing_code(code_of(session["pairing_uri"]), "Pixel", PUBKEY, "10.0.0.1")["access_token"]
    assert mobile_api.mobile_unpair_self(phone_request(token, method="DELETE"))["revoked"] is True
    assert mobile_pairing.authenticate_device_token(token) is None
    with pytest.raises(app_module.HTTPException) as exc:
        mobile_api.mobile_unpair_self(phone_request(token, method="DELETE"))
    assert exc.value.status_code == 401
    assert mobile_pairing.list_devices()[0]["state"] == "REVOKED"
    with pytest.raises(app_module.HTTPException):
        mobile_api.mobile_unpair_self(phone_request(None, method="DELETE"))


def test_unpair_route_is_the_only_non_get_token_route_and_only_revokes():
    methods = {(p, tuple(m)) for p, _, m in mobile_api.MOBILE_ROUTES}
    assert methods == {("/api/mobile/v1/pair/redeem", ("POST",)), ("/api/mobile/v1/me", ("GET",)),
                       ("/api/mobile/v1/me", ("DELETE",)), ("/api/mobile/v1/status", ("GET",))}
    import inspect
    source = inspect.getsource(mobile_api.mobile_unpair_self)
    assert "revoke_device_token" in source and "create_" not in source


def test_owner_revoke_is_visible_to_the_phone_immediately():
    session = new_session()
    result = mobile_pairing.redeem_pairing_code(code_of(session["pairing_uri"]), "Pixel", PUBKEY, "10.0.0.1")
    request, _ = admin_request(method="DELETE")
    app_module.revoke_mobile_device(result["device_id"], request)
    with pytest.raises(app_module.HTTPException) as exc:
        mobile_api.mobile_status(phone_request(result["access_token"]))
    assert exc.value.status_code == 401


def test_scope_is_always_mobile_read_and_code_is_one_time_across_phones():
    session = new_session()
    code = code_of(session["pairing_uri"])
    first = mobile_pairing.redeem_pairing_code(code, "Phone A", PUBKEY, "10.0.0.1")
    assert first["scope"] == "mobile:read"
    with pytest.raises(mobile_pairing.PairingError):
        mobile_pairing.redeem_pairing_code(code, "Phone B", PUBKEY, "10.0.0.2")
    assert mobile_api.mobile_me(phone_request(first["access_token"]))["device"]["scope"] == "mobile:read"


@pytest.mark.parametrize("host,ok", [
    ("192.168.1.20", True), ("10.0.0.5", True), ("172.16.4.4", True), ("mgx-pc.local", True),
    ("8.8.8.8", False), ("0.0.0.0", False), ("127.0.0.1", False), ("169.254.1.1", False),
    ("100.101.102.103", False), ("mgx.ts.net", False), ("example.com", False), ("", False),
])
def test_lan_host_policy_defaults(host, ok):
    assert mobile_pairing.is_lan_host(host) is ok


def test_overlay_hosts_only_when_explicitly_enabled(monkeypatch):
    assert mobile_pairing.is_lan_host("100.101.102.103", allow_overlay=True)
    monkeypatch.setenv("MGX_MOBILE_GATEWAY_HOST", "100.101.102.103")
    with pytest.raises(mobile_pairing.PairingNotConfigured):
        new_session()
    monkeypatch.setenv("MGX_MOBILE_ALLOW_OVERLAY_HOST", "true")
    assert "host=100.101.102.103" in new_session()["pairing_uri"]


def test_public_gateway_host_is_refused(monkeypatch):
    monkeypatch.setenv("MGX_MOBILE_GATEWAY_HOST", "8.8.8.8")
    with pytest.raises(mobile_pairing.PairingNotConfigured):
        new_session()


def test_gateway_config_file_fallback(tmp_path, monkeypatch):
    for name in ("MGX_MOBILE_GATEWAY_HOST", "MGX_MOBILE_GATEWAY_PORT", "MGX_MOBILE_TLS_CERT_SHA256"):
        monkeypatch.delenv(name)
    with pytest.raises(mobile_pairing.PairingNotConfigured):
        new_session()
    from backend import mobile_gateway
    path = mobile_gateway.write_gateway_config("192.168.1.30", 8443, "cd" * 32)
    assert path == mobile_pairing.gateway_config_path()
    params = dict(parse_qsl(urlsplit(new_session()["pairing_uri"]).query))
    assert params["host"] == "192.168.1.30" and params["fp"] == "cd" * 32
    assert "code" not in path.read_text(encoding="utf-8")


def test_gateway_refuses_public_or_wildcard_bind():
    from backend import mobile_gateway
    for host in ("0.0.0.0", "8.8.8.8", "127.0.0.1"):
        with pytest.raises(SystemExit):
            mobile_gateway.validate_bind(host, 8443, allow_overlay=False)
    mobile_gateway.validate_bind("192.168.1.20", 8443, allow_overlay=False)


def test_gateway_certificate_fingerprint_matches_pinned_der(tmp_path):
    pytest.importorskip("cryptography")
    import hashlib, ssl
    from backend import mobile_gateway
    cert, key = mobile_gateway.ensure_certificate(tmp_path / "gw", "192.168.1.20")
    pem = cert.read_text(encoding="ascii")
    assert mobile_gateway.cert_sha256_from_pem(pem) == hashlib.sha256(ssl.PEM_cert_to_DER_cert(pem)).hexdigest()
    if os.name == "posix":
        assert (key.stat().st_mode & 0o077) == 0


def test_control_center_has_admin_only_pair_mobile_page():
    html = app_module.HTML
    assert 'id="page-mobile"' in html and 'id="mobile-nav"' in html and "hidden>" in html.split('id="mobile-nav"')[1][:120]
    assert "createMobilePairing" in html and "revokeMobileDevice" in html and "mobileCountdown" in html
    assert "(name==='users'||name==='mobile')&&(!currentUser||currentUser.role!=='admin')" in html


def test_status_allowlist_includes_positions_and_consensus(tmp_path, monkeypatch):
    monkeypatch.setenv("MGX_MT5_COMMON_FILES_DIR", str(tmp_path))
    from datetime import datetime, timezone
    now = time.time()
    _write_status(tmp_path, datetime.fromtimestamp(now, timezone.utc).isoformat(),
                  consensus={"mode": "SHADOW", "decision": "NO_TRADE", "voters": [{"name": "trend", "vote": "BUY"}]},
                  positions={"items": [{"symbol": "XAUUSD", "volume": 0.01}]})
    term = mobile_api.build_status_snapshot(now=now)["terminals"][0]
    assert term["consensus"]["decision"] == "NO_TRADE"
    assert term["positions"]["items"][0]["symbol"] == "XAUUSD"
