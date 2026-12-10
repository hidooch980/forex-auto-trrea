"""Signed-update metadata validation for Meta MGX 5."""
from __future__ import annotations
import base64, hashlib, json, re, urllib.error, urllib.request
from dataclasses import dataclass
from typing import Any
_VERSION = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-([0-9A-Za-z.-]+))?$")
_ALLOWED_ARTIFACT_HOSTS = {"github.com", "release-assets.githubusercontent.com"}
def _version(value: str):
    match = _VERSION.fullmatch(value) if isinstance(value, str) else None
    if not match: raise ValueError("version must use MAJOR.MINOR.PATCH[-prerelease]")
    return int(match.group(1)), int(match.group(2)), int(match.group(3)), match.group(4) or ""
def _canonical_payload(manifest: dict[str, Any]) -> bytes:
    signed = {key: value for key, value in manifest.items() if key != "signature"}
    return json.dumps(signed, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
@dataclass(frozen=True)
class UpdateDecision:
    current_version: str
    latest_version: str | None
    update_available: bool
    status: str
    artifact_url: str | None = None
    artifact_sha256: str | None = None
def verify_release_manifest(manifest: dict[str, Any], *, current_version: str, public_key_b64: str) -> UpdateDecision:
    required = {"schema_version","product","channel","version","minimum_version","artifact_url","artifact_sha256","signature"}
    if not isinstance(manifest, dict) or set(manifest) != required: raise ValueError("release manifest fields do not match supported schema")
    if manifest["schema_version"] != 1 or manifest["product"] != "Meta_MGX_5": raise ValueError("unsupported update manifest")
    if manifest["channel"] not in {"stable","preview"}: raise ValueError("unsupported release channel")
    current, latest, minimum = _version(current_version), _version(manifest["version"]), _version(manifest["minimum_version"])
    if latest <= current: return UpdateDecision(current_version, manifest["version"], False, "UP_TO_DATE")
    if current < minimum: return UpdateDecision(current_version, manifest["version"], False, "MANUAL_RECOVERY_REQUIRED")
    url = manifest["artifact_url"]
    if not isinstance(url,str) or not url.startswith("https://"): raise ValueError("artifact URL must use HTTPS")
    from urllib.parse import urlparse
    if urlparse(url).hostname not in _ALLOWED_ARTIFACT_HOSTS: raise ValueError("artifact host is not allow-listed")
    digest = manifest["artifact_sha256"]
    if not isinstance(digest,str) or not re.fullmatch(r"[0-9a-f]{64}",digest): raise ValueError("artifact SHA-256 is invalid")
    if not public_key_b64: raise ValueError("update verification key is not configured")
    try:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        key = Ed25519PublicKey.from_public_bytes(base64.b64decode(public_key_b64,validate=True))
        key.verify(base64.b64decode(manifest["signature"],validate=True),_canonical_payload(manifest))
    except Exception as exc: raise ValueError("release manifest signature verification failed") from exc
    return UpdateDecision(current_version,manifest["version"],True,"UPDATE_AVAILABLE",url,digest)
def fetch_update_manifest(manifest_url: str, *, current_version: str, public_key_b64: str, timeout: float = 8.0) -> UpdateDecision:
    if not manifest_url.startswith("https://"): raise ValueError("update manifest URL must use HTTPS")
    request=urllib.request.Request(manifest_url,headers={"Accept":"application/json","User-Agent":"Meta-MGX-5-Updater"})
    try:
        with urllib.request.urlopen(request,timeout=timeout) as response:
            if response.status != 200: raise ValueError(f"update manifest HTTP status {response.status}")
            raw=response.read(65537)
    except (OSError,urllib.error.URLError) as exc: raise RuntimeError("update manifest could not be retrieved") from exc
    if len(raw)>65536: raise ValueError("update manifest exceeds 64 KiB")
    try: manifest=json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError,json.JSONDecodeError) as exc: raise ValueError("update manifest is not valid UTF-8 JSON") from exc
    return verify_release_manifest(manifest,current_version=current_version,public_key_b64=public_key_b64)
