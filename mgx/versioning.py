"""MGX three-layer versioning and release manifest (offline, no execution authority).

Layers
------
1. MGX_VERSION          - SemVer 2.0.0 of the MGX release as a whole.
2. MGX_CONTRACT_VERSION - MGX <-> EA command contract version. It must equal
   CONTRACT_VERSION in mgx/ea_command_contract.py and the MGX_CONTRACT_VERSION
   define in mt5/Experts/MGX_Risk_Manager.mq5. The EA compares it by exact
   string equality, so compatibility here is exact equality as well (fail closed).
3. Release channel      - "demo-stable" or "canary".

MGX_EA_VERSION in the EA source must equal MGX_VERSION; a parity test enforces it.

A release manifest lists every artifact with its exact SHA-256 and byte size.
SHA-256 here is an unkeyed integrity checksum. It detects corruption,
truncation and partial copies; it is NOT authentication of the publisher.
Operators can pin the manifest itself out of band (see auto_updater).

Nothing in this module enables execution. scan_execution_locks is the shared
detector used by both manifest generation and the updater.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import functools
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
from typing import Any, Mapping, Sequence

MGX_VERSION = "1.0.0-demo.1"
MGX_CONTRACT_VERSION = "1.0"
CHANNEL_DEMO_STABLE = "demo-stable"
CHANNEL_CANARY = "canary"
SUPPORTED_CHANNELS = (CHANNEL_DEMO_STABLE, CHANNEL_CANARY)
DEFAULT_CHANNEL = CHANNEL_DEMO_STABLE

MANIFEST_SCHEMA_VERSION = 1
MANIFEST_FILENAME = "release_manifest.json"

# Artifacts shipped by default; mirrors the G2 operator source list.
DEFAULT_RELEASE_ARTIFACTS = (
    "mt5/Experts/MGX_Risk_Manager.mq5",
    "mt5/Experts/MGX_TITAN_FX_Collector.mq5",
    "mt5/Experts/MGX_OHLC_ClosedBar_Exporter.mq5",
    "mt5/Include/MGX_Order_Lifecycle.mqh",
    "mt5/Scripts/MGX_Initialize_Risk_State.mq5",
    "mt5/Scripts/MGX_Reset_Drawdown_Lock.mq5",
)

SAFETY_LOCK_KEYS = (
    "execution_build_enabled",
    "start_enabled",
    "allow_new_entries",
    "hedging_only_init_failed",
)
# Required value of each safety lock flag in any releasable manifest.
SAFE_LOCK_VALUES: Mapping[str, bool] = {
    "execution_build_enabled": False,
    "start_enabled": False,
    "allow_new_entries": False,
    "hedging_only_init_failed": True,
}

_ID = r"(?:0|[1-9]\d*|\d*[A-Za-z-][0-9A-Za-z-]*)"
_SEMVER_RE = re.compile(
    r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
    r"(?:-(" + _ID + r"(?:\." + _ID + r")*))?"
    r"(?:\+([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?$"
)
_CONTRACT_RE = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_GIT_SHA_RE = re.compile(r"^[0-9a-f]{40}$")
_UTC_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


class VersioningError(ValueError):
    """Raised for malformed versions, manifests or artifact paths."""


@functools.total_ordering
@dataclass(frozen=True, eq=False)
class SemVer:
    """Strict SemVer 2.0.0 value. Build metadata is kept but ignored in ordering."""

    major: int
    minor: int
    patch: int
    prerelease: tuple[str, ...] = ()
    build: tuple[str, ...] = ()

    @classmethod
    def parse(cls, text: str) -> "SemVer":
        if not isinstance(text, str):
            raise VersioningError("version must be a string")
        match = _SEMVER_RE.match(text)
        if match is None:
            raise VersioningError(f"not a strict SemVer 2.0.0 version: {text!r}")
        major, minor, patch, pre, build = match.groups()
        return cls(int(major), int(minor), int(patch),
                   tuple(pre.split(".")) if pre else (),
                   tuple(build.split(".")) if build else ())

    def _key(self) -> tuple[Any, ...]:
        # A release (no prerelease) outranks any prerelease of the same triple.
        # Numeric identifiers rank below alphanumeric ones; shorter prefix ranks lower.
        if not self.prerelease:
            pre: tuple[Any, ...] = ((1,),)
        else:
            pre = ((0, tuple((0, int(p), "") if p.isdigit() else (1, 0, p)
                             for p in self.prerelease)),)
        return (self.major, self.minor, self.patch) + pre

    def _cmp(self, other: "SemVer") -> int:
        a, b = self._key(), other._key()
        return (a > b) - (a < b)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, SemVer) and self._cmp(other) == 0

    def __lt__(self, other: "SemVer") -> bool:
        if not isinstance(other, SemVer):
            return NotImplemented
        return self._cmp(other) < 0

    def __hash__(self) -> int:
        return hash(self._key())

    def __str__(self) -> str:
        out = f"{self.major}.{self.minor}.{self.patch}"
        if self.prerelease:
            out += "-" + ".".join(self.prerelease)
        if self.build:
            out += "+" + ".".join(self.build)
        return out


def parse_semver(text: str) -> SemVer:
    return SemVer.parse(text)


def compare_semver(left: str, right: str) -> int:
    """Return -1, 0 or 1 by SemVer precedence."""
    return SemVer.parse(left)._cmp(SemVer.parse(right))


def is_valid_contract_version(text: object) -> bool:
    return isinstance(text, str) and _CONTRACT_RE.match(text) is not None


def contracts_compatible(running: str, candidate: str) -> bool:
    """Exact equality: the EA rejects any command whose version string differs."""
    return (is_valid_contract_version(running) and is_valid_contract_version(candidate)
            and running == candidate)


def is_supported_channel(channel: object) -> bool:
    return isinstance(channel, str) and channel in SUPPORTED_CHANNELS


# --------------------------------------------------------------------------
# Execution-lock scanner
# --------------------------------------------------------------------------
_MQL_SOURCE_SUFFIXES = (".mq5", ".mqh")
_CONFIG_SUFFIXES = (".toml", ".json", ".ini", ".set", ".cfg", ".conf", ".yaml", ".yml", ".env")
_LOCK_CONFIG_KEYS = (
    "InpStartEnabled",
    "InpAllowNewEntries",
    "MGX_EXECUTION_BUILD_ENABLED",
    "execution_build_enabled",
    "start_enabled",
    "allow_new_entries",
    "execution_enabled",
    "execution_authority",
    "execution_path_enabled",
)
_TRUTHY = r"(?:true|1|yes|on|enabled)"
_HEDGING_GUARD_RE = re.compile(
    r"if\s*\(\s*[A-Za-z_]\w*\s*!=\s*ACCOUNT_MARGIN_MODE_RETAIL_HEDGING\s*\)"
    r"\s*\{[^{}]*?return\s*\(\s*INIT_FAILED\s*\)\s*;[^{}]*\}",
    re.S,
)

LOCK_EXECUTION_BUILD = "MGX_EXECUTION_BUILD_ENABLED"
LOCK_START = "InpStartEnabled"
LOCK_ENTRIES = "InpAllowNewEntries"
LOCK_HEDGING = "ACCOUNT_MARGIN_MODE_RETAIL_HEDGING"


def _strip_mql_comments(text: str) -> str:
    """Remove comments (keeping string literals) so a commented-out guard cannot count."""
    out: list[str] = []
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if ch == "/" and nxt == "/":
            while i < n and text[i] != "\n":
                i += 1
        elif ch == "/" and nxt == "*":
            i += 2
            while i + 1 < n and not (text[i] == "*" and text[i + 1] == "/"):
                i += 1
            i += 2
            out.append(" ")
        elif ch == '"':
            out.append(ch)
            i += 1
            while i < n:
                out.append(text[i])
                if text[i] == "\\" and i + 1 < n:
                    out.append(text[i + 1])
                    i += 2
                    continue
                if text[i] == '"':
                    i += 1
                    break
                i += 1
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def scan_mql_locks(text: str) -> list[str]:
    """Return violations found in MQL5 source (empty list means locks intact)."""
    code = _strip_mql_comments(text)
    violations: list[str] = []
    defines = re.findall(
        r"^[ \t]*#[ \t]*define[ \t]+MGX_EXECUTION_BUILD_ENABLED\b[ \t]*([^\r\n]*)", code, re.M)
    for value in defines:
        if value.strip() != "false":
            violations.append(f"{LOCK_EXECUTION_BUILD} defined as {value.strip()!r}, must be false")
    if len(defines) > 1:
        violations.append(f"{LOCK_EXECUTION_BUILD} defined more than once")
    if re.search(r"^[ \t]*#[ \t]*undef[ \t]+MGX_EXECUTION_BUILD_ENABLED\b", code, re.M):
        violations.append(f"{LOCK_EXECUTION_BUILD} is #undef'd")
    for name in (LOCK_START, LOCK_ENTRIES):
        for match in re.finditer(r"\binput\s+bool\s+" + name + r"\s*=\s*([^;]*);", code):
            if match.group(1).strip() != "false":
                violations.append(f"{name} input default is {match.group(1).strip()!r}, must be false")
    # The EA (the file that owns the execution define) must keep the hedging-only guard.
    if defines and not _HEDGING_GUARD_RE.search(code):
        violations.append(f"{LOCK_HEDGING} guard returning INIT_FAILED is missing")
    return violations


def scan_config_locks(text: str) -> list[str]:
    violations: list[str] = []
    for key in _LOCK_CONFIG_KEYS:
        pattern = (r"(?im)^[ \t]*[\"']?" + re.escape(key) + r"[\"']?[ \t]*[:=][ \t]*[\"']?"
                   + _TRUTHY + r"\b")
        if re.search(pattern, text):
            violations.append(f"{key} is set to a true value in config")
    return violations


def scan_execution_locks(relative_path: str, data: bytes) -> list[str]:
    """Lock violations for one artifact; other file types are not scanned."""
    suffix = PurePosixPath(relative_path).suffix.lower()
    if suffix not in _MQL_SOURCE_SUFFIXES + _CONFIG_SUFFIXES:
        return []
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = data.decode("utf-16")
        except UnicodeError:
            return [f"{relative_path}: cannot decode to scan execution locks"]
    found = scan_mql_locks(text) if suffix in _MQL_SOURCE_SUFFIXES else scan_config_locks(text)
    return [f"{relative_path}: {item}" for item in found]


def declared_define(data: bytes, name: str) -> str | None:
    """Value of a string define such as: #define NAME "value" (comments ignored)."""
    try:
        code = _strip_mql_comments(data.decode("utf-8-sig"))
    except UnicodeDecodeError:
        return None
    match = re.search(r"^[ \t]*#[ \t]*define[ \t]+" + re.escape(name) + r'[ \t]+"([^"]*)"',
                      code, re.M)
    return match.group(1) if match else None


def safety_locks_for(artifacts: Mapping[str, bytes]) -> dict[str, bool]:
    """Compute the honest lock flags from artifact bytes (never hard-coded)."""
    locks = dict(SAFE_LOCK_VALUES)
    for path, data in artifacts.items():
        for violation in scan_execution_locks(path, data):
            if LOCK_EXECUTION_BUILD in violation or "execution_build_enabled" in violation \
                    or "execution_enabled" in violation or "execution_authority" in violation \
                    or "execution_path_enabled" in violation:
                locks["execution_build_enabled"] = True
            if LOCK_START in violation or "start_enabled" in violation:
                locks["start_enabled"] = True
            if LOCK_ENTRIES in violation or "allow_new_entries" in violation:
                locks["allow_new_entries"] = True
            if LOCK_HEDGING in violation:
                locks["hedging_only_init_failed"] = False
    return locks


# --------------------------------------------------------------------------
# Release manifest
# --------------------------------------------------------------------------
def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def safe_relative_path(path: object) -> str:
    """Validate an artifact path: relative, POSIX, no traversal, no oddities."""
    if not isinstance(path, str) or not path or "\\" in path or "\x00" in path:
        raise VersioningError(f"unsafe artifact path: {path!r}")
    if path.startswith("/") or re.match(r"^[A-Za-z]:", path):
        raise VersioningError(f"artifact path must be relative: {path!r}")
    if any(part in ("", ".", "..") for part in path.split("/")):
        raise VersioningError(f"artifact path has empty/dot segments: {path!r}")
    if path == MANIFEST_FILENAME:
        raise VersioningError("the manifest cannot list itself as an artifact")
    return path


def resolve_inside(root: Path, relative: str) -> Path:
    """Join relative under root, refusing escapes and symlinks."""
    safe_relative_path(relative)
    root = root.resolve()
    current = root
    for part in relative.split("/"):
        current = current / part
        if current.is_symlink():
            raise VersioningError(f"symlink in artifact path: {relative!r}")
    resolved = current.resolve()
    if root not in resolved.parents:
        raise VersioningError(f"artifact path escapes root: {relative!r}")
    return resolved


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def build_manifest(
    root: str | Path,
    artifact_paths: Sequence[str],
    *,
    git_commit: str,
    version: str = MGX_VERSION,
    contract_version: str = MGX_CONTRACT_VERSION,
    channel: str = DEFAULT_CHANNEL,
    created_at_utc: str | None = None,
) -> dict[str, Any]:
    """Hash artifact_paths under root into a manifest dict.

    Safety lock flags are computed from the artifact bytes, so a manifest never
    claims locks that the files do not have.
    """
    SemVer.parse(version)
    if not is_valid_contract_version(contract_version):
        raise VersioningError(f"invalid contract version: {contract_version!r}")
    if not is_supported_channel(channel):
        raise VersioningError(f"unsupported channel: {channel!r}")
    if not _GIT_SHA_RE.match(git_commit or ""):
        raise VersioningError("git_commit must be a 40-character lowercase hex SHA")
    if not artifact_paths:
        raise VersioningError("at least one artifact is required")
    if len(set(artifact_paths)) != len(artifact_paths):
        raise VersioningError("duplicate artifact paths")
    root_path = Path(root)
    contents: dict[str, bytes] = {}
    for rel in sorted(artifact_paths):
        target = resolve_inside(root_path, rel)
        if not target.is_file():
            raise VersioningError(f"artifact not found: {rel}")
        contents[rel] = target.read_bytes()
    manifest = {
        "schema_version": MANIFEST_SCHEMA_VERSION,
        "version": version,
        "contract_version": contract_version,
        "channel": channel,
        "git_commit": git_commit,
        "created_at_utc": created_at_utc or utc_now_iso(),
        "artifacts": {rel: {"sha256": sha256_hex(data), "size": len(data)}
                      for rel, data in contents.items()},
        "safety_locks": safety_locks_for(contents),
    }
    validate_manifest_structure(manifest)
    return manifest


def validate_manifest_structure(manifest: Any) -> None:
    """Raise VersioningError unless manifest is a well-formed release manifest."""
    if not isinstance(manifest, dict):
        raise VersioningError("manifest must be a JSON object")
    expected = {"schema_version", "version", "contract_version", "channel", "git_commit",
                "created_at_utc", "artifacts", "safety_locks"}
    if set(manifest) != expected:
        raise VersioningError(f"manifest keys must be exactly {sorted(expected)}")
    if manifest["schema_version"] != MANIFEST_SCHEMA_VERSION or \
            isinstance(manifest["schema_version"], bool):
        raise VersioningError("unsupported manifest schema_version")
    SemVer.parse(manifest["version"])
    if not is_valid_contract_version(manifest["contract_version"]):
        raise VersioningError("invalid contract_version")
    if not isinstance(manifest["channel"], str) or not manifest["channel"]:
        raise VersioningError("invalid channel")
    if not isinstance(manifest["git_commit"], str) or not _GIT_SHA_RE.match(manifest["git_commit"]):
        raise VersioningError("git_commit must be 40 lowercase hex characters")
    if not isinstance(manifest["created_at_utc"], str) or not _UTC_RE.match(manifest["created_at_utc"]):
        raise VersioningError("created_at_utc must look like 2026-12-13T10:00:00Z")
    artifacts = manifest["artifacts"]
    if not isinstance(artifacts, dict) or not artifacts:
        raise VersioningError("artifacts must be a non-empty object")
    for rel, entry in artifacts.items():
        safe_relative_path(rel)
        if not isinstance(entry, dict) or set(entry) != {"sha256", "size"}:
            raise VersioningError(f"artifact entry for {rel!r} must have exactly sha256 and size")
        if not isinstance(entry["sha256"], str) or not _SHA256_RE.match(entry["sha256"]):
            raise VersioningError(f"bad sha256 for {rel!r}")
        if not isinstance(entry["size"], int) or isinstance(entry["size"], bool) or entry["size"] < 0:
            raise VersioningError(f"bad size for {rel!r}")
    locks = manifest["safety_locks"]
    if not isinstance(locks, dict) or set(locks) != set(SAFETY_LOCK_KEYS) or \
            any(not isinstance(v, bool) for v in locks.values()):
        raise VersioningError(f"safety_locks must be booleans for exactly {list(SAFETY_LOCK_KEYS)}")


def manifest_locks_intact(manifest: Mapping[str, Any]) -> bool:
    locks = manifest.get("safety_locks", {})
    return all(locks.get(key) is value for key, value in SAFE_LOCK_VALUES.items())


def canonical_manifest_bytes(manifest: Mapping[str, Any]) -> bytes:
    return (json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=True) + "\n").encode("utf-8")


def verify_artifacts(manifest: Mapping[str, Any], root: str | Path) -> list[str]:
    """Compare artifacts on disk with the manifest. Empty list means all verified."""
    problems: list[str] = []
    root_path = Path(root)
    for rel, entry in sorted(manifest["artifacts"].items()):
        try:
            path = resolve_inside(root_path, rel)
        except VersioningError as exc:
            problems.append(str(exc))
            continue
        if not path.is_file():
            problems.append(f"missing artifact: {rel}")
            continue
        data = path.read_bytes()
        if len(data) != entry["size"]:
            problems.append(f"size mismatch: {rel} expected {entry['size']} got {len(data)}")
        if sha256_hex(data) != entry["sha256"]:
            problems.append(f"sha256 mismatch: {rel}")
    return problems


def parse_manifest_bytes(raw: bytes) -> dict[str, Any]:
    try:
        manifest = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise VersioningError(f"manifest is not valid JSON: {exc}") from exc
    validate_manifest_structure(manifest)
    return manifest


def load_manifest(path: str | Path) -> dict[str, Any]:
    return parse_manifest_bytes(Path(path).read_bytes())


def write_manifest(manifest: Mapping[str, Any], path: str | Path) -> str:
    """Write the manifest and return the SHA-256 of the exact bytes written."""
    validate_manifest_structure(dict(manifest))
    data = canonical_manifest_bytes(manifest)
    Path(path).write_bytes(data)
    return sha256_hex(data)
