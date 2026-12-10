"""Pure HMAC primitive for the future local MT5 identity Gateway.

This module does not load, generate, persist, or protect keys. Production callers
must obtain key bytes from the owner-approved Windows DPAPI boundary and must
invoke this only inside the local Gateway process.
"""
from __future__ import annotations

import hashlib
import hmac
import re
import unicodedata

_DOMAIN = b"MGX:MT5:ACCOUNT:FINGERPRINT:V1\x00"
_LOGIN = re.compile(r"^[0-9]{1,20}$")


def canonical_account_identity_message(
    broker_server_id: str, account_login: str
) -> bytes:
    """Encode exact broker-server UTF-8 bytes and numeric MT5 login unambiguously.

    Broker server case and spelling are intentionally preserved: there is no
    undocumented lowercasing, trimming, Unicode normalization, or aliasing.
    """
    if not isinstance(broker_server_id, str):
        raise ValueError("broker_server_id_must_be_text")
    if not broker_server_id or len(broker_server_id.encode("utf-8")) > 128:
        raise ValueError("broker_server_id_length_invalid")
    if any(unicodedata.category(char) == "Cc" for char in broker_server_id):
        raise ValueError("broker_server_id_control_character")
    if not isinstance(account_login, str) or not _LOGIN.fullmatch(account_login):
        raise ValueError("account_login_must_be_1_to_20_digits")

    server = broker_server_id.encode("utf-8")
    login = account_login.encode("ascii")
    return (
        _DOMAIN
        + len(server).to_bytes(2, "big")
        + server
        + len(login).to_bytes(2, "big")
        + login
    )


def compute_account_fingerprint(
    key: bytes, broker_server_id: str, account_login: str
) -> str:
    """Return a lowercase HMAC-SHA-256 fingerprint; never log key or login."""
    if not isinstance(key, bytes) or len(key) < 32:
        raise ValueError("identity_key_must_be_at_least_32_bytes")
    message = canonical_account_identity_message(broker_server_id, account_login)
    return hmac.new(key, message, hashlib.sha256).hexdigest()
