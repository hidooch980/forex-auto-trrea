import numpy as np

def soft_vote(probabilities, weights=(1/3,1/3,1/3)):
    """Combine exactly three finite [n,3] probability matrices."""
    if not isinstance(probabilities, (list, tuple)) or len(probabilities) != 3:
        raise ValueError("Expected MLP, LSTM and XGBoost probabilities")
    try:
        if (isinstance(weights, (list, tuple))
                and any(isinstance(value, (bool, np.bool_)) for value in weights)):
            raise ValueError("Weights must be three finite non-negative values summing to one")
        raw_weights = np.asarray(weights)
        if raw_weights.shape != (3,) or np.issubdtype(raw_weights.dtype, np.bool_):
            raise ValueError("Weights must be three finite non-negative values summing to one")
        w = raw_weights.astype(float)
    except (TypeError, ValueError):
        raise ValueError("Weights must be three finite non-negative values summing to one") from None
    if not np.isfinite(w).all() or np.any(w < 0) or not np.isclose(w.sum(), 1):
        raise ValueError("Weights must be three finite non-negative values summing to one")
    arrays = [np.asarray(item, dtype=float) for item in probabilities]
    shape = arrays[0].shape
    if len(shape) != 2 or shape[0] == 0 or shape[1] != 3:
        raise ValueError("Each probability matrix must have non-empty shape [n,3]")
    for item in arrays:
        if item.shape != shape or not np.isfinite(item).all() or np.any(item < 0):
            raise ValueError("Probability matrices must have matching shapes and finite non-negative values")
        if not np.allclose(item.sum(axis=1), 1.0, atol=1e-5, rtol=1e-5):
            raise ValueError("Each probability row must sum to one")
    p = sum(wi*pi for wi, pi in zip(w, arrays))
    return p / p.sum(axis=1, keepdims=True)

def choose_weights(y, prob_list):
    """Small validation-only grid; never use test/holdout data here."""
    labels = np.asarray(y)
    if (labels.ndim != 1 or labels.size == 0
            or np.issubdtype(labels.dtype, np.bool_)
            or not np.issubdtype(labels.dtype, np.number)
            or not np.isfinite(labels).all()
            or not np.equal(labels, np.floor(labels)).all()
            or not np.isin(labels, [0, 1, 2]).all()):
        raise ValueError("Validation labels must be a non-empty vector of integer classes 0, 1, 2")
    if not isinstance(prob_list, (list, tuple)) or len(prob_list) != 3:
        raise ValueError("Expected three validation probability matrices")
    if any(np.asarray(item).shape != (labels.size, 3) for item in prob_list):
        raise ValueError("Validation labels and probability matrices must align")
    best, best_loss = (1/3,1/3,1/3), float("inf")
    candidates = [(a,b,1-a-b) for a in (0.2,0.4,0.6)
                  for b in (0.2,0.4,0.6) if 1-a-b >= 0.1]
    for w in candidates:
        p = soft_vote(prob_list, w)
        loss = -np.log(np.clip(p[np.arange(len(y)), y],1e-9,1)).mean()
        if loss < best_loss:
            best, best_loss = w, loss
    return best
