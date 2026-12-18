"""Pruning structurel pour le Transformer ORBE.

Pruning de tetes d'attention et de neurones FFN par magnitude.
Gain : reduction de params et de compute sans re-entrainement from scratch.

Reference : Lottery Ticket Hypothesis, structured pruning for transformers.

Usage : python prune.py --heads 2 --ff-ratio 0.5 --out artifacts/prune_report.json
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np

import transformer as tr


def prune_attention_heads(P, T, d, L, H, F, n_heads_keep):
    """Prune attention heads by zeroing the least important heads.

    Au lieu de supprimer des tetes (ce qui change la dimension),
    on met a zero les tetes les moins importantes. La forme des matrices
    est preservee (d, d), ce qui garde la compatibilite avec forward().
    """
    hd = d // H
    P2 = dict(P)
    report = {}
    for l in range(L):
        Wq = P[f"Wq_{l}"].copy()  # (d, d)
        Wk = P[f"Wk_{l}"].copy()
        Wv = P[f"Wv_{l}"].copy()
        Wo = P[f"Wo_{l}"].copy()  # (d, d)
        # score par tete
        scores = []
        for h in range(H):
            sl = slice(h * hd, (h + 1) * hd)
            score = float(np.linalg.norm(Wq[:, sl]))
            scores.append((h, score))
        scores.sort(key=lambda x: -x[1])
        keep_heads = set(h for h, _ in scores[:n_heads_keep])
        pruned_heads = [h for h in range(H) if h not in keep_heads]
        # zero out pruned heads
        for h in pruned_heads:
            sl = slice(h * hd, (h + 1) * hd)
            Wq[:, sl] = 0.0
            Wk[:, sl] = 0.0
            Wv[:, sl] = 0.0
            Wo[sl, :] = 0.0
        P2[f"Wq_{l}"] = Wq
        P2[f"Wk_{l}"] = Wk
        P2[f"Wv_{l}"] = Wv
        P2[f"Wo_{l}"] = Wo
        report[f"L{l}_heads"] = {
            "kept": sorted(keep_heads),
            "pruned": pruned_heads,
            "ratio": round(n_heads_keep / H, 4),
        }
    # H and F unchanged
    return P2, report, H


def prune_ffn(P, T, d, L, H, F, keep_ratio=0.5):
    """Prune FFN neurons by magnitude of W2 columns (output contribution)."""
    n_keep = max(1, int(F * keep_ratio))
    P2 = dict(P)
    report = {}
    for l in range(L):
        W1 = P[f"W1_{l}"]  # (d, F)
        b1 = P[f"b1_{l}"]  # (F,)
        W2 = P[f"W2_{l}"]  # (F, d)
        b2 = P[f"b2_{l}"]  # (d,)
        # score par neurone FFN = norme L2 de la ligne de W2 (contribution a la sortie)
        scores = np.linalg.norm(W2, axis=1)  # (F,)
        keep_idx = np.argsort(scores)[::-1][:n_keep]
        keep_idx = np.sort(keep_idx)
        W1_new = W1[:, keep_idx]  # (d, n_keep)
        b1_new = b1[keep_idx]
        W2_new = W2[keep_idx, :]  # (n_keep, d)
        # b2 unchanged
        P2[f"W1_{l}"] = W1_new
        P2[f"b1_{l}"] = b1_new
        P2[f"W2_{l}"] = W2_new
        # store pruned indices as separate (not in P for training)
        # (removed from P to avoid dtype issues in training)
        report[f"L{l}_ffn"] = {
            "F_orig": F,
            "F_new": n_keep,
            "ratio": round(keep_ratio, 4),
            "params_saved": int((F - n_keep) * (d + d)),
            "kept_indices": keep_idx.tolist(),
        }
    return P2, report, n_keep


def count_params(P):
    return sum(int(v.size) for v in P.values() if isinstance(v, np.ndarray) and not v.dtype == object)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--heads", type=int, default=2, help="nombre de tetes a garder (sur 4)")
    ap.add_argument("--ff-ratio", type=float, default=0.5, help="ratio de neurones FFN a garder")
    ap.add_argument("--out", type=Path, default=Path("artifacts/prune_report.json"))
    args = ap.parse_args()

    P, tok, meta = tr.load_npz(Path("artifacts/transformer.npz"))
    T, d, L, H, F = meta["T"], meta["d"], meta["L"], meta["H"], meta["F"]
    V = meta["V"]

    orig_params = count_params(P)
    print(f"Original: {orig_params} params, H={H}, F={F}")

    # prune heads
    P2, r_heads, nh = prune_attention_heads(P, T, d, L, H, F, args.heads)
    # prune ffn
    P3, r_ffn, nf = prune_ffn(P2, T, d, L, nh, F, args.ff_ratio)

    new_params = count_params(P3)
    print(f"Pruned: {new_params} params (reduction {1 - new_params/orig_params:.1%})")
    print(f"  heads: {H} -> {nh}")
    print(f"  ffn: {F} -> {nf}")

    report = {
        "original": {"params": orig_params, "H": H, "F": F},
        "pruned": {"params": new_params, "H": nh, "F": nf},
        "reduction": round(1 - new_params / orig_params, 4),
        "heads": r_heads,
        "ffn": r_ffn,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"saved {args.out}")


if __name__ == "__main__":
    main()