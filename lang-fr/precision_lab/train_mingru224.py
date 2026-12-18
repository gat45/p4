"""Reproduit l'entraînement du minGRU borné d224 (331 200 paramètres, V1024)
du banc p4_language_scale et enregistre les poids pour l'export C.

Usage (depuis lang-fr) :
  python -m precision_lab.train_mingru224 --seed 63 --out artifacts/mingru224_seed63.npz
"""
from __future__ import annotations

import argparse
import hashlib
import json
import time
from pathlib import Path

import numpy as np

import bpe
import corpus_full as cf
from . import p4_bounded_mingru as rec
from . import p4_language_core as lab


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=63)
    ap.add_argument("--d", type=int, default=224)
    ap.add_argument("--steps", type=int, default=256)
    ap.add_argument("--lr", type=float, default=0.002)
    ap.add_argument("--out", type=Path, default=Path("artifacts/mingru224_seed63.npz"))
    args = ap.parse_args()

    lab.VOCAB = 1024
    stories, digest = cf.load_full()
    tok = bpe.train_bpe(stories[:200], 1024)
    train = lab.window(stories[:200], tok)
    start = time.monotonic()
    P = rec.init(args.seed, args.d, 1024)
    P, trace = rec.fit(P, train, args.seed, args.steps, args.lr)
    meta = {
        "seed": args.seed, "d": args.d, "vocab": 1024, "steps": args.steps,
        "lr": args.lr, "params": int(sum(v.size for v in P.values())),
        "corpus_sha256": digest, "train_windows": int(len(train)),
        "train_sha256": hashlib.sha256(train.tobytes()).hexdigest(),
        "loss_first": float(trace[0]), "loss_last": float(trace[-1]),
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(args.out, **P, meta=np.array(json.dumps(meta)))
    print("saved", args.out, "params", meta["params"],
          "loss", round(meta["loss_first"], 4), "->", round(meta["loss_last"], 4),
          "seconds", round(time.monotonic() - start, 1), flush=True)


if __name__ == "__main__":
    main()
