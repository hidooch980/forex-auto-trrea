"""Tests for mgx.versioning and mgx.auto_updater (offline; no MT5, no broker).

Written with the standard library unittest only, because the MGX Registry Tests
workflow runs 'python -m unittest discover -s mgx/tests -v' without pytest
installed. pytest still collects and runs these TestCase classes unchanged.
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

from mgx import auto_updater as au
from mgx import ea_command_contract
from mgx import versioning as v
from mgx.auto_updater import (
    ApplyOutcome,
    HealthResult,
    PositionState,
    RollbackOutcome,
    UpdateStatus,
    UpdaterError,
    apply_update,
    check_update,
    rollback,
)

REPO = Path(__file__).resolve().parents[2]
EA_PATH = REPO / "mt5" / "Experts" / "MGX_Risk_Manager.mq5"
G2_DOC = REPO / "mt5" / "docs" / "G2_WINDOWS_METAEDITOR_OPERATOR.md"
COMMIT = "0123456789abcdef0123456789abcdef01234567"
EA_REL = "mt5/Experts/MGX_Risk_Manager.mq5"
CFG_REL = "config/mgx_runtime.toml"
IDLE = PositionState.idle()

EA_TEMPLATE = """#define MGX_EXECUTION_BUILD_ENABLED false
#define MGX_CONTRACT_VERSION "{contract}"
#define MGX_EA_VERSION "{version}"
input bool InpStartEnabled=false;
input bool InpAllowNewEntries=false;
// build {marker}
int OnInit()
  {{
   long marginMode=AccountInfoInteger(ACCOUNT_MARGIN_MODE);
   if(marginMode!=ACCOUNT_MARGIN_MODE_RETAIL_HEDGING)
     {{
      Print("MGX: hedging account required. margin_mode=",marginMode);
      return(INIT_FAILED);
     }}
   return(INIT_SUCCEEDED);
  }}
"""


def ea_source(version: str, contract: str = "1.0", marker: str = "a") -> str:
    return EA_TEMPLATE.format(version=version, contract=contract, marker=marker)


def make_release(root: Path, version: str, *, channel: str = "demo-stable",
                 contract: str = "1.0", ea: str | None = None, extra: dict[str, str] | None = None,
                 manifest_contract: str | None = None) -> Path:
    """Write a candidate tree plus its release_manifest.json and return the root."""
    root.mkdir(parents=True, exist_ok=True)
    files = {EA_REL: ea if ea is not None else ea_source(version, contract, version),
             CFG_REL: 'name = "mgx"\nexecution_enabled = false\n'}
    files.update(extra or {})
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
    manifest = v.build_manifest(root, sorted(files), git_commit=COMMIT, version=version,
                                contract_version=manifest_contract or contract, channel=channel,
                                created_at_utc="2026-12-13T10:00:00Z")
    v.write_manifest(manifest, root / v.MANIFEST_FILENAME)
    return root


def rewrite_manifest(root: Path, mutate) -> None:
    manifest = json.loads((root / v.MANIFEST_FILENAME).read_text())
    mutate(manifest)
    (root / v.MANIFEST_FILENAME).write_text(json.dumps(manifest))


def tree_bytes(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*"))
            if p.is_file() and "rollback" not in p.relative_to(root).parts}


def lock_cases():
    base = ea_source("1.0.0-demo.2")
    return {
        "start_enabled": base.replace("InpStartEnabled=false", "InpStartEnabled=true"),
        "allow_new_entries": base.replace("InpAllowNewEntries=false", "InpAllowNewEntries=true"),
        "execution_build": base.replace("MGX_EXECUTION_BUILD_ENABLED false",
                                        "MGX_EXECUTION_BUILD_ENABLED true"),
        "execution_build_numeric": base.replace("MGX_EXECUTION_BUILD_ENABLED false",
                                                "MGX_EXECUTION_BUILD_ENABLED 1"),
        "dropped_init_failed": base.replace("return(INIT_FAILED);", "return(INIT_SUCCEEDED);"),
        "hedging_guard_removed": re.sub(r"   if\(marginMode!=.*?\n     \}\n", "", base, flags=re.S),
        "hedging_guard_commented": base.replace(
            "if(marginMode!=ACCOUNT_MARGIN_MODE_RETAIL_HEDGING)",
            "// if(marginMode!=ACCOUNT_MARGIN_MODE_RETAIL_HEDGING)\n   if(false)"),
        "guard_inverted": base.replace("marginMode!=ACCOUNT_MARGIN_MODE_RETAIL_HEDGING",
                                       "marginMode==ACCOUNT_MARGIN_MODE_RETAIL_HEDGING"),
        "redefined_later": base + "#undef MGX_EXECUTION_BUILD_ENABLED\n",
    }

def run_main(*argv):
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        code = au.main([str(a) for a in argv])
    out = buffer.getvalue()
    return code, json.loads(out) if out.strip().startswith("{") else out

def write_state(tmp_path, **kw):
    state = {"open_positions": 0, "active_orders": 0, "pending_lifecycle_records": 0}
    state.update(kw)
    path = tmp_path / "state.json"
    path.write_text(json.dumps(state))
    return path


class _Patch:
    """Minimal stand-in for pytest's monkeypatch (setattr, restored in tearDown)."""

    def __init__(self) -> None:
        self._saved = []

    def setattr(self, target, name, value) -> None:
        self._saved.append((target, name, getattr(target, name)))
        setattr(target, name, value)

    def undo(self) -> None:
        for target, name, value in reversed(self._saved):
            setattr(target, name, value)
        self._saved.clear()


class _VersioningUpdaterTestCase(unittest.TestCase):
    """Fresh temp directory per test; installed is a 1.0.0-demo.1 target install."""

    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.tmp_path = Path(self._temp.name)
        self.monkeypatch = _Patch()
        self.addCleanup(self.monkeypatch.undo)

    @property
    def installed(self) -> Path:
        if not hasattr(self, '_installed'):
            self._installed = make_release(self.tmp_path / 'install', '1.0.0-demo.1')
        return self._installed


class SemVerTests(_VersioningUpdaterTestCase):
    def test_semver_accepts_valid(self):
        for text in ["1.0.0", "1.0.0-demo.1", "0.0.1", "1.2.3-rc.1+build.5", "10.20.30"]:
            with self.subTest(text=text):
                assert str(v.parse_semver(text)) == text

    def test_semver_rejects_invalid(self):
        for text in ["1.0", "v1.0.0", "01.0.0", "1.0.0-", "1.0.0-01", "1.0.0.0", "", "1.0.0-demo..1", "1.0.0+", "latest", " 1.0.0"]:
            with self.subTest(text=text):
                with self.assertRaises(v.VersioningError):
                    v.parse_semver(text)

    def test_semver_rejects_non_string(self):
        with self.assertRaises(v.VersioningError):
            v.parse_semver(None)  # type: ignore[arg-type]

    def test_semver_org_precedence_chain_is_strictly_increasing(self):
        chain = ["1.0.0-alpha", "1.0.0-alpha.1", "1.0.0-alpha.beta", "1.0.0-beta", "1.0.0-beta.2",
                 "1.0.0-beta.11", "1.0.0-rc.1", "1.0.0", "1.0.1", "1.1.0", "2.0.0"]
        for lower, higher in zip(chain, chain[1:]):
            assert v.compare_semver(lower, higher) == -1, (lower, higher)
            assert v.compare_semver(higher, lower) == 1
            assert v.parse_semver(lower) < v.parse_semver(higher)

    def test_demo_prerelease_ordering_and_numeric_not_lexical(self):
        assert v.compare_semver("1.0.0-demo.1", "1.0.0-demo.2") == -1
        assert v.compare_semver("1.0.0-demo.2", "1.0.0") == -1
        assert v.compare_semver("1.0.0-demo.9", "1.0.0-demo.10") == -1
        assert v.compare_semver("1.0.0-2", "1.0.0-alpha") == -1

    def test_build_metadata_ignored_in_precedence(self):
        assert v.compare_semver("1.0.0+a", "1.0.0+b") == 0
        assert v.parse_semver("1.0.0+a") == v.parse_semver("1.0.0+b")

    def test_contract_and_channel_helpers(self):
        assert v.contracts_compatible("1.0", "1.0")
        assert not v.contracts_compatible("1.0", "1.1")
        assert not v.contracts_compatible("1.0", "1")
        assert v.SUPPORTED_CHANNELS == ("demo-stable", "canary")
        assert v.is_supported_channel("canary") and not v.is_supported_channel("nightly")


class ManifestTests(_VersioningUpdaterTestCase):
    def test_manifest_structure_and_deterministic_hashes(self):
        root = make_release(self.tmp_path / "rel", "1.0.0-demo.2")
        manifest = v.load_manifest(root / v.MANIFEST_FILENAME)
        assert set(manifest) == {"schema_version", "version", "contract_version", "channel",
                                 "git_commit", "created_at_utc", "artifacts", "safety_locks"}
        entry = manifest["artifacts"][EA_REL]
        data = (root / EA_REL).read_bytes()
        assert entry == {"sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}
        assert manifest["safety_locks"] == {"execution_build_enabled": False, "start_enabled": False,
                                            "allow_new_entries": False, "hedging_only_init_failed": True}
        assert v.verify_artifacts(manifest, root) == []

    def test_manifest_locks_are_computed_not_hardcoded(self):
        bad = ea_source("1.0.0-demo.2").replace("InpStartEnabled=false", "InpStartEnabled=true")
        root = make_release(self.tmp_path / "rel", "1.0.0-demo.2", ea=bad)
        manifest = v.load_manifest(root / v.MANIFEST_FILENAME)
        assert manifest["safety_locks"]["start_enabled"] is True
        assert not v.manifest_locks_intact(manifest)

    def test_unsafe_artifact_paths_rejected(self):
        for path in ["../x", "/abs", "a//b", "a/./b", "C:/x", "a\\b", "", v.MANIFEST_FILENAME]:
            with self.subTest(path=path):
                with self.assertRaises(v.VersioningError):
                    v.safe_relative_path(path)

    def test_build_manifest_rejects_bad_inputs(self):
        root = make_release(self.tmp_path / "rel", "1.0.0-demo.2")
        for kwargs in ({"git_commit": "abc"}, {"channel": "nightly"}, {"version": "1.0"},
                       {"contract_version": "x"}):
            base = {"git_commit": COMMIT}
            base.update(kwargs)
            with self.assertRaises(v.VersioningError):
                v.build_manifest(root, [EA_REL], **base)
        with self.assertRaises(v.VersioningError):
            v.build_manifest(root, ["missing.txt"], git_commit=COMMIT)
        with self.assertRaises(v.VersioningError):
            v.build_manifest(root, [EA_REL, EA_REL], git_commit=COMMIT)

    def test_resolve_inside_rejects_symlink(self):
        if not hasattr(os, "symlink"):
            self.skipTest("no symlinks")
        root = self.tmp_path / "r"
        root.mkdir()
        outside = self.tmp_path / "outside.txt"
        outside.write_text("x")
        try:
            (root / "link.txt").symlink_to(outside)
        except OSError:
            self.skipTest("symlink not permitted")
        with self.assertRaises(v.VersioningError):
            v.resolve_inside(root, "link.txt")


class DecisionTests(_VersioningUpdaterTestCase):
    def test_ready_to_apply_for_newer_prerelease(self):
        cand = make_release(self.tmp_path / "cand", "1.0.0-demo.2")
        decision = check_update(cand, self.installed, IDLE)
        assert decision.status is UpdateStatus.READY_TO_APPLY
        assert decision.current_version == "1.0.0-demo.1" and decision.target_version == "1.0.0-demo.2"

    def test_ready_to_apply_prerelease_to_release(self):
        cand = make_release(self.tmp_path / "cand", "1.0.0")
        assert check_update(cand, self.installed, IDLE).status is UpdateStatus.READY_TO_APPLY

    def test_up_to_date_when_same_version(self):
        cand = make_release(self.tmp_path / "cand", "1.0.0-demo.1")
        assert check_update(cand, self.installed, IDLE).status is UpdateStatus.UP_TO_DATE

    def test_downgrade_blocked(self):
        for version in ["1.0.0-demo.0", "0.9.0"]:
            with self.subTest(version=version):
                cand = make_release(self.tmp_path / "cand", version)
                assert check_update(cand, self.installed, IDLE).status is UpdateStatus.BLOCKED_DOWNGRADE

    def test_downgrade_blocked_even_when_installed_is_release(self):
        target = make_release(self.tmp_path / "install", "1.0.0")
        cand = make_release(self.tmp_path / "cand", "1.0.0-demo.9")
        assert check_update(cand, target, IDLE).status is UpdateStatus.BLOCKED_DOWNGRADE

    def test_current_version_defaults_to_code_version_without_installed_manifest(self):
        target = self.tmp_path / "bare"
        target.mkdir()
        cand = make_release(self.tmp_path / "cand", "1.0.0-demo.2")
        decision = check_update(cand, target, IDLE)
        assert decision.status is UpdateStatus.READY_TO_APPLY
        assert decision.current_version == v.MGX_VERSION

    def test_single_byte_flip_is_hash_mismatch(self):
        cand = make_release(self.tmp_path / "cand", "1.0.0-demo.2")
        path = cand / EA_REL
        data = bytearray(path.read_bytes())
        data[-3] ^= 0x01
        path.write_bytes(bytes(data))
        decision = check_update(cand, self.installed, IDLE)
        assert decision.status is UpdateStatus.BLOCKED_HASH_MISMATCH
        assert any("sha256 mismatch" in r for r in decision.reasons)

    def test_missing_artifact_is_hash_mismatch(self):
        cand = make_release(self.tmp_path / "cand", "1.0.0-demo.2")
        (cand / CFG_REL).unlink()
        assert check_update(cand, self.installed, IDLE).status is UpdateStatus.BLOCKED_HASH_MISMATCH

    def test_size_only_change_is_hash_mismatch(self):
        cand = make_release(self.tmp_path / "cand", "1.0.0-demo.2")
        with open(cand / CFG_REL, "ab") as handle:
            handle.write(b"\n")
        assert check_update(cand, self.installed, IDLE).status is UpdateStatus.BLOCKED_HASH_MISMATCH

    def test_pinned_manifest_hash(self):
        cand = make_release(self.tmp_path / "cand", "1.0.0-demo.2")
        good = hashlib.sha256((cand / v.MANIFEST_FILENAME).read_bytes()).hexdigest()
        assert check_update(cand, self.installed, IDLE, expected_manifest_sha256=good).status \
            is UpdateStatus.READY_TO_APPLY
        assert check_update(cand, self.installed, IDLE, expected_manifest_sha256="0" * 64).status \
            is UpdateStatus.BLOCKED_HASH_MISMATCH

    def test_manifest_with_traversal_path_is_invalid(self):
        cand = make_release(self.tmp_path / "cand", "1.0.0-demo.2")
        rewrite_manifest(cand, lambda m: m["artifacts"].update(
            {"../evil.txt": {"sha256": "0" * 64, "size": 0}}))
        assert check_update(cand, self.installed, IDLE).status is UpdateStatus.BLOCKED_MANIFEST_INVALID

    def test_reserved_rollback_path_is_invalid(self):
        cand = make_release(self.tmp_path / "cand", "1.0.0-demo.2", extra={"rollback/x.txt": "x"})
        assert check_update(cand, self.installed, IDLE).status is UpdateStatus.BLOCKED_MANIFEST_INVALID

    def test_unreadable_or_malformed_manifest_blocked(self):
        for breaker in ["garbage", "missing", "extra_key"]:
            with self.subTest(breaker=breaker):
                cand = make_release(self.tmp_path / "cand", "1.0.0-demo.2")
                path = cand / v.MANIFEST_FILENAME
                if breaker == "garbage":
                    path.write_text("{not json")
                elif breaker == "missing":
                    path.unlink()
                else:
                    rewrite_manifest(cand, lambda m: m.update(unexpected=1))
                assert check_update(cand, self.installed, IDLE).status is UpdateStatus.BLOCKED_MANIFEST_INVALID

    def test_invalid_installed_manifest_blocks(self):
        target = self.tmp_path / "install"
        target.mkdir()
        (target / v.MANIFEST_FILENAME).write_text("{}")
        cand = make_release(self.tmp_path / "cand", "1.0.0-demo.2")
        assert check_update(cand, target, IDLE).status is UpdateStatus.BLOCKED_MANIFEST_INVALID

    def test_contract_mismatch_manifest(self):
        cand = make_release(self.tmp_path / "cand", "1.0.0-demo.2", contract="2.0")
        decision = check_update(cand, self.installed, IDLE)
        assert decision.status is UpdateStatus.BLOCKED_CONTRACT_MISMATCH

    def test_contract_mismatch_between_ea_define_and_manifest(self):
        cand = make_release(self.tmp_path / "cand", "1.0.0-demo.2", ea=ea_source("1.0.0-demo.2", "2.0"),
                            manifest_contract="1.0")
        assert check_update(cand, self.installed, IDLE).status is UpdateStatus.BLOCKED_CONTRACT_MISMATCH

    def test_contract_mismatch_against_overridden_running_contract(self):
        cand = make_release(self.tmp_path / "cand", "1.0.0-demo.2")
        decision = check_update(cand, self.installed, IDLE, running_contract_version="1.1")
        assert decision.status is UpdateStatus.BLOCKED_CONTRACT_MISMATCH

    def test_ea_version_define_must_match_manifest_version(self):
        cand = make_release(self.tmp_path / "cand", "1.0.0-demo.2", ea=ea_source("1.0.0-demo.3"))
        assert check_update(cand, self.installed, IDLE).status is UpdateStatus.BLOCKED_MANIFEST_INVALID

    def test_channel_mismatch(self):
        cand = make_release(self.tmp_path / "cand", "1.0.0-demo.2", channel="canary")
        decision = check_update(cand, self.installed, IDLE)
        assert decision.status is UpdateStatus.BLOCKED_CHANNEL_MISMATCH
        assert check_update(cand, self.installed, IDLE, running_channel="canary").status \
            is UpdateStatus.READY_TO_APPLY

    def test_unsupported_channel_blocked(self):
        cand = make_release(self.tmp_path / "cand", "1.0.0-demo.2")
        rewrite_manifest(cand, lambda m: m.update(channel="nightly"))
        assert check_update(cand, self.installed, IDLE, running_channel="nightly").status \
            is UpdateStatus.BLOCKED_CHANNEL_MISMATCH

    def test_open_positions_orders_lifecycle_or_unknown_defer(self):
        for state in [ PositionState(1, 0, 0), PositionState(0, 2, 0), PositionState(0, 0, 1), PositionState(None, 0, 0), PositionState.unknown(), ]:
            with self.subTest(state=state):
                cand = make_release(self.tmp_path / "cand", "1.0.0-demo.2")
                decision = check_update(cand, self.installed, state)
                assert decision.status is UpdateStatus.DEFERRED_OPEN_POSITION
                assert decision.reasons

    def test_missing_position_state_defers(self):
        cand = make_release(self.tmp_path / "cand", "1.0.0-demo.2")
        assert check_update(cand, self.installed, None).status is UpdateStatus.DEFERRED_OPEN_POSITION

    def test_position_state_from_mapping_is_strict(self):
        assert PositionState.from_mapping(
            {"open_positions": 0, "active_orders": 0, "pending_lifecycle_records": 0}).is_idle
        for bad in ({}, {"open_positions": True, "active_orders": 0, "pending_lifecycle_records": 0},
                    {"open_positions": -1, "active_orders": 0, "pending_lifecycle_records": 0},
                    {"open_positions": "0", "active_orders": 0, "pending_lifecycle_records": 0}):
            assert not PositionState.from_mapping(bad).is_idle

    def test_pending_lifecycle_records_come_from_real_order_journal(self):
        from mgx.order_lifecycle import Intent, OrderJournal
        path = self.tmp_path / "orders.jsonl"
        assert au.pending_lifecycle_records(path, account="demo-1", server="S") == 0
        journal = OrderJournal(path, account="demo-1", server="S")
        journal.record_intent(Intent.create(
            account="demo-1", server="S", symbol="EURUSD", timeframe="M15", signal_bar=1730000000,
            direction="BUY", magic=63012026, requested_volume=0.1, stop_loss=1.08, take_profit=1.12))
        assert au.pending_lifecycle_records(path, account="demo-1", server="S") == 1
        assert au.pending_lifecycle_records(path, account="other", server="S") is None
        state = PositionState(0, 0, au.pending_lifecycle_records(path, account="demo-1", server="S"))
        assert state.busy_reasons()


class ExecutionLockTests(_VersioningUpdaterTestCase):
    def test_candidate_mq5_lock_violation_blocked(self):
        for name in sorted(lock_cases()):
            with self.subTest(name=name):
                cand = make_release(self.tmp_path / "cand", "1.0.0-demo.2", ea=lock_cases()[name])
                decision = check_update(cand, self.installed, IDLE)
                assert decision.status is UpdateStatus.BLOCKED_EXECUTION_LOCK_VIOLATION, decision.reasons

    def test_candidate_config_lock_violation_blocked(self):
        for config in [ "InpStartEnabled=true\n", "InpAllowNewEntries = true\n", "MGX_EXECUTION_BUILD_ENABLED=1\n", "execution_enabled = true\n", '"execution_authority": true\n', ]:
            with self.subTest(config=config):
                cand = make_release(self.tmp_path / "cand", "1.0.0-demo.2", extra={CFG_REL: config})
                assert check_update(cand, self.installed, IDLE).status \
                    is UpdateStatus.BLOCKED_EXECUTION_LOCK_VIOLATION

    def test_manifest_claiming_unlocked_flags_blocked(self):
        cand = make_release(self.tmp_path / "cand", "1.0.0-demo.2")
        rewrite_manifest(cand, lambda m: m["safety_locks"].update(allow_new_entries=True))
        assert check_update(cand, self.installed, IDLE).status \
            is UpdateStatus.BLOCKED_EXECUTION_LOCK_VIOLATION

    def test_file_scan_catches_unlocked_source_even_if_manifest_claims_safe(self):
        for name in sorted(lock_cases()):
            with self.subTest(name=name):
                cand = make_release(self.tmp_path / "cand", "1.0.0-demo.2", ea=lock_cases()[name])
                rewrite_manifest(cand, lambda m: m["safety_locks"].update(v.SAFE_LOCK_VALUES))
                assert v.manifest_locks_intact(json.loads((cand / v.MANIFEST_FILENAME).read_text()))
                decision = check_update(cand, self.installed, IDLE)
                assert decision.status is UpdateStatus.BLOCKED_EXECUTION_LOCK_VIOLATION, decision.reasons
                assert any(EA_REL in reason for reason in decision.reasons)

    def test_comment_mentioning_true_is_not_a_violation(self):
        ea = ea_source("1.0.0-demo.2") + "// InpStartEnabled=true would unlock; never do this\n"
        cand = make_release(self.tmp_path / "cand", "1.0.0-demo.2", ea=ea)
        assert check_update(cand, self.installed, IDLE).status is UpdateStatus.READY_TO_APPLY

    def test_lock_violation_never_touches_target(self):
        before = tree_bytes(self.installed)
        cand = make_release(self.tmp_path / "cand", "1.0.0-demo.2", ea=lock_cases()["start_enabled"])
        result = apply_update(cand, self.installed, IDLE)
        assert result.outcome is ApplyOutcome.NOT_APPLIED
        assert result.decision.status is UpdateStatus.BLOCKED_EXECUTION_LOCK_VIOLATION
        assert tree_bytes(self.installed) == before
        assert not (self.installed / "rollback").exists()

    def test_blocked_or_deferred_apply_leaves_target_identical(self):
        for breaker in ["hash", "channel", "contract", "downgrade", "position"]:
            with self.subTest(breaker=breaker):
                before = tree_bytes(self.installed)
                version = "1.0.0-demo.0" if breaker == "downgrade" else "1.0.0-demo.2"
                cand = make_release(self.tmp_path / "cand", version,
                                    channel="canary" if breaker == "channel" else "demo-stable",
                                    contract="2.0" if breaker == "contract" else "1.0")
                if breaker == "hash":
                    (cand / CFG_REL).write_bytes(b"tampered\n")
                state = PositionState(1, 0, 0) if breaker == "position" else IDLE
                result = apply_update(cand, self.installed, state)
                assert result.outcome is ApplyOutcome.NOT_APPLIED
                assert tree_bytes(self.installed) == before
                assert not (self.installed / "rollback").exists()
                assert not (self.installed / au.LOCK_FILENAME).exists()


class ApplyRollbackTests(_VersioningUpdaterTestCase):
    def test_apply_end_to_end_creates_snapshot_and_installs(self):
        before = tree_bytes(self.installed)
        cand = make_release(self.tmp_path / "cand", "1.0.0-demo.2", extra={"config/new_file.toml": "x = 1\n"})
        result = apply_update(cand, self.installed, IDLE)
        assert result.outcome is ApplyOutcome.APPLIED
        assert result.decision.status is UpdateStatus.READY_TO_APPLY
        for rel in (EA_REL, CFG_REL, "config/new_file.toml"):
            assert (self.installed / rel).read_bytes() == (cand / rel).read_bytes()
        assert v.load_manifest(self.installed / v.MANIFEST_FILENAME)["version"] == "1.0.0-demo.2"
        snap = self.installed / "rollback" / result.snapshot
        assert re.fullmatch(r"1\.0\.0-demo\.1_\d{8}T\d{12}Z", result.snapshot)
        meta = json.loads((snap / "rollback_manifest.json").read_text())
        assert meta["previous_version"] == "1.0.0-demo.1" and meta["new_version"] == "1.0.0-demo.2"
        assert meta["entries"]["config/new_file.toml"] == {"existed": False}
        assert (snap / "files" / EA_REL).read_bytes() == before[EA_REL]
        assert (snap / "installed_release_manifest.json").read_bytes() == before[v.MANIFEST_FILENAME]
        assert not list(self.installed.glob(".mgx-*"))
        assert check_update(cand, self.installed, IDLE).status is UpdateStatus.UP_TO_DATE

    def test_health_failure_triggers_automatic_rollback_to_exact_bytes(self):
        before = tree_bytes(self.installed)
        cand = make_release(self.tmp_path / "cand", "1.0.0-demo.2", extra={"config/new_file.toml": "x = 1\n"})
        seen = []

        def failing_health(target, manifest):
            seen.append((Path(target), manifest["version"], (Path(target) / EA_REL).read_bytes()))
            return HealthResult(False, "simulated post-apply failure")

        result = apply_update(cand, self.installed, IDLE, health_check=failing_health)
        assert result.outcome is ApplyOutcome.ROLLED_BACK
        assert any("simulated post-apply failure" in r for r in result.reasons)
        assert seen and seen[0][1] == "1.0.0-demo.2" and seen[0][2] == (cand / EA_REL).read_bytes()
        assert tree_bytes(self.installed) == before
        assert not (self.installed / "config" / "new_file.toml").exists()
        assert not list(self.installed.glob(".mgx-*"))

    def test_health_check_non_success_returns_roll_back(self):
        for returned in [False, None]:
            with self.subTest(returned=returned):
                before = tree_bytes(self.installed)
                cand = make_release(self.tmp_path / "cand", "1.0.0-demo.2")
                result = apply_update(cand, self.installed, IDLE, health_check=lambda t, m: returned)
                assert result.outcome is ApplyOutcome.ROLLED_BACK
                assert tree_bytes(self.installed) == before

    def test_health_check_exception_rolls_back(self):
        before = tree_bytes(self.installed)
        cand = make_release(self.tmp_path / "cand", "1.0.0-demo.2")

        def boom(target, manifest):
            raise RuntimeError("probe crashed")

        result = apply_update(cand, self.installed, IDLE, health_check=boom)
        assert result.outcome is ApplyOutcome.ROLLED_BACK
        assert any("probe crashed" in r for r in result.reasons)
        assert tree_bytes(self.installed) == before

    def test_health_check_success_keeps_update(self):
        cand = make_release(self.tmp_path / "cand", "1.0.0-demo.2")
        result = apply_update(cand, self.installed, IDLE, health_check=lambda t, m: HealthResult(True))
        assert result.outcome is ApplyOutcome.APPLIED

    def test_filesystem_fault_midway_rolls_back(self):
        before = tree_bytes(self.installed)
        cand = make_release(self.tmp_path / "cand", "1.0.0-demo.2")
        real_replace = os.replace
        calls = {"n": 0}

        def flaky(src, dst, *a, **k):
            if ".mgx-staging-" in str(src):
                calls["n"] += 1
                if calls["n"] == 2:
                    raise OSError("simulated disk fault")
            return real_replace(src, dst, *a, **k)

        self.monkeypatch.setattr(os, "replace", flaky)
        result = apply_update(cand, self.installed, IDLE)
        self.monkeypatch.setattr(os, "replace", real_replace)
        assert calls["n"] == 2
        assert result.outcome is ApplyOutcome.ROLLED_BACK
        assert any("simulated disk fault" in r for r in result.reasons)
        assert tree_bytes(self.installed) == before

    def test_post_apply_tampering_is_caught_by_builtin_integrity_check(self):
        before = tree_bytes(self.installed)
        cand = make_release(self.tmp_path / "cand", "1.0.0-demo.2")

        def corrupting(target, manifest):
            (Path(target) / CFG_REL).write_bytes(b"corrupted after apply\n")
            return True

        # The pluggable check runs after the built-in one, so a tamper inside it is
        # accepted; verify the built-in integrity check catches that state directly.
        result = apply_update(cand, self.installed, IDLE, health_check=corrupting)
        assert result.outcome is ApplyOutcome.APPLIED
        problems = au._builtin_health(self.installed, v.load_manifest(cand / v.MANIFEST_FILENAME))
        assert any("sha256 mismatch" in p for p in problems)
        assert rollback(self.installed, IDLE).outcome is RollbackOutcome.ROLLED_BACK
        assert tree_bytes(self.installed) == before

    def test_rollback_restore_failure_is_reported_not_hidden(self):
        cand = make_release(self.tmp_path / "cand", "1.0.0-demo.2")
        real = au._restore_snapshot
        self.monkeypatch.setattr(au, "_restore_snapshot", lambda *a, **k: ["forced restore failure"])
        result = apply_update(cand, self.installed, IDLE, health_check=lambda t, m: False)
        self.monkeypatch.setattr(au, "_restore_snapshot", real)
        assert result.outcome is ApplyOutcome.ROLLBACK_FAILED
        assert "forced restore failure" in result.reasons

    def test_manual_rollback_restores_latest_snapshot(self):
        original = tree_bytes(self.installed)
        cand2 = make_release(self.tmp_path / "c2", "1.0.0-demo.2", extra={"config/new_file.toml": "x = 1\n"})
        assert apply_update(cand2, self.installed, IDLE).outcome is ApplyOutcome.APPLIED
        after_demo2 = tree_bytes(self.installed)
        cand3 = make_release(self.tmp_path / "c3", "1.0.0-demo.3", ea=ea_source("1.0.0-demo.3", marker="z"))
        assert apply_update(cand3, self.installed, IDLE).outcome is ApplyOutcome.APPLIED
        assert len(au.list_snapshots(self.installed / "rollback")) == 2

        first = rollback(self.installed, IDLE)
        assert first.outcome is RollbackOutcome.ROLLED_BACK and first.restored_version == "1.0.0-demo.2"
        assert tree_bytes(self.installed) == after_demo2

        second = rollback(self.installed, IDLE, snapshot_name=au.list_snapshots(self.installed / "rollback")[0])
        assert second.outcome is RollbackOutcome.ROLLED_BACK and second.restored_version == "1.0.0-demo.1"
        assert tree_bytes(self.installed) == original
        assert not (self.installed / "config" / "new_file.toml").exists()
        assert v.load_manifest(self.installed / v.MANIFEST_FILENAME)["version"] == "1.0.0-demo.1"

    def test_rollback_is_the_only_way_to_go_back_a_version(self):
        cand = make_release(self.tmp_path / "c2", "1.0.0-demo.2")
        apply_update(cand, self.installed, IDLE)
        older = make_release(self.tmp_path / "c1", "1.0.0-demo.1")
        assert check_update(older, self.installed, IDLE).status is UpdateStatus.BLOCKED_DOWNGRADE
        assert rollback(self.installed, IDLE).outcome is RollbackOutcome.ROLLED_BACK

    def test_rollback_defers_on_open_positions_unless_overridden(self):
        cand = make_release(self.tmp_path / "c2", "1.0.0-demo.2")
        apply_update(cand, self.installed, IDLE)
        busy = PositionState(1, 0, 0)
        assert rollback(self.installed, busy).outcome is RollbackOutcome.DEFERRED_OPEN_POSITION
        assert rollback(self.installed, None).outcome is RollbackOutcome.DEFERRED_OPEN_POSITION
        assert rollback(self.installed, busy, allow_open_positions=True).outcome \
            is RollbackOutcome.ROLLED_BACK

    def test_rollback_without_snapshot_is_blocked(self):
        assert rollback(self.installed, IDLE).outcome is RollbackOutcome.BLOCKED_NO_SNAPSHOT
        assert rollback(self.installed, IDLE, snapshot_name="nope_20200101T000000000000Z").outcome \
            is RollbackOutcome.BLOCKED_NO_SNAPSHOT

    def test_corrupt_snapshot_blocks_rollback_and_changes_nothing(self):
        cand = make_release(self.tmp_path / "c2", "1.0.0-demo.2")
        result = apply_update(cand, self.installed, IDLE)
        after = tree_bytes(self.installed)
        (self.installed / "rollback" / result.snapshot / "files" / EA_REL).write_bytes(b"corrupt")
        outcome = rollback(self.installed, IDLE)
        assert outcome.outcome is RollbackOutcome.BLOCKED_SNAPSHOT_CORRUPT
        assert tree_bytes(self.installed) == after

    def test_rollback_to_snapshot_with_unlocked_execution_is_blocked(self):
        unsafe = ea_source("1.0.0-demo.1").replace("InpStartEnabled=false", "InpStartEnabled=true")
        target = self.tmp_path / "install"
        make_release(target, "1.0.0-demo.1", ea=unsafe)
        cand = make_release(self.tmp_path / "c2", "1.0.0-demo.2")
        # The unsafe self.installed file is replaced by a safe candidate ...
        assert apply_update(cand, target, IDLE).outcome is ApplyOutcome.APPLIED
        # ... and rolling back to it must be refused.
        outcome = rollback(target, IDLE)
        assert outcome.outcome is RollbackOutcome.BLOCKED_EXECUTION_LOCK_VIOLATION
        assert (target / EA_REL).read_bytes() == (cand / EA_REL).read_bytes()

    def test_update_lock_prevents_concurrent_runs(self):
        cand = make_release(self.tmp_path / "c2", "1.0.0-demo.2")
        assert apply_update(cand, self.installed, IDLE).outcome is ApplyOutcome.APPLIED
        cand3 = make_release(self.tmp_path / "c3", "1.0.0-demo.3")
        before = tree_bytes(self.installed)
        (self.installed / au.LOCK_FILENAME).write_text("pid=1\n")
        with self.assertRaises(UpdaterError):
            apply_update(cand3, self.installed, IDLE)
        with self.assertRaises(UpdaterError):
            rollback(self.installed, IDLE)
        assert (self.installed / au.LOCK_FILENAME).exists()
        (self.installed / au.LOCK_FILENAME).unlink()
        assert tree_bytes(self.installed) == before

    def test_lock_released_after_failed_apply(self):
        cand = make_release(self.tmp_path / "c2", "1.0.0-demo.2")
        apply_update(cand, self.installed, IDLE, health_check=lambda t, m: False)
        assert not (self.installed / au.LOCK_FILENAME).exists()

    def test_custom_rollback_directory(self):
        cand = make_release(self.tmp_path / "c2", "1.0.0-demo.2")
        custom = self.tmp_path / "elsewhere"
        result = apply_update(cand, self.installed, IDLE, rollback_root=custom)
        assert (custom / result.snapshot / "rollback_manifest.json").is_file()
        assert not (self.installed / "rollback").exists()
        assert rollback(self.installed, IDLE, rollback_root=custom).outcome is RollbackOutcome.ROLLED_BACK


class CliTests(_VersioningUpdaterTestCase):
    def test_cli_generate_check_apply_rollback(self):
        cand = self.tmp_path / "cand"
        for rel, text in ((EA_REL, ea_source("1.0.0-demo.2")), (CFG_REL, "a = 1\n")):
            (cand / rel).parent.mkdir(parents=True, exist_ok=True)
            (cand / rel).write_text(text)
        code, out = run_main("generate-manifest", "--root", cand, "--artifact", EA_REL,
                             "--artifact", CFG_REL, "--version", "1.0.0-demo.2", "--git-commit", COMMIT)
        assert code == 0 and len(out["manifest_sha256"]) == 64
        state = write_state(self.tmp_path)
        args = ("--candidate", cand, "--target", self.installed, "--position-state", state)
        code, out = run_main("check", *args, "--expected-manifest-sha256", out["manifest_sha256"])
        assert code == 0 and out["status"] == "READY_TO_APPLY"
        code, out = run_main("apply", *args)
        assert code == 0 and out["outcome"] == "APPLIED"
        code, out = run_main("check", *args)
        assert code == 0 and out["status"] == "UP_TO_DATE"
        code, out = run_main("rollback", "--target", self.installed, "--position-state", state)
        assert code == 0 and out["outcome"] == "ROLLED_BACK"
        code, out = run_main("rollback", "--target", self.installed, "--position-state",
                             write_state(self.tmp_path, open_positions=2))
        assert code == 3 and out["outcome"] == "DEFERRED_OPEN_POSITION"

    def test_cli_exit_codes_for_blocked_and_deferred(self):
        cand = make_release(self.tmp_path / "cand", "1.0.0-demo.2", ea=lock_cases()["allow_new_entries"])
        state = write_state(self.tmp_path)
        code, out = run_main("check", "--candidate", cand, "--target", self.installed,
                             "--position-state", state)
        assert code == 2 and out["status"] == "BLOCKED_EXECUTION_LOCK_VIOLATION"
        good = make_release(self.tmp_path / "good", "1.0.0-demo.2")
        code, out = run_main("check", "--candidate", good, "--target", self.installed)
        assert code == 3 and out["status"] == "DEFERRED_OPEN_POSITION"
        code, out = run_main("check", "--candidate", good, "--target", self.installed,
                             "--position-state", self.tmp_path / "does-not-exist.json")
        assert code == 3

    def test_cli_journal_pending_record_defers(self):
        from mgx.order_lifecycle import Intent, OrderJournal
        journal_path = self.tmp_path / "orders.jsonl"
        OrderJournal(journal_path, account="demo-1", server="S").record_intent(Intent.create(
            account="demo-1", server="S", symbol="EURUSD", timeframe="M15", signal_bar=1730000000,
            direction="BUY", magic=63012026, requested_volume=0.1, stop_loss=1.08, take_profit=1.12))
        cand = make_release(self.tmp_path / "cand", "1.0.0-demo.2")
        code, out = run_main("check", "--candidate", cand, "--target", self.installed,
                             "--position-state", write_state(self.tmp_path), "--lifecycle-journal",
                             journal_path, "--account", "demo-1", "--server", "S")
        assert code == 3 and any("lifecycle" in r for r in out["reasons"])

    def test_cli_generate_refuses_unlocked_sources(self):
        root = self.tmp_path / "bad"
        (root / "mt5/Experts").mkdir(parents=True)
        (root / EA_REL).write_text(lock_cases()["start_enabled"])
        code, out = run_main("generate-manifest", "--root", root, "--artifact", EA_REL,
                             "--git-commit", COMMIT)
        assert code == 2 and "not written" in out["error"]
        assert not (root / v.MANIFEST_FILENAME).exists()

    def test_module_entry_point_runs_as_python_dash_m(self):
        cand = make_release(self.tmp_path / "cand", "1.0.0-demo.2")
        proc = subprocess.run(
            [sys.executable, "-m", "mgx.auto_updater", "check", "--candidate", str(cand),
             "--target", str(self.installed), "--position-state", str(write_state(self.tmp_path))],
            cwd=REPO, capture_output=True, text=True, timeout=60)
        assert proc.returncode == 0, proc.stderr
        assert json.loads(proc.stdout)["status"] == "READY_TO_APPLY"


class RepoParityTests(_VersioningUpdaterTestCase):
    def test_ea_version_and_contract_match_python_single_source(self):
        data = EA_PATH.read_bytes()
        assert v.declared_define(data, "MGX_EA_VERSION") == v.MGX_VERSION == "1.0.0-demo.1"
        assert v.declared_define(data, "MGX_CONTRACT_VERSION") == v.MGX_CONTRACT_VERSION == "1.0"
        assert ea_command_contract.CONTRACT_VERSION == v.MGX_CONTRACT_VERSION
        lines = EA_PATH.read_text(encoding="utf-8").splitlines()
        contract_line = lines.index('#define MGX_CONTRACT_VERSION "1.0"')
        version_line = lines.index('#define MGX_EA_VERSION "1.0.0-demo.1"')
        assert 0 < version_line - contract_line <= 3
        v.parse_semver(v.MGX_VERSION)

    def test_repo_execution_locks_remain_false(self):
        text = EA_PATH.read_text(encoding="utf-8")
        assert re.search(r"^#define MGX_EXECUTION_BUILD_ENABLED false\s*$", text, re.M)
        assert re.search(r"input\s+bool\s+InpStartEnabled\s*=\s*false\s*;", text)
        assert re.search(r"input\s+bool\s+InpAllowNewEntries\s*=\s*false\s*;", text)
        assert v.scan_execution_locks(EA_REL, EA_PATH.read_bytes()) == []
        assert not re.search(r"MGX_EXECUTION_BUILD_ENABLED\s+true", text)

    def test_repo_hedging_guard_still_returns_init_failed(self):
        text = EA_PATH.read_text(encoding="utf-8")
        assert re.search(
            r"if\(marginMode!=ACCOUNT_MARGIN_MODE_RETAIL_HEDGING\)\s*\{[^{}]*return\(INIT_FAILED\);", text)

    def test_real_ea_mutations_are_detected(self):
        text = EA_PATH.read_text(encoding="utf-8")
        mutations = {
            "start": text.replace("InpStartEnabled=false", "InpStartEnabled=true", 1),
            "entries": text.replace("InpAllowNewEntries=false", "InpAllowNewEntries=true", 1),
            "build": text.replace("#define MGX_EXECUTION_BUILD_ENABLED false",
                                  "#define MGX_EXECUTION_BUILD_ENABLED true", 1),
            "guard": text.replace("if(marginMode!=ACCOUNT_MARGIN_MODE_RETAIL_HEDGING)",
                                  "if(marginMode==ACCOUNT_MARGIN_MODE_RETAIL_HEDGING)", 1),
        }
        for name, mutated in mutations.items():
            assert mutated != text, name
            assert v.scan_execution_locks(EA_REL, mutated.encode()), name

    def test_g2_operator_doc_hash_matches_current_ea_file(self):
        digest = hashlib.sha256(EA_PATH.read_bytes()).hexdigest()
        doc = G2_DOC.read_text(encoding="utf-8")
        assert f"{digest}  mt5/Experts/MGX_Risk_Manager.mq5" in doc

    def test_default_release_artifacts_exist_and_manifest_is_lock_intact(self):
        for rel in v.DEFAULT_RELEASE_ARTIFACTS:
            assert (REPO / rel).is_file(), rel
        manifest = v.build_manifest(REPO, list(v.DEFAULT_RELEASE_ARTIFACTS), git_commit=COMMIT)
        assert v.manifest_locks_intact(manifest)
        assert manifest["version"] == v.MGX_VERSION and manifest["contract_version"] == v.MGX_CONTRACT_VERSION
        assert v.verify_artifacts(manifest, REPO) == []

    def test_repo_real_ea_can_be_released_and_applied_end_to_end(self):
        root = self.tmp_path / "cand"
        for rel in v.DEFAULT_RELEASE_ARTIFACTS:
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_bytes((REPO / rel).read_bytes())
        ea_bytes = (root / EA_REL).read_bytes().replace(b'"1.0.0-demo.1"', b'"1.0.0-demo.2"')
        (root / EA_REL).write_bytes(ea_bytes)
        manifest = v.build_manifest(root, list(v.DEFAULT_RELEASE_ARTIFACTS), git_commit=COMMIT,
                                    version="1.0.0-demo.2")
        v.write_manifest(manifest, root / v.MANIFEST_FILENAME)
        target = self.tmp_path / "install"
        target.mkdir()
        assert apply_update(root, target, IDLE).outcome is ApplyOutcome.APPLIED
        assert rollback(target, IDLE).outcome is RollbackOutcome.ROLLED_BACK
        assert not (target / EA_REL).exists()

    def test_no_top_level_modules_directory_and_execution_authority_false(self):
        assert not (REPO / "modules").exists()
        assert (REPO / "mgx" / "versioning.py").is_file() and (REPO / "mgx" / "auto_updater.py").is_file()
        toml = (REPO / "mgx_system.toml").read_text(encoding="utf-8")
        assert re.search(r"^execution_authority\s*=\s*false\s*$", toml, re.M)
        assert not re.search(r"execution_path_enabled\s*=\s*true", toml)
        assert 'execution_enabled = false' in (REPO / "pyproject.toml").read_text(encoding="utf-8")

    def test_powershell_helper_is_a_thin_safe_wrapper(self):
        script = (REPO / "mt5" / "scripts" / "update_mgx.ps1").read_text(encoding="utf-8")
        assert "mgx.auto_updater" in script
        assert 'ValidateSet("check", "apply", "rollback", "generate-manifest")' in script
        assert "exit $code" in script and "$LASTEXITCODE" in script
        for forbidden in ("OrderSend", "WebRequest", "Invoke-WebRequest", "Invoke-RestMethod",
                          "https://", "Start-Process", "Invoke-Expression", "iex ", "Remove-Item"):
            assert forbidden not in script, forbidden
        assert script.count("{") == script.count("}")
        assert script.count("(") == script.count(")")
        assert script.count("finally {") == 1


if __name__ == "__main__":
    unittest.main()
