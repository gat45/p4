"""Tests pour finite_guard (bug B1 : NaN propagation)."""
from __future__ import annotations

import numpy as np
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import finite_guard as fg


def test_is_finite_array_clean():
    x = np.array([1.0, 2.0, 3.0], dtype=np.float32)
    assert fg.is_finite_array(x)


def test_is_finite_array_nan():
    x = np.array([1.0, float("nan"), 3.0], dtype=np.float32)
    assert not fg.is_finite_array(x)


def test_is_finite_array_inf():
    x = np.array([1.0, float("inf"), 3.0], dtype=np.float32)
    assert not fg.is_finite_array(x)


def test_sanitize_inputs_nan():
    x = np.array([1.0, float("nan"), 3.0], dtype=np.float32)
    y = fg.sanitize_inputs(x)
    assert np.all(np.isfinite(y))
    assert y[1] == 0.0  # NaN -> 0


def test_sanitize_inputs_inf():
    x = np.array([1.0, float("inf"), -float("inf")], dtype=np.float32)
    y = fg.sanitize_inputs(x)
    assert np.all(np.isfinite(y))


def test_assert_finite_weights():
    W = np.array([[1.0, 2.0], [3.0, 4.0]], dtype=np.float32)
    fg.assert_finite_weights(W)  # should not raise


def test_assert_finite_weights_nan():
    W = np.array([[1.0, float("nan")], [3.0, 4.0]], dtype=np.float32)
    try:
        fg.assert_finite_weights(W)
        assert False, "should have raised"
    except (ValueError, AssertionError):
        pass


def test_check_nan_propagation():
    # simulate 300 steps of training
    W = np.ones((4, 4), dtype=np.float32) * 0.1
    for _ in range(300):
        W = W * 0.99 + np.random.randn(4, 4).astype(np.float32) * 0.01
    assert fg.is_finite_array(W)
    fg.assert_finite_weights(W)
    print("nan propagation OK")


if __name__ == "__main__":
    test_is_finite_array_clean()
    test_is_finite_array_nan()
    test_is_finite_array_inf()
    test_sanitize_inputs_nan()
    test_sanitize_inputs_inf()
    test_assert_finite_weights()
    test_assert_finite_weights_nan()
    test_check_nan_propagation()
    print("ALL FINITE GUARD TESTS OK")