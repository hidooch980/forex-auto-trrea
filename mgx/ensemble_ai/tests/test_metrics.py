import numpy as np
import pytest

from src.metrics import expected_calibration_error, report


def _valid():
    return np.array([0, 1, 2]), np.array([
        [0.8, 0.1, 0.1],
        [0.1, 0.8, 0.1],
        [0.1, 0.1, 0.8],
    ])


def test_report_returns_finite_metrics_for_valid_probabilities():
    y, p = _valid()
    result = report(y, p)
    assert result["samples"] == 3
    assert result["accuracy"] == 1.0
    assert result["log_loss"] >= 0
    assert 0 <= result["ece"] <= 1
    assert len(result["confusion_matrix"]) == 3


@pytest.mark.parametrize("bad", [
    np.array([[0.8, 0.1, 0.2]] * 3),
    np.array([[np.nan, 0.0, 1.0]] * 3),
    np.array([[-0.1, 0.6, 0.5]] * 3),
    np.array([[0.2, 0.2, 0.2]] * 3),
])
def test_report_rejects_invalid_probability_distributions(bad):
    y, _ = _valid()
    with pytest.raises(ValueError, match="probabilities"):
        report(y, bad)


@pytest.mark.parametrize("labels", [
    np.array([0, 1, 4]),
    np.array([False, True, False]),
    np.array([0.0, 1.5, 2.0]),
])
def test_report_rejects_invalid_labels(labels):
    _, p = _valid()
    with pytest.raises(ValueError, match="labels"):
        report(labels, p)


def test_ece_rejects_invalid_bin_count():
    y, p = _valid()
    with pytest.raises(ValueError, match="bins"):
        expected_calibration_error(y, p, bins=True)
