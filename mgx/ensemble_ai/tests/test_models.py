import numpy as np
import pytest

from src.models import sequences


def test_sequences_returns_aligned_windows_and_end_indices():
    x = np.arange(12, dtype=float).reshape(6, 2)
    y = np.array([0, 1, 2, 0, 1, 2])
    sx, sy, idx = sequences(x, y, length=3)
    assert sx.shape == (4, 3, 2)
    assert sy.tolist() == [2, 0, 1, 2]
    assert idx.tolist() == [2, 3, 4, 5]


def test_sequences_returns_typed_empty_arrays_when_too_short():
    x = np.ones((2, 3), dtype=float)
    y = np.array([0, 1])
    sx, sy, idx = sequences(x, y, length=3)
    assert sx.shape == (0, 3, 3)
    assert sy.shape == (0,)
    assert idx.shape == (0,)


def test_sequences_skips_non_finite_feature_windows():
    x = np.array([[1.0], [np.nan], [3.0], [4.0]])
    y = np.array([0, 1, 2, 0])
    sx, sy, idx = sequences(x, y, length=2)
    assert idx.tolist() == [3]
    assert sy.tolist() == [0]


@pytest.mark.parametrize("x,y,length", [
    (np.ones(3), np.array([0, 1, 2]), 2),
    (np.ones((3, 2)), np.array([[0], [1], [2]]), 2),
    (np.ones((3, 2)), np.array([0, 1]), 2),
    (np.ones((3, 2)), np.array([0, 1, 3]), 2),
    (np.ones((3, 2)), np.array([False, True, False]), 2),
    (np.ones((3, 2)), np.array([0, 1, 2]), 0),
])
def test_sequences_rejects_invalid_shapes_labels_or_length(x, y, length):
    with pytest.raises(ValueError):
        sequences(x, y, length=length)
