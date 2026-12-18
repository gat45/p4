"""Smoke tests pour les nouveaux modules (rwkv, jepa, engram, lowrank, prune)."""
from __future__ import annotations

import numpy as np
import bpe
import corpus_full as cf


def test_rwkv_forward():
    import rwkv
    stories, _ = cf.load_full()
    train_s, test_s = cf.split_full(stories)
    tok = bpe.train_bpe(train_s[:3], vocab_size=257)
    P = rwkv.init_params(tok["vocab_size"], 32, 64, 2, 0)
    ids = np.array([1, 2, 3, 4, 5], dtype=np.int64)
    logits = rwkv.forward(P, ids, 32, 64, 2)
    assert logits.shape == (5, tok["vocab_size"])
    state = rwkv.init_state(1, 64, 2)
    l, ns = rwkv.step(P, 1, state, 64, 2)
    assert l.shape == (tok["vocab_size"],)
    assert len(ns) == 2
    print("rwkv OK")


def test_jepa_encode():
    import jepa
    stories, _ = cf.load_full()
    train_s, test_s = cf.split_full(stories)
    tok = bpe.train_bpe(train_s[:3], vocab_size=257)
    P = jepa.init_encoder(tok["vocab_size"], 32, 2, 0)
    P_target = {k: v.copy() for k, v in P.items()}
    ids = np.array([[1, 2, 3, 4]], dtype=np.int64)
    z = jepa.encode(P, ids, 32, 2)
    assert z.shape == (1, 32)
    zp = jepa.predict(P, z)
    assert zp.shape == (1, 32)
    cs = jepa.coherence_score(P, ids[:, :2], ids[:, 2:], 32, 2)
    assert isinstance(cs, float)
    jepa.ema_update(P_target, P, 0.99)
    print("jepa OK")


def test_engram():
    import engram
    stories, _ = cf.load_full()
    train_s, test_s = cf.split_full(stories)
    tok = bpe.train_bpe(train_s[:3], vocab_size=257)
    E, ts, ng = engram.init_engram(tok["vocab_size"], 32, 1024, 3, 0)
    ids = np.array([[1, 2, 3, 4, 5]], dtype=np.int64)
    eng = engram.engram_lookup(E, ids, ts, ng)
    assert eng.shape == (1, 5, 32)
    gated = engram.engram_gate(E, np.zeros((1, 5, 32), dtype=np.float32), eng)
    assert gated.shape == (1, 5, 32)
    print("engram OK")


def test_lowrank_svd():
    import lowrank
    import numpy as np
    W = np.random.randn(32, 32).astype(np.float32)
    A, B, err = lowrank.svd_decompose(W, 8)
    assert A.shape == (32, 8)
    assert B.shape == (8, 32)
    assert err < 1.0
    print("lowrank OK")


def test_prune_ffn():
    import prune
    import transformer as tr
    import numpy as np
    P, tok, meta = None, None, None
    # use init_params
    P = tr.init_params(100, 16, 32, 2, 4, 64, 0)
    P2, report, nf = prune.prune_ffn(P, 16, 32, 2, 4, 64, 0.5)
    assert nf == 32
    assert P2["W1_0"].shape == (32, 32)
    print("prune OK")


if __name__ == "__main__":
    test_rwkv_forward()
    test_jepa_encode()
    test_engram()
    test_lowrank_svd()
    test_prune_ffn()
    print("ALL OK")