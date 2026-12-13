import numpy as np


def _validated_inputs(y, p):
    labels = np.asarray(y)
    probabilities = np.asarray(p, dtype=float)
    if (labels.ndim != 1 or labels.size == 0
            or np.issubdtype(labels.dtype, np.bool_)
            or not np.issubdtype(labels.dtype, np.number)
            or not np.isfinite(labels).all()
            or not np.equal(labels, np.floor(labels)).all()
            or not np.isin(labels, [0, 1, 2]).all()):
        raise ValueError("labels must be a non-empty vector of integer classes 0, 1, 2")
    if (probabilities.shape != (labels.size, 3)
            or not np.isfinite(probabilities).all()
            or np.any(probabilities < 0)
            or not np.allclose(probabilities.sum(axis=1), 1.0, atol=1e-5, rtol=1e-5)):
        raise ValueError("probabilities must be finite normalized rows with shape [n,3]")
    return labels.astype("int64"), probabilities


def expected_calibration_error(y, p, bins=10):
    y, p = _validated_inputs(y, p)
    if isinstance(bins, bool) or not isinstance(bins, int) or bins < 1:
        raise ValueError("bins must be a positive integer")
    conf = p.max(axis=1)
    pred = p.argmax(axis=1)
    ece = 0.0
    edges = np.linspace(0, 1, bins + 1)
    for index, (lo, hi) in enumerate(zip(edges[:-1], edges[1:])):
        mask = ((conf > lo) & (conf <= hi))
        if index == 0:
            mask |= conf == 0
        if mask.any():
            ece += mask.mean() * abs((pred[mask] == y[mask]).mean() - conf[mask].mean())
    return float(ece)


def report(y, p):
    y, p = _validated_inputs(y, p)
    predictions = p.argmax(axis=1)
    selected = np.clip(p[np.arange(len(y)), y], 1e-15, 1.0)
    matrix = np.zeros((3, 3), dtype="int64")
    np.add.at(matrix, (y, predictions), 1)
    return {
        "samples": int(len(y)),
        "accuracy": float(np.mean(predictions == y)),
        "log_loss": float(-np.log(selected).mean()),
        "ece": expected_calibration_error(y, p),
        "confusion_matrix": matrix.tolist(),
    }
