import numpy as np
import pytest

from src.ensemble import choose_weights, soft_vote


def _probabilities():
    return [
        np.array([[0.7, 0.2, 0.1], [0.1, 0.2, 0.7]]),
        np.array([[0.6, 0.3, 0.1], [0.2, 0.2, 0.6]]),
        np.array([[0.8, 0.1, 0.1], [0.1, 0.3, 0.6]]),
    ]


def test_soft_vote_combines_three_models():
    result = soft_vote(_probabilities(), (0.4, 0.3, 0.3))
    assert result.shape == (2, 3)
    assert np.allclose(result.sum(axis=1), 1.0)


@pytest.mark.parametrize("weights", [
    (0.5, 0.5), (0.5, 0.3, 0.3), (0.5, -0.1, 0.6),
    (float("nan"), 0.5, 0.5), (True, 0.0, 0.0),
])
def test_soft_vote_rejects_invalid_weights(weights):
    with pytest.raises(ValueError, match="Weights"):
        soft_vote(_probabilities(), weights)


def test_soft_vote_rejects_missing_or_mismatched_model_output():
    with pytest.raises(ValueError):
        soft_vote(_probabilities()[:2])
    bad = _probabilities()
    bad[2] = np.ones((1, 3)) / 3
    with pytest.raises(ValueError, match="matching shapes"):
        soft_vote(bad)


def test_soft_vote_rejects_non_normalized_probabilities():
    bad = _probabilities()
    bad[0] = np.array([[0.8, 0.2, 0.2], [0.1, 0.2, 0.7]])
    with pytest.raises(ValueError, match="sum to one"):
        soft_vote(bad)


def test_choose_weights_requires_aligned_validation_data():
    with pytest.raises(ValueError, match="align"):
        choose_weights(np.array([0]), _probabilities())


def test_choose_weights_returns_simplex_weights():
    weights = choose_weights(np.array([0, 2]), _probabilities())
    assert len(weights) == 3
    assert all(value >= 0 for value in weights)
    assert np.isclose(sum(weights), 1.0)


@pytest.mark.parametrize("labels", [
    np.array([True, False]),
    np.array([0.0, 1.5]),
    np.array([0, 3]),
])
def test_choose_weights_rejects_invalid_class_labels(labels):
    with pytest.raises(ValueError, match="labels"):
        choose_weights(labels, _probabilities())
