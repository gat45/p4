"""Facteurs de rang (low-rank) pour le Transformer ORBE.

Decompose les matrices de poids W (d, d) en A (d, r) + B (r, d) avec r << d.
Gain : 2*r*d params au lieu de d*d (pour r=16, d=96 : 3072 vs 9216 = -67 %).

Reference : DeRS (arXiv 2503.01359), Meta Expert (arXiv 2610.27598).

Usage : python lowrank.py --rank 16 --out artifacts/lowrank_report.json
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np

import transformer as tr


def svd_decompose(W, r):
    """SVD tronquee : W (m, n) -> A (m, r), B (r, n)."""
    U, s, Vt = np.linalg.svd(W.astype(np.float64), full_matrices=False)
    A = (U[:, :r] * s[:r]).astype(np.float32)  # (m, r)
    B = Vt[:r, :].astype(np.float32)  # (r, n)
    # reconstruction
    W_rec = A @ B
    err = np.abs(W - W_rec).mean()
    return A, B, err


def apply_lowrank(P, T, d, L, H, F, r=16, targets=None):
    """Applique la decomposition low-rank aux matrices Wq/Wk/Wv/Wo de chaque couche.

    Retourne un nouveau P avec les matrices decomposees stockees comme A,B.
    Les autres poids (W1, W2, embeddings, norms) sont conserves.
    """
    if targets is None:
        targets = ["Wq", "Wk", "Wv", "Wo"]
    P2 = dict(P)
    report = {}
    for l in range(L):
        for name in targets:
            key = f"{name}_{l}"
            W = P[key]  # (d, d)
            A, B, err = svd_decompose(W, r)
            P2[key + "_A"] = A
            P2[key + "_B"] = B
            # garder l'original pour reference
            P2[key + "_orig"] = W.copy()
            report[f"L{l}_{name}"] = {
                "shape": list(W.shape),
                "rank": r,
                "params_orig": int(W.size),
                "params_lr": int(A.size + B.size),
                "compression": round(1 - (A.size + B.size) / W.size, 4),
                "recon_error_mean": round(float(err), 6),
            }
    return P2, report


def reconstruct(P, T, d, L, H, F, r=16):
    """Reconstruit les matrices low-rank en matrices denses pour forward."""
    Pd = {}
    for k, v in P.items():
        if k.endswith("_A"):
            base = k[:-2]  # e.g. Wq_0
            Bkey = base + "_B"
            if Bkey in P:
                Pd[base] = (P[k] @ P[Bkey]).astype(np.float32)
            else:
                Pd[k] = v
        elif k.endswith("_B") or k.endswith("_orig"):
            continue
        else:
            Pd[k] = v
    return Pd


def finetune_lowrank(P, chunks, T, d, L, H, F, r=16, epochs=2, batch=32,
                     lr=1e-4, seed=0, log=None):
    """Fine-tune les facteurs A,B pour recuperer la qualite perdue par la SVD."""
    # Reconstruire en dense pour l'entraînement (plus simple)
    Pd = reconstruct(P, T, d, L, H, F, r)
    names = list(Pd.keys())
    # on ne fine-tune que les matrices decomposees
    lr_keys = []
    for l in range(L):
        for name in ["Wq", "Wk", "Wv", "Wo"]:
            lr_keys.append(f"{name}_{l}")
    # init facteurs depuis SVD
    for l in range(L):
        for name in ["Wq", "Wk", "Wv", "Wo"]:
            key = f"{name}_{l}"
            A, B, _ = svd_decompose(Pd[key], r)
            Pd[key + "_A"] = A
            Pd[key + "_B"] = B
    # training sur les facteurs (via reconstruction dense)
    M = {k: np.zeros_like(Pd[k]) for k in lr_keys}
    Vv = {k: np.zeros_like(Pd[k]) for k in lr_keys}
    rng = np.random.default_rng(seed + 99)
    step = 0
    total_steps = max(1, (len(chunks) // batch) * epochs)
    for epoch in range(epochs):
        order = rng.permutation(len(chunks))
        for start in range(0, len(order), batch):
            idx = order[start:start + batch]
            c = chunks[idx]
            x = c[:, :-1]; y = c[:, 1:]
            # reconstruct dense from current factors
            for l in range(L):
                for name in ["Wq", "Wk", "Wv", "Wo"]:
                    key = f"{name}_{l}"
                    Pd[key] = (Pd[key + "_A"] @ Pd[key + "_B"]).astype(np.float32)
            loss, grads = tr.loss_and_grad(Pd, x, y, T, d, L, H, F)
            # gradient flows to factors via chain rule: dL/dA = dL/dW @ B^T, dL/dB = A^T @ dL/dW
            for l in range(L):
                for name in ["Wq", "Wk", "Wv", "Wo"]:
                    key = f"{name}_{l}"
                    gW = grads[key]
                    A = Pd[key + "_A"]
                    B = Pd[key + "_B"]
                    gA = gW @ B.T
                    gB = A.T @ gW
                    # clip
                    for g in (gA, gB):
                        n = np.linalg.norm(g)
                        if n > 1.0:
                            g /= n
                    step += 1
                    cur_lr = lr if step > 100 else lr * step / 100.0
                    M[key + "_A"] = 0.9 * M[key + "_A"] + 0.1 * gA
                    M[key + "_B"] = 0.9 * M[key + "_B"] + 0.1 * gB
                    Vv[key + "_A"] = 0.999 * Vv[key + "_A"] + 0.001 * gA * gA
                    Vv[key + "_B"] = 0.999 * Vv[key + "_B"] + 0.001 * gB * gB
                    Pd[key + "_A"] -= cur_lr * M[key + "_A"] / (np.sqrt(Vv[key + "_A"]) + 1e-8)
                    Pd[key + "_B"] -= cur_lr * M[key + "_B"] / (np.sqrt(Vv[key + "_B"]) + 1e-8)
        if log is not None:
            # reconstruct for eval
            for l in range(L):
                for name in ["Wq", "Wk", "Wv", "Wo"]:
                    key = f"{name}_{l}"
                    Pd[key] = (Pd[key + "_A"] @ Pd[key + "_B"]).astype(np.float32)
            bpt = tr.bits_per_token(Pd, chunks[:min(100, len(chunks)), :-1],
                                    chunks[:min(100, len(chunks)), 1:], T, d, L, 4, F)
            log(f"lowrank ft epoch {epoch+1}/{epochs} bpt={bpt:.4f}")
    # final reconstruct
    for l in range(L):
        for name in ["Wq", "Wk", "Wv", "Wo"]:
            key = f"{name}_{l}"
            Pd[key] = (Pd[key + "_A"] @ Pd[key + "_B"]).astype(np.float32)
    return Pd


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rank", type=int, default=16)
    ap.add_argument("--out", type=Path, default=Path("artifacts/lowrank_report.json"))
    args = ap.parse_args()

    # charger le transformer entraine
    P, tok, meta = tr.load_npz(Path("artifacts/transformer.npz"))
    T, d, L, H, F = meta["T"], meta["d"], meta["L"], meta["H"], meta["F"]
    V = meta["V"]

    # SVD decomposition
    P2, report = apply_lowrank(P, T, d, L, H, F, r=args.rank)
    print(f"SVD rank={args.rank} sur {L} couches x 4 matrices")
    total_orig = sum(v["params_orig"] for v in report.values())
    total_lr = sum(v["params_lr"] for v in report.values())
    print(f"params: {total_orig} -> {total_lr} (compression {1 - total_lr/total_orig:.1%})")
    for k, v in report.items():
        print(f"  {k}: err={v['recon_error_mean']:.6f} comp={v['compression']:.1%}")

    # eval SVD-only
    Pd = reconstruct(P2, T, d, L, H, F, r=args.rank)
    # need test chunks
    stories, digest = cf.load_full()
    train_s, test_s = cf.split_full(stories)
    tids = []
    for t in test_s:
        tids.extend(bpe.encode(t, tok))
        tids.extend(bpe.encode("\n\n", tok))
    test_stream = np.asarray(tids, np.int64)
    test_chunks = tr.make_chunks(test_stream, T)
    bpt_svd = tr.bits_per_token(Pd, test_chunks[:, :-1], test_chunks[:, 1:], T, d, L, H, F)
    bpt_orig = tr.bits_per_token(P, test_chunks[:, :-1], test_chunks[:, 1:], T, d, L, H, F)
    print(f"\nb/o original: {bpt_orig:.5f}")
    print(f"b/o SVD r={args.rank}: {bpt_svd:.5f} (delta {bpt_svd - bpt_orig:+.5f})")

    # fine-tune
    print("\nFine-tuning low-rank factors...")
    train_s_ids = []
    for t in train_s:
        train_s_ids.extend(bpe.encode(t, tok))
        train_s_ids.extend(bpe.encode("\n\n", tok))
    train_stream = np.asarray(train_s_ids, np.int64)
    train_chunks = tr.make_chunks(train_stream, T)
    Pd_ft = finetune_lowrank(P2, train_chunks, T, d, L, H, F, r=args.rank,
                            epochs=2, seed=0,
                            log=lambda s: print(s, flush=True))
    bpt_ft = tr.bits_per_token(Pd_ft, test_chunks[:, :-1], test_chunks[:, 1:], T, d, L, H, F)
    print(f"b/o fine-tuned: {bpt_ft:.5f} (delta {bpt_ft - bpt_orig:+.5f})")

    report["summary"] = {
        "rank": args.rank,
        "bpt_original": round(bpt_orig, 5),
        "bpt_svd": round(bpt_svd, 5),
        "bpt_finetuned": round(bpt_ft, 5),
        "params_orig": total_orig,
        "params_lr": total_lr,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\nsaved {args.out}")


if __name__ == "__main__":
    main()