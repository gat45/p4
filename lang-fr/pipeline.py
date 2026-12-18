"""Pipeline d'integration ORBE : Transformer -> low-rank -> prune -> engram -> QAT -> export.

Orchestre les modules crees pour produire un modele optimise pret pour l'export C.
Chaque etape est optionnelle et peut etre sautee.

Usage : python pipeline.py --epochs 2 --rank 16 --ff-ratio 0.5 --out artifacts/pipeline_report.json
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
import rwkv
import jepa
import engram
import lowrank
import prune
import corpus_french


def ensure_artifacts():
    Path("artifacts").mkdir(parents=True, exist_ok=True)
    Path("artifacts/c").mkdir(parents=True, exist_ok=True)


def step_train_transformer(args):
    """Etape 1 : entraîner le Transformer."""
    print("\n=== Etape 1 : Entraînement Transformer ===")
    stories, digest = cf.load_full()
    train_s, test_s = cf.split_full(stories)
    tok = bpe.train_bpe(train_s, vocab_size=args.vocab)
    bpe.save(tok, Path("artifacts") / f"bpe_{args.vocab}_full.json")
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
    chunks = tr.make_chunks(stream, T)
    test_chunks = tr.make_chunks(test_stream, T)
    V = tok["vocab_size"]
    P = tr.init_params(V, T, args.d, args.layers, args.heads, args.ff, args.seed)
    epochs = 1 if args.quick else args.epochs
    P = tr.train(P, chunks, T, args.d, args.layers, args.heads, args.ff,
                 epochs=epochs, seed=args.seed, log=lambda s: print(s, flush=True))
    fp_te = tr.bits_per_token(P, test_chunks[:, :-1], test_chunks[:, 1:], T, args.d, args.layers, args.heads, args.ff)
    acc_te = tr.accuracy(P, test_chunks[:, :-1], test_chunks[:, 1:], T, args.d, args.layers, args.heads, args.ff)
    print(f"Transformer: bpt={fp_te:.5f} acc={acc_te:.4f} params={sum(v.size for v in P.values())}")
    # Ne pas ecraser artifacts/transformer.npz (modele de reference, vocab 1024).
    tr.save_npz(P, tok, Path("artifacts/transformer_pipeline_stage1.npz"), T, args.d, args.layers, args.heads, args.ff)
    return P, tok, {"T": T, "d": args.d, "L": args.layers, "H": args.heads, "F": args.ff, "V": V}, fp_te, acc_te


def step_lowrank(P, tok, meta, args):
    """Etape 2 : facteurs de rang."""
    print("\n=== Etape 2 : Low-rank (r=%d) ===" % args.rank)
    T, d, L, H, F = meta["T"], meta["d"], meta["L"], meta["H"], meta["F"]
    P2, report = lowrank.apply_lowrank(P, T, d, L, H, F, r=args.rank)
    Pd = lowrank.reconstruct(P2, T, d, L, H, F, r=args.rank)
    print(f"params: {sum(v.size for v in P.values())} -> {sum(v.size for v in Pd.values())}")
    return Pd


def step_prune(P, tok, meta, args):
    """Etape 3 : pruning structurel."""
    print("\n=== Etape 3 : Pruning (heads=%d, ff=%.1f) ===" % (args.heads_keep, args.ff_ratio))
    T, d, L, H, F = meta["T"], meta["d"], meta["L"], meta["H"], meta["F"]
    P2, r_h, nh = prune.prune_attention_heads(P, T, d, L, H, F, args.heads_keep)
    P3, r_f, nf = prune.prune_ffn(P2, T, d, L, nh, F, args.ff_ratio)
    print(f"heads: {H} -> {nh}, ffn: {F} -> {nf}")
    print(f"params: {sum(v.size for v in P.values())} -> {sum(v.size for v in P3.values())}")
    # update meta
    meta["H"] = nh
    meta["F"] = nf
    return P3


def step_engram(P, tok, meta, args):
    """Etape 4 : Engram dans les couches."""
    print("\n=== Etape 4 : Engram (table=%d) ===" % args.table_size)
    T, d, L, H, F = meta["T"], meta["d"], meta["L"], meta["H"], meta["F"]
    V = meta["V"]
    E, ts, ng = engram.init_engram(V, d, args.table_size, 3, args.seed)
    # train engram
    stories, _ = cf.load_full()
    train_s, _ = cf.split_full(stories)
    ids = []
    for t in train_s[:20]:
        ids.extend(bpe.encode(t, tok))
        ids.extend(bpe.encode("\n\n", tok))
    stream = np.asarray(ids, np.int64)
    usable = (len(stream) - 1) // T * T
    body = stream[:usable + 1]
    view = np.lib.stride_tricks.sliding_window_view(body, T + 1)[::T]
    chunks = view.astype(np.int64)
    E = engram.train_engram(P, E, chunks, T, d, L, ts, 3, epochs=1, seed=args.seed,
                           log=lambda s: print(s, flush=True))
    print(f"Engram params: {sum(v.size for v in E.values())}")
    # save engram separately (not integrated into P for simplicity)
    engram.save_npz(E, tok, Path("artifacts/engram.npz"), ts, 3)
    return P, E


def step_jepa(P, tok, meta, args):
    """Etape 5 : JEPA critique."""
    print("\n=== Etape 5 : JEPA critique ===")
    d, L = meta["d"], meta["L"]
    V = meta["V"]
    Pj = jepa.init_encoder(V, d, L, args.seed)
    Pj_target = {k: v.copy() for k, v in Pj.items()}
    print(f"JEPA params: {sum(v.size for v in Pj.values())}")
    jepa.save_npz(Pj, tok, Path("artifacts/jepa_encoder.npz"), d, L)
    return Pj


def step_qat(P, tok, meta, args):
    """Etape 6 : QAT INT4."""
    print("\n=== Etape 6 : QAT INT4 ===")
    T, d, L, H, F = meta["T"], meta["d"], meta["L"], meta["H"], meta["F"]
    stories, _ = cf.load_full()
    train_s, test_s = cf.split_full(stories)
    ids = []
    for t in train_s:
        ids.extend(bpe.encode(t, tok))
        ids.extend(bpe.encode("\n\n", tok))
    stream = np.asarray(ids, np.int64)
    chunks = tr.make_chunks(stream, T)
    test_ids = []
    for t in test_s:
        test_ids.extend(bpe.encode(t, tok))
        test_ids.extend(bpe.encode("\n\n", tok))
    test_stream = np.asarray(test_ids, np.int64)
    test_chunks = tr.make_chunks(test_stream, T)
    epochs = 1 if args.quick else args.epochs
    P = tr.train_qat(P, chunks, T, d, L, H, F, epochs=epochs, seed=args.seed,
                     log=lambda s: print(s, flush=True))
    bpt = tr.bits_per_token(tr.quantize_q4_block(P), test_chunks[:, :-1], test_chunks[:, 1:], T, d, L, H, F)
    print(f"QAT INT4 bpt={bpt:.5f}")
    return P


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--epochs", type=int, default=2)
    ap.add_argument("--vocab", type=int, default=512)
    ap.add_argument("--T", type=int, default=32)
    ap.add_argument("--d", type=int, default=64)
    ap.add_argument("--layers", type=int, default=2)
    ap.add_argument("--heads", type=int, default=4)
    ap.add_argument("--ff", type=int, default=128)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--rank", type=int, default=16)
    ap.add_argument("--heads-keep", type=int, default=2)
    ap.add_argument("--ff-ratio", type=float, default=0.5)
    ap.add_argument("--table-size", type=int, default=4096)
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--out", type=Path, default=Path("artifacts/pipeline_report.json"))
    args = ap.parse_args()

    ensure_artifacts()

    report = {}

    # Etape 1 : Transformer
    P, tok, meta, bpt, acc = step_train_transformer(args)
    report["transformer"] = {"bpt": round(bpt, 5), "acc": round(acc, 4), "params": sum(v.size for v in P.values())}

    # Etape 2 : Low-rank
    P = step_lowrank(P, tok, meta, args)
    report["lowrank"] = {"params": sum(v.size for v in P.values())}

    # Etape 3 : Pruning
    P = step_prune(P, tok, meta, args)
    report["pruned"] = {"params": sum(v.size for v in P.values())}

    # Etape 4 : Engram
    P, E = step_engram(P, tok, meta, args)
    report["engram"] = {"params": sum(v.size for v in E.values())}

    # Etape 5 : JEPA
    Pj = step_jepa(P, tok, meta, args)
    report["jepa"] = {"params": sum(v.size for v in Pj.values())}

    # Etape 6 : QAT
    P = step_qat(P, tok, meta, args)
    report["qat"] = {"params": sum(v.size for v in P.values())}

    # Save final
    tr.save_npz(P, tok, Path("artifacts/transformer_pipeline.npz"), meta["T"], meta["d"], meta["L"], meta["H"], meta["F"])
    print(f"\nPipeline termine. Modele sauve dans artifacts/transformer_pipeline.npz")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Rapport sauve dans {args.out}")


if __name__ == "__main__":
    main()