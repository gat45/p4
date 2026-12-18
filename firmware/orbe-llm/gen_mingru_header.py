"""Génère main/orbe_mingru_q8.h depuis un checkpoint minGRU borné d224.

Le checkpoint vient de `python -m precision_lab.train_mingru224` (331 200
paramètres : E 1024 × 224 lié, Wz/Wc 224 × 224, bz/bc 224, bo 1024).
Quantification Q8 par tenseur (int8 + échelle float), comme export_c.py.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
ARTIFACT = ROOT / "lang-fr" / "artifacts" / "mingru224_seed63.npz"
HEADER = Path(__file__).resolve().parent / "main" / "orbe_mingru_q8.h"
NAMES = ("E", "Wz", "Wc", "bz", "bc", "bo")


def quantize_q8(arr: np.ndarray) -> tuple[np.ndarray, np.float32]:
    a = np.asarray(arr, np.float32)
    s = float(np.max(np.abs(a))) / 127.0
    if s == 0:
        s = 1.0
    q = np.rint(a / np.float32(s)).clip(-127, 127).astype(np.int8)
    return q, np.float32(s)


def _fmt(v: float) -> str:
    return f"{np.float32(v).item():.9e}f"


def _emit_i8(lines: list[str], name: str, arr: np.ndarray) -> None:
    flat = np.asarray(arr, np.int8).ravel()
    lines.append(f"static const int8_t {name}[{flat.size}] = {{")
    for i in range(0, flat.size, 24):
        lines.append("    " + ",".join(str(int(v)) for v in flat[i:i + 24]) + ",")
    lines.append("};")


def render(artifact: Path = ARTIFACT) -> str:
    z = np.load(artifact, allow_pickle=False)
    meta = json.loads(str(z["meta"]))
    params = {k: np.asarray(z[k], np.float32) for k in NAMES}
    vocab, d = params["E"].shape
    if int(meta["d"]) != d or int(meta["vocab"]) != vocab:
        raise ValueError("meta et tenseurs incohérents")
    if params["Wz"].shape != (d, d) or params["Wc"].shape != (d, d) \
            or params["bz"].shape != (d,) or params["bc"].shape != (d,) \
            or params["bo"].shape != (vocab,):
        raise ValueError("formes minGRU inattendues")
    lines = [
        "/* Généré par gen_mingru_header.py depuis lang-fr/artifacts/mingru224_seed63.npz. Ne pas éditer. */",
        "#pragma once",
        "#include <stdint.h>",
        f"#define ORBE_MINGRU_VOCAB {vocab}",
        f"#define ORBE_MINGRU_D {d}",
        f"/* seed={meta.get('seed')} steps={meta.get('steps')} train_sha256={meta.get('train_sha256')} */",
    ]
    for k in NAMES:
        q, s = quantize_q8(params[k])
        lines.append(f"#define ORBE_MINGRU_SCALE_{k.upper()} ({_fmt(float(s))})")
        _emit_i8(lines, f"ORBE_MINGRU_{k.upper()}", q)
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--artifact", type=Path, default=ARTIFACT)
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    text = render(args.artifact)
    if args.check:
        current = HEADER.read_text(encoding="utf-8") if HEADER.exists() else ""
        if current.replace("\r\n", "\n") != text:
            print("orbe_mingru_q8.h out of date")
            return 1
        print("orbe_mingru_q8.h up to date")
        return 0
    HEADER.write_text(text, encoding="utf-8", newline="\n")
    print(f"{HEADER} : {len(text)} octets")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
