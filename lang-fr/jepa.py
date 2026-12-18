"""JEPA encodeur pour ORBE - prediction dans l'espace latent.

JEPA (Joint Embedding Predictive Architecture) : au lieu de predire des tokens,
predire des representations abstraites dans l'espace latent. Encodeur EMA
(teacher) + encodeur (student) + predictive head.

Reference : T-JEPA (self-supervised-text-jepa), LLM-JEPA (arXiv 2509.14252),
LeCun JEPA.

Usage : python jepa.py --epochs 4 --out artifacts/jepa_encoder.npz
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np

import bpe
import corpus_full as cf


def gelu(x):
    return 0.5 * x * (1.0 + np.tanh(np.sqrt(2.0 / np.pi) * (x + 0.044715 * x ** 3)))


def init_encoder(V, d=64, L=2, seed=0):
    """Encodeur JEPA compact : embedding + L couches MLP + projection latente."""
    rng = np.random.default_rng(seed)
    sc = 1.0 / math.sqrt(d)
    P = {
        "wte": rng.normal(0, 0.08, (V, d)).astype(np.float32),
        "wpe": rng.normal(0, 0.08, (32, d)).astype(np.float32),
    }
    for l in range(L):
        P[f"ln1g_{l}"] = np.ones(d, np.float32)
        P[f"ln1b_{l}"] = np.zeros(d, np.float32)
        P[f"W1_{l}"] = rng.normal(0, sc, (d, 2 * d)).astype(np.float32)
        P[f"b1_{l}"] = np.zeros(2 * d, np.float32)
        P[f"W2_{l}"] = rng.normal(0, sc, (2 * d, d)).astype(np.float32)
        P[f"b2_{l}"] = np.zeros(d, np.float32)
    # projection vers l'espace latent (z_dim)
    z_dim = d
    P["proj"] = rng.normal(0, sc, (d, z_dim)).astype(np.float32)
    P["proj_b"] = np.zeros(z_dim, np.float32)
    # predictive head: context -> predicted target (latent)
    P["pred_W"] = rng.normal(0, sc, (z_dim, z_dim)).astype(np.float32)
    P["pred_b"] = np.zeros(z_dim, np.float32)
    return P


def layernorm(x, g, b, eps=1e-5):
    mean = x.mean(axis=-1, keepdims=True)
    var = ((x - mean) ** 2).mean(axis=-1, keepdims=True)
    inv = 1.0 / np.sqrt(var + eps)
    xhat = (x - mean) * inv
    return xhat * g + b


def encode(P, ids, d, L, z_dim=None):
    """Encode une sequence d'ids en representation latente (B, z_dim)."""
    if z_dim is None:
        z_dim = d
    if ids.ndim == 1:
        ids = ids[None, :]
    B, Tn = ids.shape
    Tn = min(Tn, 32)
    ids = ids[:, :Tn]
    x = P["wte"][ids] + P["wpe"][np.arange(Tn)]  # (B, T, d)
    for l in range(L):
        # ln1 + ffn (residual)
        h = layernorm(x, P[f"ln1g_{l}"], P[f"ln1b_{l}"])
        a = h @ P[f"W1_{l}"] + P[f"b1_{l}"]
        a = gelu(a)
        y = a @ P[f"W2_{l}"] + P[f"b2_{l}"]
        x = x + y
    # mean pool over time
    pooled = x.mean(axis=1)  # (B, d)
    # project to latent
    z = pooled @ P["proj"] + P["proj_b"]  # (B, z_dim)
    return z


def predict(P, z_context):
    """Predictive head : context latent -> predicted target latent."""
    return z_context @ P["pred_W"] + P["pred_b"]


def ema_update(P_target, P_online, tau=0.99):
    """Mise a jour EMA du target encoder."""
    for k in P_target:
        if k in P_online:
            P_target[k] = (tau * P_target[k] + (1 - tau) * P_online[k]).astype(np.float32)


def coherence_score(P, ids_context, ids_target, d, L):
    """Score de coherence entre contexte et cible (cosine similarity)."""
    z_ctx = encode(P, ids_context, d, L)
    z_tgt = encode(P, ids_target, d, L)
    z_pred = predict(P, z_ctx)
    # cosine similarity
    pred_n = z_pred / (np.linalg.norm(z_pred, axis=-1, keepdims=True) + 1e-8)
    tgt_n = z_tgt / (np.linalg.norm(z_tgt, axis=-1, keepdims=True) + 1e-8)
    cos = (pred_n * tgt_n).sum(axis=-1)
    return float(cos.mean())


def train(P, P_target, chunks, T, d, L, epochs=4, batch=32, lr=1e-3, seed=0, log=None):
    """Entraînement JEPA : predire la representation latente de la cible
    a partir du contexte (masquage de la deuxieme moitie)."""
    rng = np.random.default_rng(seed + 99)
    names = list(P.keys())
    M = {k: np.zeros_like(P[k]) for k in names}
    Vv = {k: np.zeros_like(P[k]) for k in names}
    step = 0
    total_steps = max(1, (len(chunks) // batch) * epochs)
    for epoch in range(epochs):
        order = rng.permutation(len(chunks))
        for start in range(0, len(order), batch):
            idx = order[start:start + batch]
            c = chunks[idx]  # (B, T)
            # context = premiere moitie, target = deuxieme moitie
            half = c.shape[1] // 2
            ctx = c[:, :half]
            tgt = c[:, half:]

            # encode context (online) and target (target, no grad)
            z_ctx = encode(P, ctx, d, L)
            with np.errstate(all="ignore"):
                z_tgt = encode(P_target, tgt, d, L)
            z_pred = predict(P, z_ctx)

            # loss = MSE(z_pred, z_tgt) + variance regularization (eviter collapse)
            diff = z_pred - z_tgt
            loss_mse = float((diff ** 2).mean())
            # variance reg: encourage variance in predictions
            var_pred = z_pred.var(axis=0).mean()
            loss = loss_mse - 0.01 * float(var_pred)  # maximize variance

            # gradients (numerical, simple)
            grads = {k: np.zeros_like(P[k]) for k in names}
            eps = 1e-4
            for k in names:
                flat = P[k].ravel()
                g = np.zeros_like(flat)
                for i in range(0, flat.size, max(1, flat.size // 20)):
                    orig = flat[i].copy()
                    flat[i] = orig + eps
                    P[k] = flat.reshape(P[k].shape)
                    zp = predict(P, encode(P, ctx, d, L))
                    lp = float(((zp - z_tgt) ** 2).mean())
                    flat[i] = orig - eps
                    P[k] = flat.reshape(P[k].shape)
                    zm = predict(P, encode(P, ctx, d, L))
                    lm = float(((zm - z_tgt) ** 2).mean())
                    g[i] = (lp - lm) / (2 * eps)
                    flat[i] = orig
                P[k] = flat.reshape(P[k].shape)
                grads[k] = g.reshape(P[k].shape)

            norm = math.sqrt(sum(float((g * g).sum()) for g in grads.values()))
            scale = 1.0 if norm <= 1.0 else 1.0 / norm
            step += 1
            if step < 100:
                cur_lr = lr * step / 100.0
            else:
                prog = (step - 100) / max(1, total_steps - 100)
                cur_lr = lr * (0.1 + 0.9 * 0.5 * (1 + math.cos(math.pi * min(1.0, prog))))
            for k in names:
                g = grads[k] * scale
                M[k] = 0.9 * M[k] + 0.1 * g
                Vv[k] = 0.999 * Vv[k] + 0.001 * g * g
                P[k] -= cur_lr * (M[k] / (1 - 0.9 ** step)) / (
                    np.sqrt(Vv[k] / (1 - 0.999 ** step)) + 1e-8)
            # EMA update target
            ema_update(P_target, P, tau=0.99)
        if log is not None:
            cs = coherence_score(P, chunks[:min(50, len(chunks)), :half],
                                 chunks[:min(50, len(chunks)), half:], d, L)
            log(f"epoch {epoch+1}/{epochs} loss={loss:.4f} coherence={cs:.4f}")
    return P, P_target


def save_npz(P, tokenizer, path, d, L):
    path.parent.mkdir(parents=True, exist_ok=True)
    arrays = {}
    for k, v in P.items():
        arrays[k] = np.asarray(v, dtype=np.float32)
    arrays["meta"] = np.array(json.dumps({"d": d, "L": L, "V": P["wte"].shape[0]}))
    np.savez_compressed(path, **arrays)
    path.with_suffix(".tokenizer.json").write_text(
        json.dumps(tokenizer, separators=(",", ":")), encoding="utf-8")


def load_npz(path):
    z = np.load(path, allow_pickle=False)
    meta = json.loads(str(z["meta"]))
    d, L = meta["d"], meta["L"]
    P = {}
    for k in list(z.keys()):
        if k != "meta":
            P[k] = z[k]
    tokenizer = json.loads(path.with_suffix(".tokenizer.json").read_text(encoding="utf-8"))
    return P, tokenizer, meta


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--epochs", type=int, default=4)
    ap.add_argument("--vocab", type=int, default=512)
    ap.add_argument("--d", type=int, default=64)
    ap.add_argument("--layers", type=int, default=2)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", type=Path, default=Path("artifacts/jepa_encoder.npz"))
    ap.add_argument("--quick", action="store_true")
    args = ap.parse_args()

    stories, digest = cf.load_full()
    train_s, test_s = cf.split_full(stories)
    tok = bpe.train_bpe(train_s, vocab_size=args.vocab)
    bpe.save(tok, Path("artifacts") / f"bpe_{args.vocab}_jepa.json")
    ids = []
    for t in train_s:
        ids.extend(bpe.encode(t, tok))
        ids.extend(bpe.encode("\n\n", tok))
    stream = np.asarray(ids, np.int64)

    T = 32
    d = args.d
    L = args.layers
    V = tok["vocab_size"]
    # chunks of size T
    usable = (len(stream) - 1) // T * T
    body = stream[:usable + 1]
    view = np.lib.stride_tricks.sliding_window_view(body, T + 1)[::T]
    chunks = view.astype(np.int64)
    print(f"corpus sha256={digest} vocab={V} train_tokens={len(stream)} chunks={len(chunks)}")

    P = init_encoder(V, d, L, seed=args.seed)
    P_target = {k: v.copy() for k, v in P.items()}
    pc = sum(int(v.size) for v in P.values())
    print(f"parametres {pc}  d={d} L={L}")

    epochs = 1 if args.quick else args.epochs
    P, P_target = train(P, P_target, chunks, T, d, L, epochs=epochs, seed=args.seed,
                        log=lambda s: print(s, flush=True))

    # coherence score on test
    tids = []
    for t in test_s[:5]:
        tids.extend(bpe.encode(t, tok))
        tids.extend(bpe.encode("\n\n", tok))
    test_stream = np.asarray(tids, np.int64)
    usable_t = (len(test_stream) - 1) // T * T
    if usable_t > 0:
        body_t = test_stream[:usable_t + 1]
        view_t = np.lib.stride_tricks.sliding_window_view(body_t, T + 1)[::T]
        test_chunks = view_t.astype(np.int64)
        half = T // 2
        cs = coherence_score(P, test_chunks[:, :half], test_chunks[:, half:], d, L)
        print(f"coherence (test): {cs:.4f}")

    out = args.out
    save_npz(P, tok, out, d, L)
    print("saved", out, "bytes", out.stat().st_size)


if __name__ == "__main__":
    main()