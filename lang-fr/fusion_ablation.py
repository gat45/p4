"""Ablation de fusion : tete liee/non liee x base MoE par expert/partagee.

Compare 4 variantes du modele ORBE Fusion (2 couches, d=32, 4 experts)
sur 3 graines avec les memes donnees et le meme cout d'entrainement.

Usage : python fusion_ablation.py --seeds 3 --epochs 2
"""
from __future__ import annotations

import argparse
import json
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT_DEFAULT = HERE / "results" / "fusion_ablation" / "report.json"

CONFIGS = [
    ("tied_sep", False, False),
    ("untied_sep", True, False),
    ("tied_shared", False, True),
    ("untied_shared", True, True),
]


def run_one(name: str, untied: bool, shared: bool, seed: int, epochs: int,
            tmp: Path, extra: list[str]) -> dict:
    out = tmp / f"{name}_s{seed}.npz"
    rep = tmp / f"{name}_s{seed}.json"
    cmd = [
        sys.executable, str(HERE / "orbe_fusion_train2.py"),
        "--epochs", str(epochs), "--seed", str(seed),
        "--out", str(out), "--report", str(rep),
    ]
    if untied:
        cmd.append("--untied-head")
    if shared:
        cmd.append("--shared-base")
    cmd += extra
    proc = subprocess.run(cmd, cwd=str(HERE), capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"{name} seed={seed} a echoue:\n{proc.stderr[-2000:]}")
    rec = json.loads(rep.read_text(encoding="utf-8"))
    rec["config"] = name
    return rec


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=3)
    ap.add_argument("--epochs", type=int, default=2)
    ap.add_argument("--out", type=Path, default=OUT_DEFAULT)
    args = ap.parse_args()

    extra = ["--vocab", "257", "--T", "16", "--d", "32", "--layers", "2",
             "--heads", "2", "--expert", "16", "--rank", "4", "--experts", "4",
             "--train-stories", "100", "--test-stories", "20"]

    rows: dict[str, list[dict]] = {name: [] for name, _, _ in CONFIGS}
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        for name, untied, shared in CONFIGS:
            for seed in range(args.seeds):
                rec = run_one(name, untied, shared, seed, args.epochs, tmp, extra)
                rows[name].append(rec)
                print(f"{name} seed={seed} bpt={rec['test_bpt']:.4f} "
                      f"acc={rec['test_acc']:.4f} params={rec['params']} "
                      f"sec={rec['seconds']:.1f}", flush=True)

    summary = {}
    for name, untied, shared in CONFIGS:
        recs = rows[name]
        bpts = [r["test_bpt"] for r in recs]
        accs = [r["test_acc"] for r in recs]
        summary[name] = {
            "untied_head": untied, "shared_base": shared,
            "params": recs[0]["params"],
            "test_bpt_mean": statistics.mean(bpts),
            "test_bpt_std": statistics.stdev(bpts) if len(bpts) > 1 else 0.0,
            "test_acc_mean": statistics.mean(accs),
            "test_acc_std": statistics.stdev(accs) if len(accs) > 1 else 0.0,
            "runs": recs,
        }

    payload = {
        "description": "Ablation tete liee/non liee x base MoE par expert/partagee",
        "seeds": args.seeds, "epochs": args.epochs,
        "config_args": extra,
        "summary": summary,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    print("\n=== Resume ===")
    print(f"{'config':14} {'params':>8} {'bpt':>8} {'acc':>8}")
    for name, s in summary.items():
        print(f"{name:14} {s['params']:8d} {s['test_bpt_mean']:8.4f} "
              f"{s['test_acc_mean']:8.4f}")
    print("rapport:", args.out)


if __name__ == "__main__":
    main()
