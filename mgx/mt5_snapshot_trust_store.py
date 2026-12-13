"""Local-only trust-key loading for offline MT5 snapshot attestations.

Trust material is deliberately external to the repository. This module never
creates, rotates, exports, or logs keys; it only reads an operator-provisioned
JSON keyring and resolves an exact key/device/identity-epoch tuple.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import stat
from typing import Any, Callable

_KEY_ID = re.compile(r"^[A-Za-z0-9._:-]{8,128}$")
_DEVICE_ID = re.compile(r"^[A-Za-z0-9._:-]{8,128}$")
_EPOCH_ID = re.compile(r"^[A-Za-z0-9._:-]{8,128}$")
_KEY_HEX = re.compile(r"^(?:[0-9a-fA-F]{2}){32,128}$")
_TOP_LEVEL = {"schema_version", "keys"}
_KEY_FIELDS = {"key_id", "device_id", "identity_epoch", "key_hex"}
_MAX_KEYRING_BYTES = 64 * 1024


def _unique_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("trust_keyring_duplicate_json_key")
        result[key] = value
    return result


def load_mt5_snapshot_trust_keyring(
    path: str | Path,
) -> tuple[Callable[[str, str, str], bytes | None], int]:
    """Load a strict, permission-checked keyring without exposing key material.

    POSIX files must not grant group/other permissions (recommended mode 0600).
    Windows ACLs are not introspected here and must be restricted by the operator.
    Symlinks, non-regular files, oversized files, duplicate scopes and malformed
    entries are rejected. The returned resolver matches all three scope fields.
    """
    keyring_path = Path(path).expanduser()
    if keyring_path.is_symlink():
        raise ValueError("trust_keyring_must_not_be_symlink")
    try:
        info = keyring_path.stat()
    except OSError as exc:
        raise ValueError("trust_keyring_unavailable") from exc
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("trust_keyring_must_be_regular_file")
    if info.st_size <= 0 or info.st_size > _MAX_KEYRING_BYTES:
        raise ValueError("trust_keyring_size_invalid")
    if os.name == "posix" and stat.S_IMODE(info.st_mode) & 0o077:
        raise ValueError("trust_keyring_permissions_too_open_use_0600")

    try:
        raw = keyring_path.read_bytes()
        if len(raw) > _MAX_KEYRING_BYTES:
            raise ValueError("trust_keyring_size_invalid")
        document: Any = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_json_object)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise ValueError("trust_keyring_json_invalid") from exc
    if not isinstance(document, dict) or set(document) != _TOP_LEVEL:
        raise ValueError("trust_keyring_fields_invalid")
    if document["schema_version"] != "1":
        raise ValueError("trust_keyring_schema_version_unsupported")
    entries = document["keys"]
    if not isinstance(entries, list) or not entries or len(entries) > 256:
        raise ValueError("trust_keyring_keys_invalid")

    keys: dict[tuple[str, str, str], bytes] = {}
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != _KEY_FIELDS:
            raise ValueError("trust_keyring_entry_fields_invalid")
        key_id, device_id, epoch, key_hex = (
            entry["key_id"], entry["device_id"], entry["identity_epoch"], entry["key_hex"]
        )
        if not isinstance(key_id, str) or not _KEY_ID.fullmatch(key_id):
            raise ValueError("trust_keyring_key_id_invalid")
        if not isinstance(device_id, str) or not _DEVICE_ID.fullmatch(device_id):
            raise ValueError("trust_keyring_device_id_invalid")
        if not isinstance(epoch, str) or not _EPOCH_ID.fullmatch(epoch):
            raise ValueError("trust_keyring_identity_epoch_invalid")
        if not isinstance(key_hex, str) or not _KEY_HEX.fullmatch(key_hex):
            raise ValueError("trust_keyring_key_hex_invalid")
        scope = (key_id, device_id, epoch)
        if scope in keys:
            raise ValueError("trust_keyring_duplicate_scope")
        keys[scope] = bytes.fromhex(key_hex)

    def resolve(key_id: str, device_id: str, identity_epoch: str) -> bytes | None:
        return keys.get((key_id, device_id, identity_epoch))

    return resolve, len(keys)
