import json
import os
from pathlib import Path

import pytest

from src import registry


def _model_dir(path, marker):
    path.mkdir(parents=True)
    for name in registry.REQUIRED_ARTIFACTS:
        (path / name).write_text(marker, encoding="utf-8")
    manifest = {
        "created_utc": "2026-12-01T00:00:00+00:00",
        "metrics": {
            "samples": 30, "accuracy": 0.6, "log_loss": 0.9, "ece": 0.1,
            "confusion_matrix": [[10, 0, 0], [0, 10, 0], [0, 0, 10]],
        },
        "feature_names": ["ret_1", "vol_5"],
        "class_order": ["down", "flat", "up"],
        "ensemble_weights": [0.4, 0.3, 0.3],
        "artifact_sha256": {
            name: registry._sha256_file(path / name)
            for name in registry.REQUIRED_ARTIFACTS
        },
    }
    (path / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return path


def test_promote_moves_old_active_to_previous(tmp_path):
    candidate = _model_dir(tmp_path / "candidate", "new")
    active = _model_dir(tmp_path / "active", "old")
    previous = _model_dir(tmp_path / "active.previous", "older")
    registry.promote(candidate, active, approval={"review_id": "test"}, approval_verifier=lambda approval, digest: True)
    assert (active / "mlp.joblib").read_text() == "new"
    assert (previous / "mlp.joblib").read_text() == "old"
    assert not candidate.exists()


def test_promote_rejects_incomplete_candidate_without_touching_active(tmp_path):
    candidate = tmp_path / "candidate"
    candidate.mkdir()
    (candidate / "manifest.json").write_text("{}", encoding="utf-8")
    active = _model_dir(tmp_path / "active", "old")
    with pytest.raises(ValueError):
        registry.promote(candidate, active, approval={"review_id": "test"}, approval_verifier=lambda approval, digest: True)
    assert (active / "mlp.joblib").read_text() == "old"


def test_promote_rolls_back_if_candidate_move_fails(tmp_path, monkeypatch):
    candidate = _model_dir(tmp_path / "candidate", "new")
    active = _model_dir(tmp_path / "active", "old")
    previous = _model_dir(tmp_path / "active.previous", "older")
    real_replace = os.replace
    failed = {"value": False}

    def flaky_replace(source, destination):
        if (not failed["value"] and os.fspath(source) == os.fspath(candidate)
                and os.fspath(destination) == os.fspath(active)):
            failed["value"] = True
            raise OSError("simulated atomic promotion failure")
        return real_replace(source, destination)

    monkeypatch.setattr(registry.os, "replace", flaky_replace)
    with pytest.raises(OSError, match="simulated"):
        registry.promote(candidate, active, approval={"review_id": "test"}, approval_verifier=lambda approval, digest: True)
    assert (active / "mlp.joblib").read_text() == "old"
    assert (previous / "mlp.joblib").read_text() == "older"
    assert (candidate / "mlp.joblib").read_text() == "new"


def test_promote_rejects_invalid_weights(tmp_path):
    candidate = _model_dir(tmp_path / "candidate", "new")
    manifest_path = candidate / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["ensemble_weights"] = [True, 0, 0]
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match="weights"):
        registry.promote(candidate, tmp_path / "active")


def test_promote_requires_trusted_approval_verifier(tmp_path):
    candidate = _model_dir(tmp_path / "candidate", "new")
    active = _model_dir(tmp_path / "active", "old")
    with pytest.raises(PermissionError, match="trusted"):
        registry.promote(candidate, active)
    assert (active / "mlp.joblib").read_text() == "old"


def test_promote_rejects_unverified_approval(tmp_path):
    candidate = _model_dir(tmp_path / "candidate", "new")
    active = _model_dir(tmp_path / "active", "old")
    with pytest.raises(PermissionError, match="not verified"):
        registry.promote(candidate, active, approval={"review_id": "bad"},
                         approval_verifier=lambda approval, digest: False)
    assert (active / "mlp.joblib").read_text() == "old"


def test_promote_rejects_tampered_model_artifact(tmp_path):
    candidate = _model_dir(tmp_path / "candidate", "new")
    active = _model_dir(tmp_path / "active", "old")
    (candidate / "xgb.joblib").write_text("tampered", encoding="utf-8")
    with pytest.raises(ValueError, match="integrity"):
        registry.promote(candidate, active, approval={"review_id": "test"},
                         approval_verifier=lambda approval, digest: True)
    assert (active / "mlp.joblib").read_text() == "old"


def test_promote_restores_previous_if_active_backup_move_fails(tmp_path, monkeypatch):
    candidate = _model_dir(tmp_path / "candidate", "new")
    active = _model_dir(tmp_path / "active", "old")
    previous = _model_dir(tmp_path / "active.previous", "older")
    real_replace = os.replace

    def flaky_replace(source, destination):
        destination_path = Path(destination)
        if (os.fspath(source) == os.fspath(active)
                and destination_path.name == "active"
                and destination_path.parent.parent == tmp_path):
            raise OSError("simulated active backup failure")
        return real_replace(source, destination)

    monkeypatch.setattr(registry.os, "replace", flaky_replace)
    with pytest.raises(OSError, match="active backup"):
        registry.promote(candidate, active, approval={"review_id": "test"},
                         approval_verifier=lambda approval, digest: True)
    assert (active / "mlp.joblib").read_text() == "old"
    assert (previous / "mlp.joblib").read_text() == "older"
    assert (candidate / "mlp.joblib").read_text() == "new"
