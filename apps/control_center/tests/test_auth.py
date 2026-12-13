import sqlite3
from backend import auth


def test_bootstrap_admin_password_hash_and_session(tmp_path, monkeypatch):
    monkeypatch.setattr(auth, "DB_PATH", tmp_path / "auth.sqlite3")
    monkeypatch.setenv("ADMIN_USERNAME", "root_admin")
    monkeypatch.setenv("ADMIN_PASSWORD", "A-very-long-admin-password-2026")
    auth.init_auth(initialize=True)

    admin = auth.authenticate("root_admin", "A-very-long-admin-password-2026")
    assert admin is not None
    assert admin["role"] == "admin"
    assert auth.authenticate("root_admin", "wrong-password") is None

    token, csrf, expires = auth.create_session(admin["id"])
    session = auth.get_session(token)
    assert session is not None
    assert session[0]["username"] == "root_admin"
    assert session[1] == csrf
    assert expires > 0

    auth.revoke_session(token)
    assert auth.get_session(token) is None


def test_user_deactivation_revokes_sessions(tmp_path, monkeypatch):
    monkeypatch.setattr(auth, "DB_PATH", tmp_path / "auth.sqlite3")
    monkeypatch.delenv("ADMIN_USERNAME", raising=False)
    monkeypatch.delenv("ADMIN_PASSWORD", raising=False)
    auth.init_auth(initialize=True)

    user = auth.add_user("viewer_test", "a-very-long-user-password", "viewer")
    token, _, _ = auth.create_session(user["id"])
    assert auth.get_session(token) is not None

    assert auth.set_user_active(user["id"], False)
    assert auth.get_session(token) is None



def test_admin_cannot_deactivate_self_or_last_active_admin(tmp_path, monkeypatch):
    monkeypatch.setattr(auth, "DB_PATH", tmp_path / "auth.sqlite3")
    monkeypatch.setenv("ADMIN_USERNAME", "root_admin")
    monkeypatch.setenv("ADMIN_PASSWORD", "A-very-long-admin-password-2026")
    auth.init_auth(initialize=True)
    admin = auth.authenticate("root_admin", "A-very-long-admin-password-2026")

    try:
        auth.set_user_active(admin["id"], False, actor_user_id=admin["id"])
        assert False, "an admin must not deactivate their own account"
    except ValueError as exc:
        assert "own account" in str(exc)

    try:
        auth.set_user_active(admin["id"], False, actor_user_id=999)
        assert False, "the last active admin must not be deactivated"
    except ValueError as exc:
        assert "last active administrator" in str(exc)

    assert auth.authenticate("root_admin", "A-very-long-admin-password-2026") is not None

def test_login_throttle_persists_and_expires(tmp_path, monkeypatch):
    monkeypatch.setattr(auth, "DB_PATH", tmp_path / "auth.sqlite3")
    auth.init_auth(initialize=True)
    identity = "127.0.0.1|trader"
    assert auth.login_is_blocked(identity, now=1000) == (False, 0)
    for _ in range(8):
        auth.record_login_failure(identity, now=1000)
    blocked, retry = auth.login_is_blocked(identity, now=1000)
    assert blocked is True
    assert retry == 900
    assert auth.login_is_blocked(identity, now=1900) == (False, 0)


def test_successful_login_clears_throttle_state(tmp_path, monkeypatch):
    monkeypatch.setattr(auth, "DB_PATH", tmp_path / "auth.sqlite3")
    auth.init_auth(initialize=True)
    identity = "127.0.0.1|trader"
    for index in range(7):
        auth.record_login_failure(identity, now=2000 + index)
    auth.clear_login_failures(identity)
    assert auth.login_is_blocked(identity, now=2008) == (False, 0)



def test_session_ttl_is_bounded():
    assert auth._parse_session_ttl("60") == 60
    assert auth._parse_session_ttl("86400") == 86400
    for invalid in ("0", "59", "86401", "not-a-number"):
        try:
            auth._parse_session_ttl(invalid)
            assert False, f"invalid TTL accepted: {invalid}"
        except RuntimeError:
            pass


def test_auth_database_permissions_are_private_on_posix(tmp_path, monkeypatch):
    import os
    import stat
    monkeypatch.setattr(auth, "DB_PATH", tmp_path / "private" / "auth.sqlite3")
    auth.init_auth(initialize=True)
    if os.name == "posix":
        assert stat.S_IMODE(auth.DB_PATH.stat().st_mode) == 0o600
        assert stat.S_IMODE(auth.DB_PATH.parent.stat().st_mode) == 0o700


def test_login_rate_limit_keys_cover_ip_and_account_independently():
    first = auth.login_rate_limit_identities("192.0.2.10", "TraderA")
    rotated_user = auth.login_rate_limit_identities("192.0.2.10", "TraderB")
    rotated_ip = auth.login_rate_limit_identities("192.0.2.11", "TraderA")
    assert len(first) == 2
    assert first[0] == rotated_user[0]  # same source IP shares a conservative limit
    assert first[1] != rotated_user[1]  # pair-specific tracking remains distinct
    assert first[0] != rotated_ip[0]  # different IP is independently tracked
    assert first[1] != rotated_ip[1]


def test_ipv6_rate_limit_groups_privacy_addresses_by_subnet():
    first = auth.login_rate_limit_identities("2001:db8:abcd:12::1", "TraderA")
    rotated = auth.login_rate_limit_identities("2001:db8:abcd:12::beef", "TraderA")
    other_subnet = auth.login_rate_limit_identities("2001:db8:abcd:13::1", "TraderA")
    assert first[0] == rotated[0]
    assert first[1] != rotated[1]
    assert first[0] != other_subnet[0]


def test_ipv4_rate_limit_keeps_exact_source_address():
    first = auth.login_rate_limit_identities("192.0.2.10", "TraderA")
    other = auth.login_rate_limit_identities("192.0.2.11", "TraderA")
    assert first[0] != other[0]


def test_missing_auth_database_after_restart_fails_without_recreation(tmp_path, monkeypatch):
    monkeypatch.setattr(auth, "DB_PATH", tmp_path / "auth.sqlite3")
    monkeypatch.delenv("ADMIN_USERNAME", raising=False)
    monkeypatch.delenv("ADMIN_PASSWORD", raising=False)
    auth.init_auth(initialize=True)
    user = auth.add_user("restart_viewer", "a-very-long-user-password", "viewer")
    assert user["active"] is True
    auth.DB_PATH.unlink()
    try:
        auth.init_auth()
        assert False, "missing auth database must fail closed"
    except RuntimeError as exc:
        assert "AUTH_DATABASE_MISSING_OR_UNAVAILABLE" in str(exc)
    assert not auth.DB_PATH.exists()


def test_connection_context_closes_handle(tmp_path, monkeypatch):
    monkeypatch.setattr(auth, "DB_PATH", tmp_path / "auth.sqlite3")
    auth.init_auth(initialize=True)
    with auth._connect() as db:
        db.execute("SELECT 1").fetchone()
    try:
        db.execute("SELECT 1")
        assert False, "connection must be closed after the context exits"
    except sqlite3.ProgrammingError:
        pass
    auth.DB_PATH.unlink()
    assert not auth.DB_PATH.exists()


def test_empty_auth_database_is_rejected_without_schema_bootstrap(tmp_path, monkeypatch):
    monkeypatch.setattr(auth, "DB_PATH", tmp_path / "auth.sqlite3")
    auth.DB_PATH.write_bytes(b"")
    try:
        auth.init_auth()
        assert False, "empty auth database must fail closed"
    except RuntimeError as exc:
        assert "AUTH_DATABASE_SCHEMA" in str(exc)
    assert auth.DB_PATH.stat().st_size == 0


def test_explicit_auth_bootstrap_refuses_existing_database(tmp_path, monkeypatch):
    monkeypatch.setattr(auth, "DB_PATH", tmp_path / "auth.sqlite3")
    auth.init_auth(initialize=True)
    try:
        auth.init_auth(initialize=True)
        assert False, "existing auth database must not be reinitialized"
    except RuntimeError as exc:
        assert "AUTH_DATABASE_ALREADY_EXISTS" in str(exc)
