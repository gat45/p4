"""Correction Engram : gradient analytique verifie par differences finies."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import engram


def _small():
    rng = np.random.default_rng(3)
    P = {"wte": rng.normal(0, 0.2, (8, 4)).astype(np.float32)}
    E, ts, ng = engram.init_engram(8, 4, table_size=16, ngram=2, seed=1)
    return P, E, ts, ng


def test_analytic_gradients_match_finite_differences():
    P, E, ts, ng = _small()
    tokens = np.array([[1, 2, 3, 4]], np.int64)
    targets = np.array([[2, 3, 4, 5]], np.int64)
    loss, grads = engram.engram_loss_grad(P, E, tokens, targets, ts, ng)
    assert loss > 0 and np.isfinite(loss)
    eps = 1e-3
    rng = np.random.default_rng(0)
    for key in ("engram_table", "gate_W", "gate_b", "proj"):
        arr = E[key]
        flat = arr.ravel()
        idxs = rng.choice(flat.size, size=min(6, flat.size), replace=False)
        for i in idxs:
            orig = flat[i]
            flat[i] = orig + eps
            lp, _ = engram.engram_loss_grad(P, E, tokens, targets, ts, ng)
            flat[i] = orig - eps
            lm, _ = engram.engram_loss_grad(P, E, tokens, targets, ts, ng)
            flat[i] = orig
            num = (lp - lm) / (2 * eps)
            ana = grads[key].ravel()[i]
            assert abs(num - ana) < 2e-3 + 2e-2 * abs(num), (key, i, num, ana)


def test_train_engram_reduces_loss_and_handles_repeated_context():
    P, E, ts, ng = _small()
    chunks = np.array([[1, 2, 3, 4, 5]] * 4, np.int64)
    before, _ = engram.engram_loss_grad(P, E, chunks[:, :-1], chunks[:, 1:], ts, ng)
    E2 = engram.train_engram(P, E, chunks, 4, 4, 1, ts, ng, epochs=20, batch=4, lr=0.05, seed=0)
    after, _ = engram.engram_loss_grad(P, E2, chunks[:, :-1], chunks[:, 1:], ts, ng)
    assert after < before
    for k in E2:
        assert np.isfinite(E2[k]).all()


def test_invalid_shapes():
    P, E, ts, ng = _small()
    with pytest.raises(ValueError):
        engram.engram_loss_grad(P, E, np.array([1, 2]), np.array([2, 3]), ts, ng)
