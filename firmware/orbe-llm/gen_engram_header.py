"""Génère main/orbe_engram_q8.h depuis lang-fr/artifacts/engram.npz.

Quantification Q8 par tenseur (int8 + une échelle float par tenseur), comme
export_c.py. Le modèle est celui de lang-fr/engram.py : table 4096 × 64,
gate_W 64 × 64, gate_b 64, proj 64 × 64, n-gram 3, vocabulaire 512.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
ARTIFACT = ROOT / "lang-fr" / "artifacts" / "engram.npz"
HEADER = Path(__file__).resolve().parent / "main" / "orbe_engram_q8.h"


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
    table = np.asarray(z["engram_table"], np.float32)
    gate_w = np.asarray(z["gate_W"], np.float32)
    gate_b = np.asarray(z["gate_b"], np.float32)
    proj = np.asarray(z["proj"], np.float32)
    table_size, ngram = int(meta["table_size"]), int(meta["ngram"])
    d = table.shape[1]
    if table.shape != (table_size, d) or gate_w.shape != (d, d) or gate_b.shape != (d,) \
            or proj.shape != (d, d):
        raise ValueError("formes Engram inattendues")
    lines = [
        "/* Généré par gen_engram_header.py depuis lang-fr/artifacts/engram.npz. Ne pas éditer. */",
        "#pragma once",
        "#include <stdint.h>",
        f"#define ORBE_ENGRAM_D {d}",
        f"#define ORBE_ENGRAM_TABLE_SIZE {table_size}",
        f"#define ORBE_ENGRAM_NGRAM {ngram}",
        f"#define ORBE_ENGRAM_VOCAB 512",
    ]
    for cname, arr in (("TABLE", table), ("GATE_W", gate_w), ("GATE_B", gate_b), ("PROJ", proj)):
        q, s = quantize_q8(arr)
        lines.append(f"#define ORBE_ENGRAM_SCALE_{cname} ({_fmt(float(s))})")
        _emit_i8(lines, f"ORBE_ENGRAM_{cname}", q)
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
            print("orbe_engram_q8.h out of date")
            return 1
        print("orbe_engram_q8.h up to date")
        return 0
    HEADER.write_text(text, encoding="utf-8", newline="\n")
    print(f"{HEADER} : {len(text)} octets")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
