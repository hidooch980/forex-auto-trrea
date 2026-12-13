"""MGX fail-closed safe auto-updater with atomic apply and rollback.

Offline and local only: it copies verified files between two directories. It
never talks to a network, MT5 or a broker, and it never enables execution.

Decision order (first failing rule wins; any doubt blocks):
  manifest invalid -> channel -> contract -> hashes -> execution locks ->
  version (UP_TO_DATE / BLOCKED_DOWNGRADE) -> open positions -> READY_TO_APPLY

Apply sequence:
  1. re-evaluate (never trust an earlier check);
  2. snapshot every file about to change into rollback/<version>_<timestamp>/
     with its own rollback_manifest.json;
  3. stage the verified bytes next to the target, then os.replace each file;
  4. write the installed release_manifest.json last;
  5. run the built-in integrity check plus an optional pluggable health check;
  6. on any failure or exception restore the snapshot and verify the restored bytes.

Honest limits: os.replace is atomic per file, not for the whole set; the
snapshot restore is what makes the set transactional. SHA-256 in the manifest
is integrity, not publisher authentication; pin the manifest hash out of band
with expected_manifest_sha256 when the candidate source is not trusted.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import uuid
from typing import Any, Callable, Mapping, Sequence

from mgx.versioning import (
    DEFAULT_CHANNEL,
    DEFAULT_RELEASE_ARTIFACTS,
    MANIFEST_FILENAME,
    MGX_CONTRACT_VERSION,
    MGX_VERSION,
    SemVer,
    VersioningError,
    build_manifest,
    canonical_manifest_bytes,
    compare_semver,
    contracts_compatible,
    declared_define,
    is_supported_channel,
    manifest_locks_intact,
    parse_manifest_bytes,
    resolve_inside,
    safe_relative_path,
    scan_execution_locks,
    sha256_hex,
    verify_artifacts,
    write_manifest,
)

ROLLBACK_DIRNAME = "rollback"
ROLLBACK_MANIFEST = "rollback_manifest.json"
ROLLBACK_SCHEMA_VERSION = 1
LOCK_FILENAME = ".mgx-update.lock"
STAGING_PREFIX = ".mgx-staging-"
_RESERVED_FIRST_SEGMENTS = (ROLLBACK_DIRNAME,)


class UpdaterError(RuntimeError):
    """Raised for operational failures (e.g. another update holds the lock)."""


class UpdateStatus(str, Enum):
    UP_TO_DATE = "UP_TO_DATE"
    BLOCKED_HASH_MISMATCH = "BLOCKED_HASH_MISMATCH"
    BLOCKED_CONTRACT_MISMATCH = "BLOCKED_CONTRACT_MISMATCH"
    BLOCKED_CHANNEL_MISMATCH = "BLOCKED_CHANNEL_MISMATCH"
    BLOCKED_DOWNGRADE = "BLOCKED_DOWNGRADE"
    BLOCKED_EXECUTION_LOCK_VIOLATION = "BLOCKED_EXECUTION_LOCK_VIOLATION"
    # Extra fail-closed code: unreadable/malformed manifest or reserved paths.
    BLOCKED_MANIFEST_INVALID = "BLOCKED_MANIFEST_INVALID"
    DEFERRED_OPEN_POSITION = "DEFERRED_OPEN_POSITION"
    READY_TO_APPLY = "READY_TO_APPLY"


class ApplyOutcome(str, Enum):
    APPLIED = "APPLIED"
    NOT_APPLIED = "NOT_APPLIED"
    ROLLED_BACK = "ROLLED_BACK"
    ROLLBACK_FAILED = "ROLLBACK_FAILED"


class RollbackOutcome(str, Enum):
    ROLLED_BACK = "ROLLED_BACK"
    BLOCKED_NO_SNAPSHOT = "BLOCKED_NO_SNAPSHOT"
    BLOCKED_SNAPSHOT_CORRUPT = "BLOCKED_SNAPSHOT_CORRUPT"
    BLOCKED_EXECUTION_LOCK_VIOLATION = "BLOCKED_EXECUTION_LOCK_VIOLATION"
    DEFERRED_OPEN_POSITION = "DEFERRED_OPEN_POSITION"
    ROLLBACK_FAILED = "ROLLBACK_FAILED"


@dataclass(frozen=True)
class PositionState:
    """Trading activity that must be zero before files are swapped.

    None means "unknown" and is treated as busy (fail closed).
    """

    open_positions: int | None
    active_orders: int | None
    pending_lifecycle_records: int | None

    @classmethod
    def idle(cls) -> "PositionState":
        return cls(0, 0, 0)

    @classmethod
    def unknown(cls) -> "PositionState":
        return cls(None, None, None)

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> "PositionState":
        def count(key: str) -> int | None:
            value = data.get(key)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                return None
            return value
        return cls(count("open_positions"), count("active_orders"),
                   count("pending_lifecycle_records"))

    def busy_reasons(self) -> list[str]:
        reasons = []
        for label, value in (("open positions", self.open_positions),
                             ("active orders", self.active_orders),
                             ("pending order-lifecycle records", self.pending_lifecycle_records)):
            if value is None:
                reasons.append(f"{label}: state unknown (fail closed)")
            elif value > 0:
                reasons.append(f"{label}: {value}")
        return reasons

    @property
    def is_idle(self) -> bool:
        return not self.busy_reasons()


def pending_lifecycle_records(journal_path: str | Path, *, account: str, server: str) -> int | None:
    """Count non-terminal intents in the Python order journal; None if unreadable."""
    from mgx.order_lifecycle import LifecycleError, OrderJournal
    path = Path(journal_path)
    if not path.exists():
        return 0
    try:
        journal = OrderJournal(path, account=account, server=server)
        return len(journal.unresolved_intents())
    except (LifecycleError, OSError, ValueError):
        return None


@dataclass(frozen=True)
class HealthResult:
    ok: bool
    detail: str = ""


HealthCheck = Callable[[Path, Mapping[str, Any]], "HealthResult | bool | None"]


@dataclass(frozen=True)
class UpdateDecision:
    status: UpdateStatus
    reasons: tuple[str, ...] = ()
    current_version: str | None = None
    target_version: str | None = None
    manifest_sha256: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {"status": self.status.value, "reasons": list(self.reasons),
                "current_version": self.current_version,
                "target_version": self.target_version,
                "manifest_sha256": self.manifest_sha256}


@dataclass(frozen=True)
class ApplyResult:
    outcome: ApplyOutcome
    decision: UpdateDecision
    snapshot: str | None = None
    reasons: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {"outcome": self.outcome.value, "decision": self.decision.to_dict(),
                "snapshot": self.snapshot, "reasons": list(self.reasons)}


@dataclass(frozen=True)
class RollbackResult:
    outcome: RollbackOutcome
    snapshot: str | None = None
    restored_version: str | None = None
    reasons: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {"outcome": self.outcome.value, "snapshot": self.snapshot,
                "restored_version": self.restored_version, "reasons": list(self.reasons)}


@dataclass
class _Verified:
    manifest: dict[str, Any]
    manifest_bytes: bytes
    contents: dict[str, bytes] = field(default_factory=dict)


# --------------------------------------------------------------------------
# File helpers
# --------------------------------------------------------------------------
def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".mgx-tmp-{uuid.uuid4().hex}"
    try:
        with open(tmp, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()


def _prune_empty_dirs(start: Path, stop: Path) -> None:
    current = start
    stop = stop.resolve()
    while current.resolve() != stop and stop in current.resolve().parents:
        try:
            current.rmdir()
        except OSError:
            return
        current = current.parent


def _utc_stamp(now: datetime) -> str:
    return now.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")


def _utc_iso(now: datetime) -> str:
    return now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class _UpdateLock:
    def __init__(self, target_root: Path):
        self.path = target_root / LOCK_FILENAME

    def __enter__(self) -> "_UpdateLock":
        try:
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError as exc:
            raise UpdaterError(
                f"another update/rollback holds {self.path}; remove it only after "
                "confirming no updater is running") from exc
        os.write(fd, f"pid={os.getpid()}\n".encode())
        os.close(fd)
        return self

    def __exit__(self, *exc_info: object) -> None:
        try:
            self.path.unlink()
        except FileNotFoundError:
            pass


# --------------------------------------------------------------------------
# Decision engine
# --------------------------------------------------------------------------
def installed_release(target_root: Path) -> tuple[str, str, bool]:
    """Return (version, channel, has_installed_manifest). Invalid manifest raises."""
    path = target_root / MANIFEST_FILENAME
    if path.is_file():
        manifest = parse_manifest_bytes(path.read_bytes())
        return manifest["version"], manifest["channel"], True
    return MGX_VERSION, DEFAULT_CHANNEL, False


def _blocked(status: UpdateStatus, reasons: Sequence[str], **kw: Any) -> tuple[UpdateDecision, None]:
    return UpdateDecision(status, tuple(reasons), **kw), None


def _evaluate(
    candidate_dir: str | Path,
    target_root: str | Path,
    position_state: PositionState | None,
    *,
    running_channel: str | None,
    current_version: str | None,
    running_contract_version: str,
    expected_manifest_sha256: str | None,
) -> tuple[UpdateDecision, _Verified | None]:
    candidate = Path(candidate_dir)
    target = Path(target_root)
    manifest_path = candidate / MANIFEST_FILENAME
    try:
        raw = manifest_path.read_bytes()
    except OSError as exc:
        return _blocked(UpdateStatus.BLOCKED_MANIFEST_INVALID,
                        [f"cannot read candidate manifest: {exc}"])
    digest = sha256_hex(raw)
    if expected_manifest_sha256 is not None and digest != expected_manifest_sha256.lower():
        return _blocked(UpdateStatus.BLOCKED_HASH_MISMATCH,
                        ["candidate manifest SHA-256 does not match the pinned value"],
                        manifest_sha256=digest)
    try:
        manifest = parse_manifest_bytes(raw)
    except VersioningError as exc:
        return _blocked(UpdateStatus.BLOCKED_MANIFEST_INVALID, [str(exc)], manifest_sha256=digest)
    for rel in manifest["artifacts"]:
        first = rel.split("/", 1)[0]
        if first in _RESERVED_FIRST_SEGMENTS or first.startswith(".mgx-"):
            return _blocked(UpdateStatus.BLOCKED_MANIFEST_INVALID,
                            [f"artifact path uses a reserved location: {rel}"],
                            target_version=manifest["version"], manifest_sha256=digest)
    try:
        installed_version, installed_channel, _ = installed_release(target)
    except VersioningError as exc:
        return _blocked(UpdateStatus.BLOCKED_MANIFEST_INVALID,
                        [f"installed release manifest is invalid: {exc}"],
                        target_version=manifest["version"], manifest_sha256=digest)
    current = current_version if current_version is not None else installed_version
    channel = running_channel if running_channel is not None else installed_channel
    try:
        SemVer.parse(current)
    except VersioningError as exc:
        return _blocked(UpdateStatus.BLOCKED_MANIFEST_INVALID, [f"current version invalid: {exc}"],
                        target_version=manifest["version"], manifest_sha256=digest)
    target_version = manifest["version"]

    def decision(status: UpdateStatus, reasons: Sequence[str]) -> UpdateDecision:
        return UpdateDecision(status, tuple(reasons), current, target_version, digest)

    if not is_supported_channel(manifest["channel"]):
        return decision(UpdateStatus.BLOCKED_CHANNEL_MISMATCH,
                        [f"unsupported candidate channel {manifest['channel']!r}"]), None
    if not is_supported_channel(channel) or manifest["channel"] != channel:
        return decision(UpdateStatus.BLOCKED_CHANNEL_MISMATCH,
                        [f"candidate channel {manifest['channel']!r} != running channel {channel!r}"]), None
    if not contracts_compatible(running_contract_version, manifest["contract_version"]):
        return decision(UpdateStatus.BLOCKED_CONTRACT_MISMATCH,
                        [f"candidate contract {manifest['contract_version']!r} != running "
                         f"contract {running_contract_version!r}"]), None

    contents: dict[str, bytes] = {}
    problems: list[str] = []
    for rel, entry in sorted(manifest["artifacts"].items()):
        try:
            path = resolve_inside(candidate, rel)
            data = path.read_bytes()
        except (VersioningError, OSError) as exc:
            problems.append(f"missing or unsafe artifact {rel}: {exc}")
            continue
        if len(data) != entry["size"]:
            problems.append(f"size mismatch: {rel}")
        if sha256_hex(data) != entry["sha256"]:
            problems.append(f"sha256 mismatch: {rel}")
        contents[rel] = data
    if problems:
        return decision(UpdateStatus.BLOCKED_HASH_MISMATCH, problems), None

    for rel, data in contents.items():
        if not rel.endswith(".mq5"):
            continue
        declared_contract = declared_define(data, "MGX_CONTRACT_VERSION")
        if declared_contract is not None and declared_contract != manifest["contract_version"]:
            return decision(UpdateStatus.BLOCKED_CONTRACT_MISMATCH,
                            [f"{rel} declares contract {declared_contract!r}, manifest says "
                             f"{manifest['contract_version']!r}"]), None
        declared_version = declared_define(data, "MGX_EA_VERSION")
        if declared_version is not None and declared_version != target_version:
            return decision(UpdateStatus.BLOCKED_MANIFEST_INVALID,
                            [f"{rel} declares MGX_EA_VERSION {declared_version!r}, manifest says "
                             f"{target_version!r}"]), None

    violations: list[str] = []
    if not manifest_locks_intact(manifest):
        violations.append("manifest safety_locks are not all in the required safe state")
    for rel, data in contents.items():
        violations.extend(scan_execution_locks(rel, data))
    if violations:
        return decision(UpdateStatus.BLOCKED_EXECUTION_LOCK_VIOLATION, violations), None

    order = compare_semver(target_version, current)
    if order == 0:
        return decision(UpdateStatus.UP_TO_DATE, [f"already at {current}"]), None
    if order < 0:
        return decision(UpdateStatus.BLOCKED_DOWNGRADE,
                        [f"target {target_version} is older than current {current}; "
                         "use the explicit rollback command"]), None

    state = position_state if position_state is not None else PositionState.unknown()
    busy = state.busy_reasons()
    if busy:
        return decision(UpdateStatus.DEFERRED_OPEN_POSITION, busy), None

    return decision(UpdateStatus.READY_TO_APPLY, ["all checks passed"]), \
        _Verified(manifest, raw, contents)


def check_update(
    candidate_dir: str | Path,
    target_root: str | Path,
    position_state: PositionState | None,
    *,
    running_channel: str | None = None,
    current_version: str | None = None,
    running_contract_version: str = MGX_CONTRACT_VERSION,
    expected_manifest_sha256: str | None = None,
) -> UpdateDecision:
    """Decide whether the candidate release may be applied. Never modifies files."""
    return _evaluate(candidate_dir, target_root, position_state,
                     running_channel=running_channel, current_version=current_version,
                     running_contract_version=running_contract_version,
                     expected_manifest_sha256=expected_manifest_sha256)[0]


# --------------------------------------------------------------------------
# Snapshot / restore
# --------------------------------------------------------------------------
def _safe_name(version: str) -> str:
    return re.sub(r"[^0-9A-Za-z.+-]", "-", version)


def _write_snapshot(
    snapshot_dir: Path, target: Path, rels: Sequence[str], *, previous_version: str,
    previous_channel: str, new_version: str, created: datetime,
) -> None:
    tmp = snapshot_dir.parent / f".mgx-tmp-{snapshot_dir.name}"
    if tmp.exists() or snapshot_dir.exists():
        raise UpdaterError(f"snapshot already exists: {snapshot_dir.name}")
    (tmp / "files").mkdir(parents=True)
    entries: dict[str, dict[str, Any]] = {}
    for rel in rels:
        path = resolve_inside(target, rel)
        if path.is_file():
            data = path.read_bytes()
            _atomic_write(tmp / "files" / rel, data)
            entries[rel] = {"existed": True, "sha256": sha256_hex(data), "size": len(data)}
        else:
            entries[rel] = {"existed": False}
    installed = target / MANIFEST_FILENAME
    installed_entry: dict[str, Any] | None = None
    if installed.is_file():
        data = installed.read_bytes()
        _atomic_write(tmp / "installed_release_manifest.json", data)
        installed_entry = {"sha256": sha256_hex(data), "size": len(data)}
    meta = {
        "schema_version": ROLLBACK_SCHEMA_VERSION,
        "snapshot_name": snapshot_dir.name,
        "created_at_utc": _utc_iso(created),
        "previous_version": previous_version,
        "previous_channel": previous_channel,
        "new_version": new_version,
        "entries": entries,
        "installed_manifest": installed_entry,
    }
    _atomic_write(tmp / ROLLBACK_MANIFEST,
                  (json.dumps(meta, indent=2, sort_keys=True) + "\n").encode())
    problems = _verify_snapshot(tmp)[1]
    if problems:
        shutil.rmtree(tmp, ignore_errors=True)
        raise UpdaterError("snapshot failed self-verification: " + "; ".join(problems))
    os.replace(tmp, snapshot_dir)


def _verify_snapshot(snapshot_dir: Path) -> tuple[dict[str, Any] | None, list[str]]:
    """Load a snapshot manifest and re-hash its files. Returns (meta, problems)."""
    try:
        meta = json.loads((snapshot_dir / ROLLBACK_MANIFEST).read_bytes().decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return None, [f"cannot read {ROLLBACK_MANIFEST}: {exc}"]
    problems: list[str] = []
    try:
        if meta["schema_version"] != ROLLBACK_SCHEMA_VERSION:
            problems.append("unsupported rollback schema_version")
        SemVer.parse(meta["previous_version"])
        for rel, entry in meta["entries"].items():
            safe_relative_path(rel)
            if entry["existed"]:
                data = (snapshot_dir / "files" / rel).read_bytes()
                if sha256_hex(data) != entry["sha256"] or len(data) != entry["size"]:
                    problems.append(f"snapshot file corrupt: {rel}")
        entry = meta["installed_manifest"]
        if entry is not None:
            data = (snapshot_dir / "installed_release_manifest.json").read_bytes()
            if sha256_hex(data) != entry["sha256"]:
                problems.append("snapshot installed manifest corrupt")
    except (KeyError, TypeError, VersioningError, OSError) as exc:
        problems.append(f"snapshot manifest malformed or file missing: {exc}")
    return meta, problems


def _restore_snapshot(snapshot_dir: Path, meta: Mapping[str, Any], target: Path) -> list[str]:
    """Put every recorded file back byte-for-byte, then verify. Returns problems."""
    problems: list[str] = []
    try:
        for rel, entry in meta["entries"].items():
            path = resolve_inside(target, rel)
            if entry["existed"]:
                _atomic_write(path, (snapshot_dir / "files" / rel).read_bytes())
            elif path.exists():
                path.unlink()
                _prune_empty_dirs(path.parent, target)
        installed = target / MANIFEST_FILENAME
        if meta["installed_manifest"] is not None:
            _atomic_write(installed, (snapshot_dir / "installed_release_manifest.json").read_bytes())
        elif installed.exists():
            installed.unlink()
    except (OSError, VersioningError, KeyError) as exc:
        problems.append(f"restore error: {exc}")
    for rel, entry in meta["entries"].items():
        try:
            path = resolve_inside(target, rel)
        except VersioningError as exc:
            problems.append(str(exc))
            continue
        if entry["existed"]:
            if not path.is_file() or sha256_hex(path.read_bytes()) != entry["sha256"]:
                problems.append(f"restored file differs from snapshot: {rel}")
        elif path.exists():
            problems.append(f"file that did not exist before is still present: {rel}")
    return problems


# --------------------------------------------------------------------------
# Apply
# --------------------------------------------------------------------------
def _builtin_health(target: Path, manifest: Mapping[str, Any]) -> list[str]:
    problems = verify_artifacts(manifest, target)
    for rel in manifest["artifacts"]:
        try:
            problems.extend(scan_execution_locks(rel, resolve_inside(target, rel).read_bytes()))
        except (OSError, VersioningError) as exc:
            problems.append(f"cannot re-read {rel}: {exc}")
    try:
        installed = parse_manifest_bytes((target / MANIFEST_FILENAME).read_bytes())
        if installed != manifest:
            problems.append("installed release manifest differs from the applied manifest")
    except (OSError, VersioningError) as exc:
        problems.append(f"installed release manifest unreadable: {exc}")
    return problems


def _run_health(check: HealthCheck | None, target: Path, manifest: Mapping[str, Any]) -> list[str]:
    problems = _builtin_health(target, manifest)
    if check is not None:
        try:
            result = check(target, manifest)
        except Exception as exc:  # noqa: BLE001 - a crashing check must fail closed
            problems.append(f"health check raised {type(exc).__name__}: {exc}")
        else:
            if isinstance(result, HealthResult):
                if not result.ok:
                    problems.append(f"health check failed: {result.detail or 'no detail'}")
            elif result is not True:
                problems.append("health check did not return success")
    return problems


def apply_update(
    candidate_dir: str | Path,
    target_root: str | Path,
    position_state: PositionState | None,
    *,
    rollback_root: str | Path | None = None,
    health_check: HealthCheck | None = None,
    running_channel: str | None = None,
    current_version: str | None = None,
    running_contract_version: str = MGX_CONTRACT_VERSION,
    expected_manifest_sha256: str | None = None,
    now: datetime | None = None,
) -> ApplyResult:
    """Apply a verified candidate atomically, rolling back automatically on failure."""
    target = Path(target_root)
    rollback_dir = Path(rollback_root) if rollback_root is not None else target / ROLLBACK_DIRNAME
    with _UpdateLock(target):
        decision, verified = _evaluate(
            candidate_dir, target, position_state, running_channel=running_channel,
            current_version=current_version, running_contract_version=running_contract_version,
            expected_manifest_sha256=expected_manifest_sha256)
        if decision.status is not UpdateStatus.READY_TO_APPLY or verified is None:
            return ApplyResult(ApplyOutcome.NOT_APPLIED, decision, None, decision.reasons)

        moment = now or datetime.now(timezone.utc)
        manifest = verified.manifest
        previous_version = decision.current_version or MGX_VERSION
        _, previous_channel, _ = installed_release(target)
        snapshot_dir = rollback_dir / f"{_safe_name(previous_version)}_{_utc_stamp(moment)}"
        rollback_dir.mkdir(parents=True, exist_ok=True)
        rels = sorted(manifest["artifacts"])
        _write_snapshot(snapshot_dir, target, rels, previous_version=previous_version,
                        previous_channel=previous_channel, new_version=manifest["version"],
                        created=moment)
        meta, snap_problems = _verify_snapshot(snapshot_dir)
        if meta is None or snap_problems:
            raise UpdaterError("snapshot verification failed: " + "; ".join(snap_problems))

        staging = target / f"{STAGING_PREFIX}{_utc_stamp(moment)}"
        failure: list[str] = []
        try:
            for rel in rels:
                data = verified.contents[rel]
                if sha256_hex(data) != manifest["artifacts"][rel]["sha256"]:
                    raise UpdaterError(f"staged bytes changed after verification: {rel}")
                _atomic_write(staging / rel, data)
            for rel in rels:
                destination = resolve_inside(target, rel)
                destination.parent.mkdir(parents=True, exist_ok=True)
                os.replace(staging / rel, destination)
            _atomic_write(target / MANIFEST_FILENAME, canonical_manifest_bytes(manifest))
            failure = _run_health(health_check, target, manifest)
        except Exception as exc:  # noqa: BLE001 - every failure path must roll back
            failure = [f"apply raised {type(exc).__name__}: {exc}"]
        finally:
            shutil.rmtree(staging, ignore_errors=True)

        if not failure:
            return ApplyResult(ApplyOutcome.APPLIED, decision, snapshot_dir.name,
                               (f"applied {manifest['version']}",))
        restore_problems = _restore_snapshot(snapshot_dir, meta, target)
        if restore_problems:
            return ApplyResult(ApplyOutcome.ROLLBACK_FAILED, decision, snapshot_dir.name,
                               tuple(failure + restore_problems))
        return ApplyResult(ApplyOutcome.ROLLED_BACK, decision, snapshot_dir.name, tuple(failure))


# --------------------------------------------------------------------------
# Explicit rollback
# --------------------------------------------------------------------------
def list_snapshots(rollback_dir: str | Path) -> list[str]:
    """Snapshot directory names, oldest first (sorted by the timestamp suffix)."""
    root = Path(rollback_dir)
    if not root.is_dir():
        return []
    names = [p.name for p in root.iterdir()
             if p.is_dir() and not p.name.startswith(".") and "_" in p.name]
    return sorted(names, key=lambda n: (n.rsplit("_", 1)[1], n))


def rollback(
    target_root: str | Path,
    position_state: PositionState | None,
    *,
    rollback_root: str | Path | None = None,
    snapshot_name: str | None = None,
    allow_open_positions: bool = False,
) -> RollbackResult:
    """Restore the latest (or named) snapshot. Verifies the snapshot before touching files."""
    target = Path(target_root)
    rollback_dir = Path(rollback_root) if rollback_root is not None else target / ROLLBACK_DIRNAME
    names = list_snapshots(rollback_dir)
    if snapshot_name is not None:
        if snapshot_name not in names:
            return RollbackResult(RollbackOutcome.BLOCKED_NO_SNAPSHOT, snapshot_name,
                                  reasons=(f"snapshot not found: {snapshot_name}",))
        chosen = snapshot_name
    elif names:
        chosen = names[-1]
    else:
        return RollbackResult(RollbackOutcome.BLOCKED_NO_SNAPSHOT,
                              reasons=("no rollback snapshot exists",))
    snapshot_dir = rollback_dir / chosen
    meta, problems = _verify_snapshot(snapshot_dir)
    if meta is None or problems:
        return RollbackResult(RollbackOutcome.BLOCKED_SNAPSHOT_CORRUPT, chosen,
                              reasons=tuple(problems))
    violations: list[str] = []
    for rel, entry in meta["entries"].items():
        if entry["existed"]:
            violations.extend(scan_execution_locks(rel, (snapshot_dir / "files" / rel).read_bytes()))
    if violations:
        return RollbackResult(RollbackOutcome.BLOCKED_EXECUTION_LOCK_VIOLATION, chosen,
                              meta["previous_version"], tuple(violations))
    if not allow_open_positions:
        state = position_state if position_state is not None else PositionState.unknown()
        busy = state.busy_reasons()
        if busy:
            return RollbackResult(RollbackOutcome.DEFERRED_OPEN_POSITION, chosen,
                                  meta["previous_version"], tuple(busy))
    with _UpdateLock(target):
        restore_problems = _restore_snapshot(snapshot_dir, meta, target)
    if restore_problems:
        return RollbackResult(RollbackOutcome.ROLLBACK_FAILED, chosen, meta["previous_version"],
                              tuple(restore_problems))
    return RollbackResult(RollbackOutcome.ROLLED_BACK, chosen, meta["previous_version"],
                          (f"restored {meta['previous_version']} from {chosen}",))


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------
EXIT_OK = 0
EXIT_BLOCKED = 2
EXIT_DEFERRED = 3
EXIT_ROLLED_BACK = 4
EXIT_ROLLBACK_FAILED = 5


def _load_position_state(args: argparse.Namespace) -> PositionState:
    if args.position_state is None:
        return PositionState.unknown()
    try:
        data = json.loads(Path(args.position_state).read_text(encoding="utf-8"))
        state = PositionState.from_mapping(data if isinstance(data, dict) else {})
    except (OSError, ValueError):
        return PositionState.unknown()
    if args.lifecycle_journal:
        if not args.account or not args.server:
            return PositionState.unknown()
        journal_count = pending_lifecycle_records(
            args.lifecycle_journal, account=args.account, server=args.server)
        if journal_count is None or state.pending_lifecycle_records is None:
            return PositionState(state.open_positions, state.active_orders, None)
        return PositionState(state.open_positions, state.active_orders,
                             max(journal_count, state.pending_lifecycle_records))
    return state


def _decision_exit(status: UpdateStatus) -> int:
    if status in (UpdateStatus.READY_TO_APPLY, UpdateStatus.UP_TO_DATE):
        return EXIT_OK
    if status is UpdateStatus.DEFERRED_OPEN_POSITION:
        return EXIT_DEFERRED
    return EXIT_BLOCKED


def _git_head(root: Path) -> str | None:
    try:
        out = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True,
                             text=True, check=True, timeout=30).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    return out if re.fullmatch(r"[0-9a-f]{40}", out) else None


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m mgx.auto_updater",
        description="MGX fail-closed safe auto-updater (offline; never enables execution).")
    sub = parser.add_subparsers(dest="command", required=True)

    def common(p: argparse.ArgumentParser, with_candidate: bool = True) -> None:
        if with_candidate:
            p.add_argument("--candidate", required=True, help="directory holding release_manifest.json and artifacts")
            p.add_argument("--channel", default=None, help="running channel (default: installed manifest or demo-stable)")
            p.add_argument("--current-version", default=None)
            p.add_argument("--expected-manifest-sha256", default=None,
                           help="pin the candidate manifest hash obtained out of band")
        p.add_argument("--target", required=True, help="installation root to update")
        p.add_argument("--position-state", default=None,
                       help="JSON with open_positions, active_orders, pending_lifecycle_records; missing = defer")
        p.add_argument("--lifecycle-journal", default=None)
        p.add_argument("--account", default=None)
        p.add_argument("--server", default=None)

    check = sub.add_parser("check", help="decide without changing files")
    common(check)
    apply_p = sub.add_parser("apply", help="snapshot, apply atomically, verify, auto-rollback")
    common(apply_p)
    apply_p.add_argument("--rollback-dir", default=None)
    rb = sub.add_parser("rollback", help="restore the latest (or named) snapshot")
    common(rb, with_candidate=False)
    rb.add_argument("--rollback-dir", default=None)
    rb.add_argument("--snapshot", default=None)
    rb.add_argument("--allow-open-positions", action="store_true",
                    help="operator override: roll back even while positions/orders are active")
    gen = sub.add_parser("generate-manifest", help="write release_manifest.json for a tree")
    gen.add_argument("--root", required=True)
    gen.add_argument("--artifact", action="append", default=None,
                     help="relative artifact path (repeatable; default: the G2 source set)")
    gen.add_argument("--version", default=MGX_VERSION)
    gen.add_argument("--contract-version", default=MGX_CONTRACT_VERSION)
    gen.add_argument("--channel", default=DEFAULT_CHANNEL)
    gen.add_argument("--git-commit", default=None)
    gen.add_argument("--output", default=None, help="default: <root>/release_manifest.json")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "generate-manifest":
            root = Path(args.root)
            commit = args.git_commit or _git_head(root)
            if commit is None:
                print(json.dumps({"error": "git commit unknown; pass --git-commit"}))
                return EXIT_BLOCKED
            manifest = build_manifest(root, args.artifact or list(DEFAULT_RELEASE_ARTIFACTS),
                                      git_commit=commit, version=args.version,
                                      contract_version=args.contract_version, channel=args.channel)
            if not manifest_locks_intact(manifest):
                print(json.dumps({"error": "execution locks are not intact; manifest not written",
                                  "safety_locks": manifest["safety_locks"]}))
                return EXIT_BLOCKED
            output = Path(args.output) if args.output else root / MANIFEST_FILENAME
            digest = write_manifest(manifest, output)
            print(json.dumps({"written": str(output), "manifest_sha256": digest,
                              "version": manifest["version"], "artifacts": len(manifest["artifacts"])}))
            return EXIT_OK
        state = _load_position_state(args)
        if args.command == "check":
            decision = check_update(args.candidate, args.target, state, running_channel=args.channel,
                                    current_version=args.current_version,
                                    expected_manifest_sha256=args.expected_manifest_sha256)
            print(json.dumps(decision.to_dict(), indent=2))
            return _decision_exit(decision.status)
        if args.command == "apply":
            result = apply_update(args.candidate, args.target, state, rollback_root=args.rollback_dir,
                                  running_channel=args.channel, current_version=args.current_version,
                                  expected_manifest_sha256=args.expected_manifest_sha256)
            print(json.dumps(result.to_dict(), indent=2))
            if result.outcome is ApplyOutcome.APPLIED:
                return EXIT_OK
            if result.outcome is ApplyOutcome.ROLLED_BACK:
                return EXIT_ROLLED_BACK
            if result.outcome is ApplyOutcome.ROLLBACK_FAILED:
                return EXIT_ROLLBACK_FAILED
            return _decision_exit(result.decision.status)
        outcome = rollback(args.target, state, rollback_root=args.rollback_dir,
                           snapshot_name=args.snapshot,
                           allow_open_positions=args.allow_open_positions)
        print(json.dumps(outcome.to_dict(), indent=2))
        if outcome.outcome is RollbackOutcome.ROLLED_BACK:
            return EXIT_OK
        if outcome.outcome is RollbackOutcome.DEFERRED_OPEN_POSITION:
            return EXIT_DEFERRED
        if outcome.outcome is RollbackOutcome.ROLLBACK_FAILED:
            return EXIT_ROLLBACK_FAILED
        return EXIT_BLOCKED
    except (UpdaterError, VersioningError) as exc:
        print(json.dumps({"error": str(exc)}))
        return EXIT_BLOCKED


if __name__ == "__main__":
    sys.exit(main())
