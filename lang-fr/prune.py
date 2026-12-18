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
    """Prune attention heads by magnitude of Wq rows.

    Garde les n_heads_keep tetes avec la plus grande norme L2 de Wq.
    Reconstruit Wq/Wk/Wv/Wo avec les tetes restantes.
    """
    hd = d // H
    P2 = dict(P)
    report = {}
    for l in range(L):
        Wq = P[f"Wq_{l}"]  # (d, d)
        # score par tete = norme L2 des lignes correspondantes
        scores = []
        for h in range(H):
            sl = slice(h * hd, (h + 1) * hd)
            # norme des colonnes de Wq pour cette tete
            score = float(np.linalg.norm(Wq[:, sl]))
            scores.append((h, score))
        scores.sort(key=lambda x: -x[1])
        keep_heads = sorted([h for h, _ in scores[:n_heads_keep]])
        # reconstruire
        Wq_new = np.zeros((d, n_heads_keep * hd), dtype=np.float32)
        Wk_new = np.zeros((d, n_heads_keep * hd), dtype=np.float32)
        Wv_new = np.zeros((d, n_heads_keep * hd), dtype=np.float32)
        Wo_new = np.zeros((n_heads_keep * hd, d), dtype=np.float32)
        for new_h, old_h in enumerate(keep_heads):
            sl_old = slice(old_h * hd, (old_h + 1) * hd)
            sl_new = slice(new_h * hd, (new_h + 1) * hd)
            Wq_new[:, sl_new] = Wq[:, sl_old]
            Wk_new[:, sl_new] = P[f"Wk_{l}"][:, sl_old]
            Wv_new[:, sl_new] = P[f"Wv_{l}"][:, sl_old]
            Wo_new[sl_new, :] = P[f"Wo_{l}"][sl_old, :]
        # update params (note: d change -> on garde d mais H change)
        # Pour simplicite, on stocke dans des cles speciales
        P2[f"Wq_{l}"] = Wq_new  # (d, n_heads_keep*hd)
        P2[f"Wk_{l}"] = Wk_new
        P2[f"Wv_{l}"] = Wv_new
        P2[f"Wo_{l}"] = Wo_new
        P2[f"_pruned_heads_{l}"] = np.array(keep_heads)
        report[f"L{l}_heads"] = {
            "kept": keep_heads,
            "pruned": [h for h in range(H) if h not in keep_heads],
            "ratio": round(n_heads_keep / H, 4),
        }
    return P2, report, n_heads_keep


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
        P2[f"_pruned_ffn_{l}"] = np.array(keep_idx)
        report[f"L{l}_ffn"] = {
            "F_orig": F,
            "F_new": n_keep,
            "ratio": round(keep_ratio, 4),
            "params_saved": int((F - n_keep) * (d + d)),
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