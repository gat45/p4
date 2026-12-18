"""Entraîne un Engram pour le Transformer P4 du firmware (V1024, d96, L3, T64).

Le Transformer P4 n'existe qu'en Q8 dans
`firmware/orbe-llm/main/transformer_q8.h`. Ce script relit cet en-tête
(déquantification Q8 par ligne, identique au runtime C), calcule les états
cachés réels avant la LayerNorm finale, puis entraîne l'Engram (table de
n-grams + gate + projection) comme résidu avant cette LayerNorm :

  x_mod = x + (gate(x) * table[hash(t-2..t)]) @ proj
  xf    = LayerNorm_finale(x_mod)
  logits = xf @ wte^T

Seul l'Engram est entraîné ; le Transformer reste figé. Le gradient analytique
est exact par rapport au calcul C (`orbe_engram.c` + `transformer_step.c`).

Usage (depuis lang-fr) :
  python train_engram_p4.py --out artifacts/engram_p4.npz
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import time
from pathlib import Path

import numpy as np

import bpe
import corpus_full as cf

ROOT = Path(__file__).resolve().parent.parent
HEADER = ROOT / "firmware" / "orbe-llm" / "main" / "transformer_q8.h"
TOKENIZER = ROOT / "lang-fr" / "artifacts" / "bpe_1024_full.json"

MAT_NAMES = ("wte", "wpe")
for _l in range(64):
    MAT_NAMES += (f"Wq_{_l}", f"Wk_{_l}", f"Wv_{_l}", f"Wo_{_l}", f"W1_{_l}", f"W2_{_l}")


def load_transformer_header(path: Path = HEADER):
    """Relit transformer_q8.h et retourne (P déquantifié, meta)."""
    text = path.read_text(encoding="ascii")
    meta = {k: int(v) for k, v in re.findall(r"#define TR_(\w+) (\d+)", text)}
    arrays = {}
    for m in re.finditer(
        r"static const (int8_t|float) (\w+)\[(\d+)\] = \{(.*?)\};", text, re.S
    ):
        typ, name, n, body = m.groups()
        vals = [x.strip() for x in body.replace("\n", " ").split(",") if x.strip()]
        if len(vals) != int(n):
            raise ValueError(f"{name}: {len(vals)} valeurs pour {n}")
        if typ == "int8_t":
            arrays[name] = np.array([int(v) for v in vals], dtype=np.int8).reshape(int(n))
        else:
            arrays[name] = np.array(
                [float(v.rstrip("f")) for v in vals], dtype=np.float32
            ).reshape(int(n))
    scalars = {
        name: np.float32(float(val.rstrip("f")))
        for name, val in re.findall(r"static const float (\w+)_SCALE = ([^;]+);", text)
    }
    V, T, d, L, H, HD, F = (
        meta["VOCAB"], meta["T"], meta["D"], meta["L"], meta["H"], meta["HD"], meta["F"]
    )
    if d != H * HD or L != 3:
        raise ValueError("dimensions Transformer P4 inattendues")

    def deq2(name):
        uname = name.upper()
        q = arrays[f"TR_{uname}"].astype(np.float32)
        s = arrays[f"TR_{uname}_SCALE"].astype(np.float32)
        if q.size % s.size != 0:
            raise ValueError(f"échelle ligne invalide pour {name}")
        q = q.reshape(s.size, q.size // s.size)
        return (q * s[:, None]).astype(np.float32)

    def deq1(name):
        uname = name.upper()
        q = arrays[f"TR_{uname}"].astype(np.float32)
        s = scalars[f"TR_{uname}"]
        return (q * s).astype(np.float32)

    P = {"wte": deq2("WTE"), "wpe": deq2("WPE")}
    for l in range(L):
        for n in ("Wq", "Wk", "Wv", "Wo", "W1", "W2"):
            P[f"{n}_{l}"] = deq2(f"{n}_{l}")
        for n in ("ln1g", "ln1b", "ln2g", "ln2b", "b1", "b2"):
            P[f"{n}_{l}"] = deq1(f"{n.upper()}_{l}")
    P["lnfg"] = deq1("LNFG")
    P["lnfb"] = deq1("LNFB")
    for k, v in P.items():
        if not np.isfinite(v).all():
            raise ValueError(f"poids non finis : {k}")
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    return P, meta, sha


def layernorm(x, g, b, eps=1e-5):
    mean = x.mean(axis=-1, keepdims=True)
    var = ((x - mean) ** 2).mean(axis=-1, keepdims=True)
    inv = 1.0 / np.sqrt(var + eps)
    xhat = (x - mean) * inv
    return xhat * g + b, xhat, inv


def forward_pre_ln(P, ids, meta):
    """États cachés avant la LayerNorm finale (même calcul que transformer_step.c)."""
    B, Tn = ids.shape
    d, L, H, hd, F = meta["D"], meta["L"], meta["H"], meta["HD"], meta["F"]
    x = (P["wte"][ids] + P["wpe"][np.arange(Tn)]).astype(np.float32)
    mask = np.triu(np.ones((Tn, Tn), dtype=bool), k=1)
    scale = 1.0 / math.sqrt(hd)
    for l in range(L):
        xh1, _, _ = layernorm(x, P[f"ln1g_{l}"], P[f"ln1b_{l}"])
        Q = xh1 @ P[f"Wq_{l}"]
        K = xh1 @ P[f"Wk_{l}"]
        Vv = xh1 @ P[f"Wv_{l}"]
        Qh = Q.reshape(B, Tn, H, hd).transpose(0, 2, 1, 3)
        Kh = K.reshape(B, Tn, H, hd).transpose(0, 2, 1, 3)
        Vh = Vv.reshape(B, Tn, H, hd).transpose(0, 2, 1, 3)
        scores = (Qh @ Kh.transpose(0, 1, 3, 2)) * scale
        scores = np.where(mask[None, None, :, :], -1e9, scores)
        mx = scores.max(axis=-1, keepdims=True)
        ex = np.exp(scores - mx)
        probs = ex / ex.sum(axis=-1, keepdims=True)
        attnh = probs @ Vh
        attn = attnh.transpose(0, 2, 1, 3).reshape(B, Tn, d)
        x1 = x + attn @ P[f"Wo_{l}"]
        xh2, _, _ = layernorm(x1, P[f"ln2g_{l}"], P[f"ln2b_{l}"])
        a = xh2 @ P[f"W1_{l}"] + P[f"b1_{l}"]
        r = np.where(a > 0, a, 0.0).astype(np.float32)
        x = x1 + r @ P[f"W2_{l}"] + P[f"b2_{l}"]
    return x.astype(np.float32)


def hash_ngram(tokens, table_size):
    h = 0
    for t in tokens:
        h = (h * 31 + int(t)) & 0xFFFFFFFF
    return h % table_size


def lookup_indices(tokens, table_size, ngram=3):
    """Index de table pour chaque position ; -1 si moins de ngram tokens."""
    B, Tn = tokens.shape
    idx = np.full((B, Tn), -1, dtype=np.int64)
    for b in range(B):
        for t in range(ngram - 1, Tn):
            idx[b, t] = hash_ngram(tokens[b, t - ngram + 1:t + 1], table_size)
    return idx


def init_engram(d, table_size, ngram, seed=0):
    rng = np.random.default_rng(seed)
    sc = 1.0 / math.sqrt(d)
    return {
        "engram_table": rng.normal(0, 0.01, (table_size, d)).astype(np.float32),
        "gate_W": rng.normal(0, sc, (d, d)).astype(np.float32),
        "gate_b": np.zeros(d, np.float32),
        "proj": rng.normal(0, sc, (d, d)).astype(np.float32),
    }


def _sigmoid(x):
    return 1.0 / (1.0 + np.exp(-np.clip(x, -30.0, 30.0)))


def engram_loss_grad(P, E, x, tokens, targets, table_size, ngram=3):
    """CE next-token avec résidu Engram avant la LayerNorm finale.

    x: (B, T, d) états cachés pré-LayerNorm du Transformer figé.
    tokens, targets: (B, T). Retourne (loss, grads) cohérents avec le C.
    """
    B, Tn, d = x.shape
    x = np.asarray(x, np.float32)
    idx = lookup_indices(tokens, table_size, ngram)
    valid = idx >= 0
    xv = x[valid]                       # (N, d)
    idx_v = idx[valid]                  # (N,)
    emb = E["engram_table"][idx_v]      # (N, d)
    pre = xv @ E["gate_W"] + E["gate_b"]
    gate = _sigmoid(pre)                # (N, d)
    u = gate * emb                      # (N, d)
    contrib = u @ E["proj"]             # (N, d)
    x_mod = x.copy()
    x_mod[valid] = xv + contrib

    xf, xfh, inv = layernorm(x_mod, P["lnfg"], P["lnfb"])
    logits = xf @ P["wte"].T            # (B, T, V)
    V = logits.shape[-1]
    flat = logits.reshape(-1, V)
    mx = flat.max(axis=1, keepdims=True)
    ex = np.exp(flat - mx)
    prob = ex / ex.sum(axis=1, keepdims=True)
    y = targets.reshape(-1)
    n = y.size
    loss = float(-np.log(np.maximum(prob[np.arange(n), y], 1e-30)).mean())

    dlogits = prob.copy()
    dlogits[np.arange(n), y] -= 1.0
    dlogits /= n
    dxf = dlogits.reshape(B, Tn, V) @ P["wte"]   # (B, T, d)

    # LayerNorm finale backward
    dxhat = dxf * P["lnfg"]
    mean_dxh = dxhat.mean(axis=-1, keepdims=True)
    mean_dxh_xh = (dxhat * xfh).mean(axis=-1, keepdims=True)
    dx_mod = inv * (dxhat - mean_dxh - xfh * mean_dxh_xh)

    d_out = dx_mod[valid]               # (N, d)
    dproj = u.T @ d_out
    du = d_out @ E["proj"].T
    dgate = du * emb
    demb = du * gate
    dpre = dgate * gate * (1.0 - gate)
    dgate_w = xv.T @ dpre
    dgate_b = dpre.sum(axis=0)
    dtable = np.zeros_like(E["engram_table"])
    np.add.at(dtable, idx_v, demb)
    grads = {
        "engram_table": dtable.astype(np.float32),
        "gate_W": dgate_w.astype(np.float32),
        "gate_b": dgate_b.astype(np.float32),
        "proj": dproj.astype(np.float32),
    }
    return loss, grads


def eval_bits(P, E, chunks, meta, table_size, ngram=3, batch=32):
    """Bits/token (log2) sur des chunks de tokens, avec ou sans Engram."""
    total = 0.0
    count = 0
    for start in range(0, len(chunks), batch):
        c = chunks[start:start + batch]
        tokens, targets = c[:, :-1], c[:, 1:]
        x = forward_pre_ln(P, tokens, meta)
        if E is not None:
            idx = lookup_indices(tokens, table_size, ngram)
            valid = idx >= 0
            if valid.any():
                idx_v = idx[valid]
                emb = E["engram_table"][idx_v]
                xv = x[valid]
                gate = _sigmoid(xv @ E["gate_W"] + E["gate_b"])
                x = x.copy()
                x[valid] = xv + (gate * emb) @ E["proj"]
        xf, _, _ = layernorm(x, P["lnfg"], P["lnfb"])
        logits = xf @ P["wte"].T
        flat = logits.reshape(-1, logits.shape[-1])
        mx = flat.max(axis=1, keepdims=True)
        logp = flat - mx - np.log(np.exp(flat - mx).sum(axis=1, keepdims=True))
        y = targets.reshape(-1)
        total += float(-logp[np.arange(len(y)), y].sum())
        count += len(y)
    return total / count / math.log(2.0)


def make_chunks(stream, T):
    usable = (len(stream) - 1) // T * T
    body = stream[:usable + 1]
    view = np.lib.stride_tricks.sliding_window_view(body, T + 1)[::T]
    return view.astype(np.int64)


def train_engram(P, E, chunks, meta, table_size, ngram=3, epochs=2, batch=32,
                 lr=1e-3, seed=0, log=None):
    rng = np.random.default_rng(seed + 99)
    names = ("engram_table", "gate_W", "gate_b", "proj")
    E = {k: np.asarray(E[k], np.float32).copy() for k in names}
    M = {k: np.zeros_like(E[k]) for k in names}
    Vv = {k: np.zeros_like(E[k]) for k in names}
    step = 0
    total_steps = max(1, ((len(chunks) + batch - 1) // batch) * epochs)
    warmup = min(100, max(5, total_steps // 10))
    for epoch in range(epochs):
        order = rng.permutation(len(chunks))
        epoch_loss = 0.0
        nb = 0
        for start in range(0, len(order), batch):
            idx = order[start:start + batch]
            c = np.asarray(chunks[idx], np.int64)
            tokens, targets = c[:, :-1], c[:, 1:]
            x = forward_pre_ln(P, tokens, meta)
            loss, grads = engram_loss_grad(P, E, x, tokens, targets, table_size, ngram)
            if not np.isfinite(loss) or any(not np.isfinite(g).all() for g in grads.values()):
                raise ValueError("perte ou gradient non fini")
            norm = math.sqrt(sum(float((g * g).sum()) for g in grads.values()))
            scale = 1.0 if norm <= 1.0 else 1.0 / norm
            step += 1
            if step < warmup:
                cur_lr = lr * step / float(warmup)
            else:
                prog = (step - warmup) / max(1, total_steps - warmup)
                cur_lr = lr * (0.1 + 0.9 * 0.5 * (1 + math.cos(math.pi * min(1.0, prog))))
            for k in names:
                g = grads[k] * scale
                M[k] = 0.9 * M[k] + 0.1 * g
                Vv[k] = 0.999 * Vv[k] + 0.001 * g * g
                E[k] -= cur_lr * (M[k] / (1 - 0.9 ** step)) / (
                    np.sqrt(Vv[k] / (1 - 0.999 ** step)) + 1e-8)
                E[k] = E[k].astype(np.float32)
            epoch_loss += loss
            nb += 1
        if log is not None:
            log(f"epoch {epoch + 1}/{epochs} loss={epoch_loss / max(1, nb):.4f}")
    return E


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--header", type=Path, default=HEADER)
    ap.add_argument("--tokenizer", type=Path, default=TOKENIZER)
    ap.add_argument("--stories", type=int, default=300)
    ap.add_argument("--epochs", type=int, default=3)
    ap.add_argument("--batch", type=int, default=32)
    ap.add_argument("--lr", type=float, default=1e-3)
    ap.add_argument("--T", type=int, default=64)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--table-size", type=int, default=4096)
    ap.add_argument("--ngram", type=int, default=3)
    ap.add_argument("--out", type=Path, default=Path("artifacts/engram_p4.npz"))
    args = ap.parse_args()

    start_time = time.monotonic()
    P, meta, header_sha = load_transformer_header(args.header)
    V, d, T = meta["VOCAB"], meta["D"], args.T
    tok = bpe.load(args.tokenizer)
    if int(tok["vocab_size"]) != V:
        raise ValueError(f"tokenizer V={tok['vocab_size']} != header V={V}")
    print(f"Transformer P4 relu : V={V} d={d} L={meta['L']} T_modele={meta['T']} "
          f"sha256={header_sha[:16]}", flush=True)

    stories, digest = cf.load_full()
    train_s, test_s = cf.split_full(stories)
    use_train = train_s[:args.stories]
    ids = []
    for s in use_train:
        ids.extend(bpe.encode(s, tok))
        ids.extend(bpe.encode("\n\n", tok))
    stream = np.asarray(ids, np.int64)
    tids = []
    for s in test_s:
        tids.extend(bpe.encode(s, tok))
        tids.extend(bpe.encode("\n\n", tok))
    test_stream = np.asarray(tids, np.int64)
    chunks = make_chunks(stream, T)
    test_chunks = make_chunks(test_stream, T)
    if len(chunks) == 0 or len(test_chunks) == 0:
        raise ValueError("chunks vides")
    print(f"train: {len(use_train)} recits, {len(stream)} tokens, {len(chunks)} chunks ; "
          f"test: {len(test_chunks)} chunks", flush=True)

    # Contrôle : déquantification fidèle au runtime (prompt de référence).
    prompt = np.array([[527, 374, 795]], np.int64)
    logits = None
    for n in range(1, 4):
        x = forward_pre_ln(P, prompt[:, :n], meta)
        xf, _, _ = layernorm(x, P["lnfg"], P["lnfb"])
        logits = xf @ P["wte"].T
    nxt = int(logits[0, -1].argmax())
    if nxt != 305:
        raise ValueError(f"contrôle Transformer P4 échoué : argmax={nxt}, attendu 305")
    print("contrôle transformer_q8.h : prompt Le petit chat -> 305 (ok)", flush=True)

    E = init_engram(d, args.table_size, args.ngram, args.seed)
    params = sum(int(v.size) for v in E.values())
    base_bits = eval_bits(P, None, test_chunks, meta, args.table_size, args.ngram)
    print(f"Engram: {params} parametres, d={d}, table={args.table_size}, "
          f"ngram={args.ngram}, V={V}", flush=True)
    print(f"test avant entrainement : sans Engram {base_bits:.5f} b/tok, "
          f"avec Engram initial {eval_bits(P, E, test_chunks, meta, args.table_size, args.ngram):.5f} b/tok",
          flush=True)

    E = train_engram(P, E, chunks, meta, args.table_size, args.ngram,
                     epochs=args.epochs, batch=args.batch, lr=args.lr,
                     seed=args.seed, log=lambda s: print(s, flush=True))
    engram_bits = eval_bits(P, E, test_chunks, meta, args.table_size, args.ngram)
    print(f"test apres entrainement : avec Engram {engram_bits:.5f} b/tok "
          f"(sans Engram {base_bits:.5f})", flush=True)

    out = args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    arrays = {k: np.asarray(v, np.float32) for k, v in E.items()}
    meta_out = {
        "table_size": args.table_size,
        "ngram": args.ngram,
        "d": d,
        "vocab": V,
        "seed": args.seed,
        "epochs": args.epochs,
        "batch": args.batch,
        "lr": args.lr,
        "stories": len(use_train),
        "train_chunks": int(len(chunks)),
        "test_chunks": int(len(test_chunks)),
        "corpus_sha256": digest,
        "transformer_header_sha256": header_sha,
        "tokenizer_sha256": hashlib.sha256(args.tokenizer.read_bytes()).hexdigest(),
        "test_bits_no_engram": base_bits,
        "test_bits_engram": engram_bits,
        "params": params,
    }
    arrays["meta"] = np.array(json.dumps(meta_out, separators=(",", ":")))
    np.savez_compressed(out, **arrays)
    print(f"saved {out} ({out.stat().st_size} octets) en "
          f"{time.monotonic() - start_time:.1f} s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
