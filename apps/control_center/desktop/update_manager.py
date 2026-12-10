"""Signed-update metadata validation for Meta MGX 5."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import tempfile
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

_VERSION = re.compile(
    r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:-([0-9A-Za-z.-]+))?$"
)
_ALLOWED_ARTIFACT_HOSTS = {"github.com", "release-assets.githubusercontent.com"}
_ALLOWED_MANIFEST_HOSTS = {"github.com", "raw.githubusercontent.com", "release-assets.githubusercontent.com"}


def _version(value: str):
    """Parse strict SemVer core and prerelease identifiers."""
    match = _VERSION.fullmatch(value) if isinstance(value, str) else None
    if not match:
        raise ValueError("version must use MAJOR.MINOR.PATCH[-prerelease]")
    prerelease_text = match.group(4)
    prerelease = None
    if prerelease_text is not None:
        identifiers = prerelease_text.split(".")
        if any(not item for item in identifiers):
            raise ValueError("version prerelease identifiers must not be empty")
        for item in identifiers:
            if not re.fullmatch(r"[0-9A-Za-z-]+", item):
                raise ValueError("version prerelease identifier is invalid")
            if item.isdigit() and len(item) > 1 and item.startswith("0"):
                raise ValueError("numeric prerelease identifiers must not have leading zeroes")
        prerelease = tuple(identifiers)
    return int(match.group(1)), int(match.group(2)), int(match.group(3)), prerelease


def _compare_versions(left: str, right: str) -> int:
    """Return -1, 0, or 1 using SemVer precedence."""
    a = _version(left)
    b = _version(right)
    core_a, core_b = a[:3], b[:3]
    if core_a != core_b:
        return (core_a > core_b) - (core_a < core_b)
    pre_a, pre_b = a[3], b[3]
    if pre_a is None and pre_b is None:
        return 0
    if pre_a is None:
        return 1
    if pre_b is None:
        return -1
    for item_a, item_b in zip(pre_a, pre_b):
        if item_a == item_b:
            continue
        numeric_a, numeric_b = item_a.isdigit(), item_b.isdigit()
        if numeric_a and numeric_b:
            return (int(item_a) > int(item_b)) - (int(item_a) < int(item_b))
        if numeric_a != numeric_b:
            return -1 if numeric_a else 1
        return (item_a > item_b) - (item_a < item_b)
    return (len(pre_a) > len(pre_b)) - (len(pre_a) < len(pre_b))


def _canonical_payload(manifest: dict[str, Any]) -> bytes:
    signed = {key: value for key, value in manifest.items() if key != "signature"}
    return json.dumps(signed, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def _validate_https_url(value: str, *, allowed_hosts: set[str], label: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{label} URL must be a string")
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError as exc:
        raise ValueError(f"{label} URL is malformed") from exc
    host = (parsed.hostname or "").lower()
    if (
        parsed.scheme.lower() != "https"
        or host not in allowed_hosts
        or port not in (None, 443)
        or parsed.username is not None
        or parsed.password is not None
        or not parsed.path
        or parsed.fragment
    ):
        raise ValueError(f"{label} URL is not an allowed HTTPS URL")
    return value


class _AllowlistRedirectHandler(urllib.request.HTTPRedirectHandler):
    def __init__(self, allowed_hosts: set[str]):
        super().__init__()
        self.allowed_hosts = allowed_hosts

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _validate_https_url(
            newurl, allowed_hosts=self.allowed_hosts, label="redirected update manifest"
        )
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _verify_signature(manifest: dict[str, Any], public_key_b64: str) -> None:
    if not public_key_b64:
        raise ValueError("update verification key is not configured")
    try:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

        public_bytes = base64.b64decode(public_key_b64, validate=True)
        signature = base64.b64decode(manifest["signature"], validate=True)
        if len(public_bytes) != 32 or len(signature) != 64:
            raise ValueError("invalid Ed25519 key or signature length")
        key = Ed25519PublicKey.from_public_bytes(public_bytes)
        key.verify(signature, _canonical_payload(manifest))
    except Exception as exc:
        raise ValueError("release manifest signature verification failed") from exc


@dataclass(frozen=True)
class UpdateDecision:
    current_version: str
    latest_version: str | None
    update_available: bool
    status: str
    artifact_url: str | None = None
    artifact_sha256: str | None = None


def verify_release_manifest(
    manifest: dict[str, Any],
    *,
    current_version: str,
    public_key_b64: str,
    expected_channel: str | None = None,
) -> UpdateDecision:
    required = {
        "schema_version",
        "product",
        "channel",
        "version",
        "minimum_version",
        "artifact_url",
        "artifact_sha256",
        "signature",
    }
    if not isinstance(manifest, dict) or set(manifest) != required:
        raise ValueError("release manifest fields do not match supported schema")
    if manifest["schema_version"] != 1 or manifest["product"] != "Meta_MGX_5":
        raise ValueError("unsupported update manifest")
    if manifest["channel"] not in {"stable", "preview"}:
        raise ValueError("unsupported release channel")
    if expected_channel is not None:
        if expected_channel not in {"stable", "preview"} or manifest["channel"] != expected_channel:
            raise ValueError("release channel does not match this installation")

    # Authenticate the complete manifest before trusting version, URL, or recovery fields.
    _verify_signature(manifest, public_key_b64)

    current = _version(current_version)
    latest = _version(manifest["version"])
    minimum = _version(manifest["minimum_version"])
    url = _validate_https_url(
        manifest["artifact_url"],
        allowed_hosts=_ALLOWED_ARTIFACT_HOSTS,
        label="artifact",
    )
    digest = manifest["artifact_sha256"]
    if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("artifact SHA-256 is invalid")

    if _compare_versions(manifest["version"], current_version) <= 0:
        return UpdateDecision(current_version, manifest["version"], False, "UP_TO_DATE")
    if _compare_versions(current_version, manifest["minimum_version"]) < 0:
        return UpdateDecision(
            current_version, manifest["version"], False, "MANUAL_RECOVERY_REQUIRED"
        )
    return UpdateDecision(
        current_version, manifest["version"], True, "UPDATE_AVAILABLE", url, digest
    )


def fetch_update_manifest(
    manifest_url: str,
    *,
    current_version: str,
    public_key_b64: str,
    expected_channel: str | None = None,
    timeout: float = 8.0,
) -> UpdateDecision:
    _validate_https_url(
        manifest_url, allowed_hosts=_ALLOWED_MANIFEST_HOSTS, label="update manifest"
    )
    request = urllib.request.Request(
        manifest_url,
        headers={"Accept": "application/json", "User-Agent": "Meta-MGX-5-Updater"},
    )
    opener = urllib.request.build_opener(
        _AllowlistRedirectHandler(_ALLOWED_MANIFEST_HOSTS)
    )
    try:
        with opener.open(request, timeout=timeout) as response:
            if response.status != 200:
                raise ValueError(f"update manifest HTTP status {response.status}")
            _validate_https_url(
                response.geturl(),
                allowed_hosts=_ALLOWED_MANIFEST_HOSTS,
                label="final update manifest",
            )
            raw = response.read(65537)
    except (OSError, urllib.error.URLError) as exc:
        raise RuntimeError("update manifest could not be retrieved") from exc
    if len(raw) > 65536:
        raise ValueError("update manifest exceeds 64 KiB")
    try:
        manifest = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("update manifest is not valid UTF-8 JSON") from exc
    return verify_release_manifest(
        manifest,
        current_version=current_version,
        public_key_b64=public_key_b64,
        expected_channel=expected_channel,
    )


def download_verified_artifact(
    decision: UpdateDecision,
    destination_dir: str | Path,
    *,
    timeout: float = 30.0,
    max_bytes: int = 512 * 1024 * 1024,
) -> Path:
    """Download a signed-manifest-approved artifact to a verified staging file.

    This function never launches an installer or replaces the running application.
    The caller must obtain explicit owner approval before any installation handoff.
    """
    if (
        not isinstance(decision, UpdateDecision)
        or not decision.update_available
        or decision.status != "UPDATE_AVAILABLE"
        or not decision.artifact_url
        or not isinstance(decision.artifact_sha256, str)
        or not re.fullmatch(r"[0-9a-f]{64}", decision.artifact_sha256)
    ):
        raise ValueError("no_verified_update_artifact_available")
    url = _validate_https_url(
        decision.artifact_url,
        allowed_hosts=_ALLOWED_ARTIFACT_HOSTS,
        label="artifact",
    )
    parsed = urlsplit(url)
    filename = Path(unquote(parsed.path)).name
    if not filename or filename in {".", ".."} or not re.fullmatch(r"[A-Za-z0-9._-]{1,160}", filename):
        raise ValueError("update_artifact_filename_is_invalid")
    if not isinstance(max_bytes, int) or isinstance(max_bytes, bool) or max_bytes <= 0:
        raise ValueError("max_bytes_must_be_a_positive_integer")

    request = urllib.request.Request(
        url, headers={"User-Agent": "Meta-MGX-5-Updater", "Accept": "application/octet-stream"}
    )
    opener = urllib.request.build_opener(_AllowlistRedirectHandler(_ALLOWED_ARTIFACT_HOSTS))
    target_dir = Path(destination_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(prefix=".mgx-update-", suffix=".part", dir=target_dir)
    temporary_path = Path(temporary_name)
    digest = hashlib.sha256()
    total = 0
    try:
        with os.fdopen(fd, "wb") as output:
            with opener.open(request, timeout=timeout) as response:
                if response.status != 200:
                    raise ValueError(f"update artifact HTTP status {response.status}")
                _validate_https_url(
                    response.geturl(),
                    allowed_hosts=_ALLOWED_ARTIFACT_HOSTS,
                    label="final update artifact",
                )
                length = response.headers.get("Content-Length")
                if length is not None:
                    try:
                        declared = int(length)
                    except ValueError as exc:
                        raise ValueError("update artifact content length is invalid") from exc
                    if declared < 0 or declared > max_bytes:
                        raise ValueError("update artifact exceeds configured size limit")
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > max_bytes:
                        raise ValueError("update artifact exceeds configured size limit")
                    digest.update(chunk)
                    output.write(chunk)
            output.flush()
            os.fsync(output.fileno())
        if total <= 0:
            raise ValueError("update artifact is empty")
        if digest.hexdigest() != decision.artifact_sha256:
            raise ValueError("update artifact SHA-256 verification failed")
        final_path = target_dir / filename
        if final_path.exists():
            raise FileExistsError("verified update target already exists; refusing to overwrite")
        os.replace(temporary_path, final_path)
        return final_path
    except Exception:
        try:
            temporary_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise
