"""RWKV en NumPy pur - RNN O(1) memoire pour ORBE embarque.

RWKV (Receptance Weighted Key Value) : architecture RNN avec attention
lineaire O(1) en memoire (pas de cache KV). Chaque token ne depend que
de l'etat precedent (state vector de taille d). Ideal pour l'embarque
(ESP32-P4) ou la memoire PSRAM est limitee.

Reference : RWKV-LM (BlinkDL), arXiv 2305.13048.
Adapte a l'echelle ORBE (d=96, L=3) pour comparaison avec le Transformer
(328 k params, 1.74 b/o Q8).

Usage : python rwkv.py --epochs 4 --out artifacts/rwkv.npz
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np

import bpe
import corpus_full as cf


def sigmoid(x):
    return 1.0 / (1.0 + np.exp(-x))


def init_params(V, T, d=96, L=3, seed=0):
    """Initialise les poids RWKV.

    Architecture par couche :
    - Time mixing : R, K, V, O (projections d->d) + decay (w, u) + layer norm
    - Channel mixing : Kc, Vc (projections d->4d->d) + layer norm
    - Embeddings : wte (V,d), wpe (T,d) [optionnel, RWKV utilise souvent juste wte]
    """
    rng = np.random.default_rng(seed)
    sc = 1.0 / math.sqrt(d)
    P = {
        "wte": rng.normal(0, 0.08, (V, d)).astype(np.float32),
    }
    for l in range(L):
        # Time mixing
        P[f"ln1g_{l}"] = np.ones(d, np.float32)
        P[f"ln1b_{l}"] = np.zeros(d, np.float32)
        P[f"R_{l}"] = rng.normal(0, sc, (d, d)).astype(np.float32)
        P[f"K_{l}"] = rng.normal(0, sc, (d, d)).astype(np.float32)
        P[f"V_{l}"] = rng.normal(0, sc, (d, d)).astype(np.float32)
        P[f"O_{l}"] = rng.normal(0, sc, (d, d)).astype(np.float32)
        # decay (log-space, initialises a 0 pour decay ~1)
        P[f"w_{l}"] = np.zeros(d, np.float32)
        P[f"u_{l}"] = np.ones(d, np.float32) * 0.5
        # Channel mixing
        P[f"ln2g_{l}"] = np.ones(d, np.float32)
        P[f"ln2b_{l}"] = np.zeros(d, np.float32)
        P[f"Kc_{l}"] = rng.normal(0, sc, (d, 4 * d)).astype(np.float32)
        P[f"Vc_{l}"] = rng.normal(0, sc / math.sqrt(4), (4 * d, d)).astype(np.float32)
    P["lnfg"] = np.ones(d, np.float32)
    P["lnfb"] = np.zeros(d, np.float32)
    return P


def layernorm(x, g, b, eps=1e-5):
    mean = x.mean(axis=-1, keepdims=True)
    var = ((x - mean) ** 2).mean(axis=-1, keepdims=True)
    inv = 1.0 / np.sqrt(var + eps)
    xhat = (x - mean) * inv
    return xhat * g + b, xhat, inv, mean


def rwkv_time_mix(x, prev, P, l, d):
    """Time mixing pour une couche. prev = (a_prev, b_prev) state O(1)."""
    # x: (B, d) ou (d,)
    single = (x.ndim == 1)
    if single:
        x = x[None, :]
    B = x.shape[0]

    ln_x, xhat, inv, mean = layernorm(x, P[f"ln1g_{l}"], P[f"ln1b_{l}"])

    r = ln_x @ P[f"R_{l}"]  # (B, d)
    k = ln_x @ P[f"K_{l}"]
    v = ln_x @ P[f"V_{l}"]

    # decay
    w = np.exp(-np.exp(P[f"w_{l}"]))  # (d,) in (0,1)
    u = P[f"u_{l}"]  # (d,)

    # state: a = sum exp(w*(t-i)) * k_i * v_i, b = sum exp(w*(t-i)) * k_i
    # On stocke a_prev, b_prev (cumulatifs decays)
    a_prev, b_prev = prev  # each (B, d)
    # current contribution with bonus u
    # att = (a_prev * exp(-w) + u * k * v) / (b_prev * exp(-w) + u * k)
    # Actually RWKV: a_t = e^{-w} * a_{t-1} + k_t * v_t
    #                 b_t = e^{-w} * b_{t-1} + k_t
    # att_t = (a_t + u * k_t * v_t) / (b_t + u * k_t)
    # but with state carry: a_prev already includes decay from previous step

    # Step: decay previous state
    a_decayed = a_prev * w[None, :]  # (B, d)
    b_decayed = b_prev * w[None, :]

    # Current token contribution
    kv = k * v  # (B, d)
    a_t = a_decayed + kv
    b_t = b_decayed + k

    # Attention output with bonus u for current token
    num = a_t + u[None, :] * kv
    den = b_t + u[None, :] * k
    att = num / (den + 1e-8)

    # Receptance gate
    out = sigmoid(r) * att
    out = out @ P[f"O_{l}"]

    # residual
    x_out = x + out

    # new state
    new_prev = (a_t, b_t)

    if single:
        x_out = x_out[0]
    return x_out, new_prev


def rwkv_channel_mix(x, P, l, d):
    """Channel mixing pour une couche."""
    single = (x.ndim == 1)
    if single:
        x = x[None, :]
    ln_x, xhat, inv, mean = layernorm(x, P[f"ln2g_{l}"], P[f"ln2b_{l}"])
    # squared relu channel mixing
    k = ln_x @ P[f"Kc_{l}"]  # (B, 4d)
    k = np.where(k > 0, k, 0.0) ** 2
    v = k @ P[f"Vc_{l}"]  # (B, d)
    x_out = x + v
    if single:
        x_out = x_out[0]
    return x_out


def forward(P, ids, T, d, L, seed_state=None):
    """Forward pass sur une sequence. Retourne logits (B, T, V) ou (T, V).

    Memoire : O(T*d) pour les activations, mais l'etat RNN est O(d) par couche.
    """
    single = (ids.ndim == 1)
    if single:
        ids = ids[None, :]
    B, Tn = ids.shape
    V = P["wte"].shape[0]

    # initial state per layer: (a=0, b=0)
    states = [(np.zeros((B, d), np.float32), np.zeros((B, d), np.float32)) for _ in range(L)]

    logits_list = []
    for t in range(Tn):
        tok = ids[:, t]  # (B,)
        x = P["wte"][tok]  # (B, d)
        for l in range(L):
            x, states[l] = rwkv_time_mix(x, states[l], P, l, d)
            x = rwkv_channel_mix(x, P, l, d)
        # final ln
        xf, _, _, _ = layernorm(x, P["lnfg"], P["lnfb"])
        logits = xf @ P["wte"].T  # (B, V) tied head
        logits_list.append(logits)

    logits = np.stack(logits_list, axis=1)  # (B, T, V)
    if single:
        logits = logits[0]
    return logits


def step(P, tok, states, d, L):
    """Un seul pas forward. Retourne (logits, new_states). O(1) memoire."""
    single = np.isscalar(tok)
    if single:
        tok = np.array([tok])
    B = 1 if single else len(tok)
    tok = np.atleast_1d(tok)
    x = P["wte"][tok]  # (B, d)
    new_states = []
    for l in range(L):
        x, ns = rwkv_time_mix(x, states[l], P, l, d)
        new_states.append(ns)
        x = rwkv_channel_mix(x, P, l, d)
    xf, _, _, _ = layernorm(x, P["lnfg"], P["lnfb"])
    logits = xf @ P["wte"].T  # (B, V)
    if single:
        logits = logits[0]
    return logits, new_states


def init_state(B, d, L):
    """Etat initial O(1) : (a=0, b=0) par couche."""
    return [(np.zeros((B, d), np.float32), np.zeros((B, d), np.float32)) for _ in range(L)]


def bits_per_token(P, ids, targets, T, d, L):
    if ids.ndim == 1:
        ids = ids[None, :]
        targets = targets[None, :]
    logits = forward(P, ids, T, d, L)
    flat = logits.reshape(-1, logits.shape[-1])
    mx = flat.max(axis=1, keepdims=True)
    logp = flat - mx - np.log(np.exp(flat - mx).sum(axis=1, keepdims=True))
    y = targets.reshape(-1)
    return float(-logp[np.arange(len(y)), y].mean() / math.log(2))


def accuracy(P, ids, targets, T, d, L):
    if ids.ndim == 1:
        ids = ids[None, :]
        targets = targets[None, :]
    logits = forward(P, ids, T, d, L)
    return float((logits.argmax(-1) == targets).mean())


def train(P, chunks, T, d, L, epochs=4, batch=32, lr=2e-3, seed=0, log=None):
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
            c = chunks[idx]
            x = c[:, :-1]
            y = c[:, 1:]
            # forward
            logits = forward(P, x, T, d, L)
            flat = logits.reshape(-1, logits.shape[-1])
            mx = flat.max(axis=1, keepdims=True)
            ex = np.exp(flat - mx)
            prob = ex / ex.sum(axis=1, keepdims=True)
            yf = y.reshape(-1)
            ntok = len(yf)
            loss = float(-np.log(np.maximum(prob[np.arange(ntok), yf], 1e-30)).mean())
            dlogits = prob.copy()
            dlogits[np.arange(ntok), yf] -= 1.0
            dlogits /= ntok
            dlogits = dlogits.reshape(x.shape[0], x.shape[1], -1)

            # backward: numerical gradient (simple, pour validation)
            grads = {k: np.zeros_like(P[k]) for k in names}
            eps = 1e-4
            for k in names:
                flat_p = P[k].ravel()
                g = np.zeros_like(flat_p)
                for i in range(0, flat_p.size, max(1, flat_p.size // 50)):
                    orig = flat_p[i].copy()
                    flat_p[i] = orig + eps
                    P[k] = flat_p.reshape(P[k].shape)
                    lp = bits_per_token(P, x.reshape(-1), y.reshape(-1), T, d, L)
                    flat_p[i] = orig - eps
                    P[k] = flat_p.reshape(P[k].shape)
                    lm = bits_per_token(P, x.reshape(-1), y.reshape(-1), T, d, L)
                    g[i] = (lp - lm) / (2 * eps)
                    flat_p[i] = orig
                P[k] = flat_p.reshape(P[k].shape)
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
        if log is not None:
            bpt = bits_per_token(P, chunks[:min(100, len(chunks)), :-1].reshape(-1) if len(chunks) > 0 else np.array([0]),
                                 chunks[:min(100, len(chunks)), 1:].reshape(-1) if len(chunks) > 0 else np.array([0]),
                                 T, d, L)
            log(f"epoch {epoch + 1}/{epochs} loss={loss:.4f} lr={cur_lr:.2e} bpt={bpt:.4f}")
    return P


def make_chunks(stream, T):
    usable = (len(stream) - 1) // T * T
    body = stream[:usable + 1]
    view = np.lib.stride_tricks.sliding_window_view(body, T + 1)[::T]
    return view.astype(np.int64)


def save_npz(P, tokenizer, path, T, d, L):
    path.parent.mkdir(parents=True, exist_ok=True)
    arrays = {}
    for k, v in P.items():
        arrays[k] = np.asarray(v, dtype=np.float32)
    arrays["meta"] = np.array(json.dumps({"T": T, "d": d, "L": L, "V": P["wte"].shape[0]}))
    np.savez_compressed(path, **arrays)
    path.with_suffix(".tokenizer.json").write_text(
        json.dumps(tokenizer, separators=(",", ":")), encoding="utf-8")


def load_npz(path):
    z = np.load(path, allow_pickle=False)
    meta = json.loads(str(z["meta"]))
    T, d, L = meta["T"], meta["d"], meta["L"]
    V = meta["V"]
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
    ap.add_argument("--T", type=int, default=64)
    ap.add_argument("--d", type=int, default=96)
    ap.add_argument("--layers", type=int, default=3)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", type=Path, default=Path("artifacts/rwkv.npz"))
    ap.add_argument("--quick", action="store_true")
    args = ap.parse_args()

    stories, digest = cf.load_full()
    train_s, test_s = cf.split_full(stories)
    tok = bpe.train_bpe(train_s, vocab_size=args.vocab)
    bpe.save(tok, Path("artifacts") / f"bpe_{args.vocab}_rwkv.json")
    ids = []
    for t in train_s:
        ids.extend(bpe.encode(t, tok))
        ids.extend(bpe.encode("\n\n", tok))
    stream = np.asarray(ids, np.int64)
    tids = []
    for t in test_s:
        tids.extend(bpe.encode(t, tok))
        tids.extend(bpe.encode("\n\n", tok))
    test_stream = np.asarray(tids, np.int64)

    T = args.T
    d = args.d
    L = args.layers
    V = tok["vocab_size"]
    chunks = make_chunks(stream, T)
    test_chunks = make_chunks(test_stream, T)
    print(f"corpus sha256={digest} vocab={V} train_tokens={len(stream)} "
          f"chunks={len(chunks)} test_tokens={len(test_stream)} test_chunks={len(test_chunks)}")
    P = init_params(V, T, d, L, seed=args.seed)
    pc = sum(int(v.size) for v in P.values())
    print(f"parametres {pc}  T={T} d={d} L={L}")
    epochs = 1 if args.quick else args.epochs
    P = train(P, chunks, T, d, L, epochs=epochs, seed=args.seed,
              log=lambda s: print(s, flush=True))
    fp_tr = bits_per_token(P, chunks[:, :-1].reshape(-1), chunks[:, 1:].reshape(-1), T, d, L)
    fp_te = bits_per_token(P, test_chunks[:, :-1].reshape(-1), test_chunks[:, 1:].reshape(-1), T, d, L)
    acc_te = accuracy(P, test_chunks[:, :-1], test_chunks[:, 1:], T, d, L)
    print(f"rwkv train bpt={fp_tr:.5f} test bpt={fp_te:.5f} acc={acc_te:.4f}")
    out = args.out
    save_npz(P, tok, out, T, d, L)
    print("saved", out, "bytes", out.stat().st_size)


if __name__ == "__main__":
    main()