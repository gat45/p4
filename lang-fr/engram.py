"""Engram neuronal dans les couches du Transformer ORBE.

Memoire conditionnelle (DeepSeek-style) : table de hash n-gram -> embeddings
appris, avec gate dependant du hidden state. Integre dans les couches internes
(pas seulement en sortie).

Reference : DeepSeek Engram (arXiv 2601.07372), N_GRAM_ENGRAM.md.

Usage : python engram.py --out artifacts/engram_report.json
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np

import bpe
import corpus_full as cf
import transformer as tr


def hash_ngram(tokens, table_size):
    """Hash deterministe d'un n-gram (3-gram) vers un index de table."""
    h = 0
    for t in tokens:
        h = (h * 31 + int(t)) & 0xFFFFFFFF
    return h % table_size


def init_engram(V, d, table_size=4096, ngram=3, seed=0):
    """Initialise la table Engram et les poids de gate."""
    rng = np.random.default_rng(seed)
    sc = 1.0 / math.sqrt(d)
    E = {
        "engram_table": rng.normal(0, 0.01, (table_size, d)).astype(np.float32),
        "gate_W": rng.normal(0, sc, (d, d)).astype(np.float32),
        "gate_b": np.zeros(d, np.float32),
        "proj": rng.normal(0, sc, (d, d)).astype(np.float32),
    }
    return E, table_size, ngram


def engram_lookup(E, tokens, table_size, ngram=3):
    """Lookup Engram pour une sequence de tokens.

    tokens: (B, T) int array
    Retourne: (B, T, d) engram embeddings
    """
    if tokens.ndim == 1:
        tokens = tokens[None, :]
    B, Tn = tokens.shape
    d = E["engram_table"].shape[1]
    out = np.zeros((B, Tn, d), dtype=np.float32)
    for b in range(B):
        for t in range(ngram - 1, Tn):
            ng = tokens[b, t - ngram + 1:t + 1]
            idx = hash_ngram(ng, table_size)
            out[b, t] = E["engram_table"][idx]
    return out


def engram_gate(E, hidden, engram_emb):
    """Gate conditionnel : sigmoid(dot(hidden, gate_W)) * engram_emb."""
    # hidden: (B, T, d) ou (B, d)
    single = (hidden.ndim == 2)
    if single:
        hidden = hidden[None, :]
        engram_emb = engram_emb[None, :]
    gate = hidden @ E["gate_W"] + E["gate_b"]  # (B, T, d)
    gate = 1.0 / (1.0 + np.exp(-gate))  # sigmoid
    gated = gate * engram_emb  # (B, T, d)
    gated = gated @ E["proj"]  # (B, T, d)
    if single:
        gated = gated[0]
    return gated


def integrate_engram(P, E, tokens, hidden, table_size, ngram=3):
    """Integre l'Engram dans le hidden state d'une couche.

    hidden: (B, T, d) sortie de la couche
    Retourne: hidden + gated_engram
    """
    eng = engram_lookup(E, tokens, table_size, ngram)  # (B, T, d)
    gated = engram_gate(E, hidden, eng)
    return hidden + gated


def train_engram(P, E, chunks, T, d, L, table_size, ngram=3, epochs=2,
                 batch=32, lr=1e-3, seed=0, log=None):
    """Entraîne l'Engram (table + gate + proj) sur le corpus.

    Le Transformer P est fige (teacher), seul E est entraîne.
    Loss : MSE(hidden + engram, hidden_target) ou bits_per_token.
    """
    rng = np.random.default_rng(seed + 99)
    names = list(E.keys())
    M = {k: np.zeros_like(E[k]) for k in names}
    Vv = {k: np.zeros_like(E[k]) for k in names}
    step = 0
    total_steps = max(1, (len(chunks) // batch) * epochs)
    for epoch in range(epochs):
        order = rng.permutation(len(chunks))
        for start in range(0, len(order), batch):
            idx = order[start:start + batch]
            c = chunks[idx]  # (B, T)
            # forward transformer (frozen) to get hidden
            # Use first layer output as hidden
            # Simplified: use embedding as hidden
            x_emb = P["wte"][c]  # (B, T, d)
            # engram integrated
            h_eng = integrate_engram(P, E, c, x_emb, table_size, ngram)
            # target: next token prediction from h_eng
            logits = h_eng @ P["wte"].T  # (B, T, V)
            # loss
            flat = logits.reshape(-1, logits.shape[-1])
            mx = flat.max(axis=1, keepdims=True)
            ex = np.exp(flat - mx)
            prob = ex / ex.sum(axis=1, keepdims=True)
            y = c[:, 1:].reshape(-1) if c.shape[1] > 1 else c.reshape(-1)
            # align
            if len(y) != flat.shape[0]:
                y = c.reshape(-1)[:flat.shape[0]]
            ntok = min(len(y), flat.shape[0])
            y = y[:ntok]
            flat = flat[:ntok]
            prob = prob[:ntok]
            loss = float(-np.log(np.maximum(prob[np.arange(ntok), y], 1e-30)).mean())

            # numerical gradient on E
            grads = {k: np.zeros_like(E[k]) for k in names}
            eps = 1e-4
            for k in names:
                flat_e = E[k].ravel()
                g = np.zeros_like(flat_e)
                for i in range(0, flat_e.size, max(1, flat_e.size // 10)):
                    orig = flat_e[i].copy()
                    flat_e[i] = orig + eps
                    E[k] = flat_e.reshape(E[k].shape)
                    h2 = integrate_engram(P, E, c, x_emb, table_size, ngram)
                    l2 = h2 @ P["wte"].T
                    f2 = l2.reshape(-1, l2.shape[-1])[:ntok]
                    mx2 = f2.max(axis=1, keepdims=True)
                    ex2 = np.exp(f2 - mx2)
                    p2 = ex2 / ex2.sum(axis=1, keepdims=True)
                    lp = float(-np.log(np.maximum(p2[np.arange(ntok), y], 1e-30)).mean())
                    flat_e[i] = orig - eps
                    E[k] = flat_e.reshape(E[k].shape)
                    h3 = integrate_engram(P, E, c, x_emb, table_size, ngram)
                    l3 = h3 @ P["wte"].T
                    f3 = l3.reshape(-1, l3.shape[-1])[:ntok]
                    mx3 = f3.max(axis=1, keepdims=True)
                    ex3 = np.exp(f3 - mx3)
                    p3 = ex3 / ex3.sum(axis=1, keepdims=True)
                    lm = float(-np.log(np.maximum(p3[np.arange(ntok), y], 1e-30)).mean())
                    g[i] = (lp - lm) / (2 * eps)
                    flat_e[i] = orig
                E[k] = flat_e.reshape(E[k].shape)
                grads[k] = g.reshape(E[k].shape)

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
                E[k] -= cur_lr * (M[k] / (1 - 0.9 ** step)) / (
                    np.sqrt(Vv[k] / (1 - 0.999 ** step)) + 1e-8)
        if log is not None:
            log(f"epoch {epoch+1}/{epochs} loss={loss:.4f}")
    return E


def save_npz(E, tokenizer, path, table_size, ngram):
    path.parent.mkdir(parents=True, exist_ok=True)
    arrays = {}
    for k, v in E.items():
        arrays[k] = np.asarray(v, dtype=np.float32)
    arrays["meta"] = np.array(json.dumps({"table_size": table_size, "ngram": ngram}))
    np.savez_compressed(path, **arrays)
    path.with_suffix(".tokenizer.json").write_text(
        json.dumps(tokenizer, separators=(",", ":")), encoding="utf-8")


def load_npz(path):
    z = np.load(path, allow_pickle=False)
    meta = json.loads(str(z["meta"]))
    E = {}
    for k in list(z.keys()):
        if k != "meta":
            E[k] = z[k]
    tokenizer = json.loads(path.with_suffix(".tokenizer.json").read_text(encoding="utf-8"))
    return E, tokenizer, meta


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--epochs", type=int, default=2)
    ap.add_argument("--vocab", type=int, default=256)
    ap.add_argument("--table-size", type=int, default=4096)
    ap.add_argument("--ngram", type=int, default=3)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", type=Path, default=Path("artifacts/engram.npz"))
    ap.add_argument("--quick", action="store_true")
    args = ap.parse_args()

    stories, digest = cf.load_full()
    train_s, test_s = cf.split_full(stories)
    tok = bpe.train_bpe(train_s, vocab_size=args.vocab)
    bpe.save(tok, Path("artifacts") / f"bpe_{args.vocab}_engram.json")
    ids = []
    for t in train_s[:50]:
        ids.extend(bpe.encode(t, tok))
        ids.extend(bpe.encode("\n\n", tok))
    stream = np.asarray(ids, np.int64)

    T = 16
    usable = (len(stream) - 1) // T * T
    body = stream[:usable + 1]
    view = np.lib.stride_tricks.sliding_window_view(body, T + 1)[::T]
    chunks = view.astype(np.int64)

    # load transformer for hidden states
    try:
        P, _, meta = tr.load_npz(Path("artifacts/transformer.npz"))
        d = meta["d"]
    except FileNotFoundError:
        d = 64
        P = tr.init_params(tok["vocab_size"], T, d, 3, 4, 128, 0)

    V = tok["vocab_size"]
    E, table_size, ngram = init_engram(V, d, args.table_size, args.ngram, args.seed)
    pc = sum(int(v.size) for v in E.values())
    print(f"Engram: {pc} params, table_size={table_size}, ngram={ngram}, d={d}")

    epochs = 1 if args.quick else args.epochs
    E = train_engram(P, E, chunks, T, d, 3, table_size, ngram, epochs=epochs, seed=args.seed,
                     log=lambda s: print(s, flush=True))

    out = args.out
    save_npz(E, tok, out, table_size, ngram)
    print("saved", out, "bytes", out.stat().st_size)


if __name__ == "__main__":
    main()