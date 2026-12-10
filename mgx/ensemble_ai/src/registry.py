import hashlib
import json
import math
import os
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path


REQUIRED_ARTIFACTS = (
    "mlp.joblib", "xgb.joblib", "imputer.joblib",
    "scaler.joblib", "lstm.keras",
)


def _sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_manifest(model_dir, metrics, feature_names, weights):
    p = Path(model_dir)
    p.mkdir(parents=True, exist_ok=True)
    missing = [name for name in REQUIRED_ARTIFACTS if not (p / name).is_file()]
    if missing:
        raise ValueError(f"Cannot manifest incomplete model artifacts: {missing}")
    manifest = {
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "metrics": metrics,
        "feature_names": list(feature_names),
        "class_order": ["down", "flat", "up"],
        "ensemble_weights": list(weights),
        "artifact_sha256": {name: _sha256_file(p / name) for name in REQUIRED_ARTIFACTS},
    }
    (p / "manifest.json").write_text(
        json.dumps(manifest, indent=2, allow_nan=False), encoding="utf-8"
    )
    return manifest


def _validate_candidate(candidate):
    if not candidate.is_dir():
        raise ValueError("Candidate model directory is missing")
    manifest_path = candidate / "manifest.json"
    if not manifest_path.is_file():
        raise ValueError("Candidate has no manifest")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("Candidate manifest is unreadable") from exc
    if not isinstance(manifest, dict):
        raise ValueError("Candidate manifest must be an object")
    if manifest.get("class_order") != ["down", "flat", "up"]:
        raise ValueError("Candidate class order is incompatible")
    features = manifest.get("feature_names")
    if (not isinstance(features, list) or not features
            or any(not isinstance(item, str) or not item.strip() for item in features)
            or len(features) != len(set(features))):
        raise ValueError("Candidate feature schema is invalid")
    weights = manifest.get("ensemble_weights")
    if (not isinstance(weights, list) or len(weights) != 3
            or any(isinstance(item, bool) or not isinstance(item, (int, float))
                   or not math.isfinite(item) or item < 0 for item in weights)
            or not math.isclose(sum(weights), 1.0, rel_tol=1e-9, abs_tol=1e-9)):
        raise ValueError("Candidate ensemble weights are invalid")
    try:
        created = datetime.fromisoformat(manifest.get("created_utc", "").replace("Z", "+00:00"))
    except (AttributeError, TypeError, ValueError) as exc:
        raise ValueError("Candidate creation timestamp is invalid") from exc
    if created.tzinfo is None or created.utcoffset() != timezone.utc.utcoffset(created):
        raise ValueError("Candidate creation timestamp must be UTC")
    metrics = manifest.get("metrics")
    if not isinstance(metrics, dict):
        raise ValueError("Candidate metrics are invalid")
    samples = metrics.get("samples")
    if isinstance(samples, bool) or not isinstance(samples, int) or samples < 1:
        raise ValueError("Candidate sample count is invalid")
    for metric_name in ("accuracy", "log_loss", "ece"):
        metric_value = metrics.get(metric_name)
        if (isinstance(metric_value, bool) or not isinstance(metric_value, (int, float))
                or not math.isfinite(metric_value)):
            raise ValueError(f"Candidate metric is invalid: {metric_name}")
    if not 0 <= metrics["accuracy"] <= 1 or metrics["log_loss"] < 0 or not 0 <= metrics["ece"] <= 1:
        raise ValueError("Candidate metric values are outside valid ranges")
    matrix = metrics.get("confusion_matrix")
    if (not isinstance(matrix, list) or len(matrix) != 3
            or any(not isinstance(row, list) or len(row) != 3 for row in matrix)
            or any(isinstance(value, bool) or not isinstance(value, int) or value < 0
                   for row in matrix for value in row)):
        raise ValueError("Candidate confusion matrix is invalid")
    missing = [name for name in REQUIRED_ARTIFACTS if not (candidate / name).is_file()]
    if missing:
        raise ValueError(f"Candidate model artifacts missing: {missing}")
    hashes = manifest.get("artifact_sha256")
    if not isinstance(hashes, dict) or set(hashes) != set(REQUIRED_ARTIFACTS):
        raise ValueError("Candidate artifact hash manifest is invalid")
    for name in REQUIRED_ARTIFACTS:
        if not isinstance(hashes[name], str) or hashes[name] != _sha256_file(candidate / name):
            raise ValueError(f"Candidate artifact integrity check failed: {name}")
    return manifest


def promote(candidate, active, *, approval=None, approval_verifier=None):
    """Promote only after a trusted application-supplied approval verifier accepts."""
    candidate = Path(candidate).resolve(strict=True)
    active = Path(active).resolve(strict=False)
    if candidate == active or candidate in active.parents or active in candidate.parents:
        raise ValueError("Candidate and active model paths must be separate")
    _validate_candidate(candidate)
    manifest_digest = _sha256_file(candidate / "manifest.json")
    if not callable(approval_verifier):
        raise PermissionError("A trusted model-promotion approval verifier is required")
    try:
        verified = approval_verifier(approval, manifest_digest)
    except Exception as exc:
        raise PermissionError("Model-promotion approval verification failed") from exc
    if verified is not True:
        raise PermissionError("Model-promotion approval was not verified")
    active.parent.mkdir(parents=True, exist_ok=True)
    if candidate.stat().st_dev != active.parent.stat().st_dev:
        raise ValueError("Candidate and active model must be on the same filesystem")
    if active.exists() and not active.is_dir():
        raise ValueError("Active model path must be a directory")
    previous = active.with_name(active.name + ".previous")
    staging = Path(tempfile.mkdtemp(prefix=f".{active.name}.promotion-", dir=active.parent))
    backup_active = staging / "active"
    backup_previous = staging / "previous"
    try:
        try:
            if previous.exists():
                os.replace(previous, backup_previous)
            if active.exists():
                os.replace(active, backup_active)
            os.replace(candidate, active)
            if backup_active.exists():
                os.replace(backup_active, previous)
        except Exception as original_error:
            try:
                if active.exists() and not candidate.exists():
                    os.replace(active, candidate)
                if backup_active.exists() and not active.exists():
                    os.replace(backup_active, active)
                if backup_previous.exists() and not previous.exists():
                    os.replace(backup_previous, previous)
            except Exception as rollback_error:
                raise RuntimeError(
                    f"Model promotion rollback incomplete; recovery files retained at {staging}"
                ) from rollback_error
            raise original_error
        if backup_previous.exists():
            shutil.rmtree(backup_previous)
    finally:
        if staging.exists() and not any(staging.iterdir()):
            staging.rmdir()
