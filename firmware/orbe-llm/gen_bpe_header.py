"""Génère main/orbe_bpe_merges.h depuis le tokenizer BPE 1024 du modèle P4."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOKENIZER = ROOT / "lang-fr" / "artifacts" / "bpe_1024_full.json"
HEADER = Path(__file__).resolve().parent / "main" / "orbe_bpe_merges.h"


def render() -> str:
    tok = json.loads(TOKENIZER.read_text(encoding="utf-8"))
    vocab = int(tok["vocab_size"])
    merges = [(int(a), int(b)) for a, b in tok["merges"]]
    if vocab != 1024:
        raise ValueError(f"vocab {vocab} != 1024")
    if len(merges) != vocab - 256:
        raise ValueError(f"{len(merges)} merges pour vocab {vocab}")
    exp = set()
    for i, (a, b) in enumerate(merges):
        new_id = 256 + i
        for v in (a, b):
            if v < 0 or v >= new_id:
                raise ValueError(f"merge {i}: id {v} hors plage")
    lines = [
        "/* Généré par gen_bpe_header.py depuis lang-fr/artifacts/bpe_1024_full.json. Ne pas éditer. */",
        "#pragma once",
        "#include <stdint.h>",
        f"#define ORBE_BPE_VOCAB {vocab}",
        f"#define ORBE_BPE_MERGE_COUNT {len(merges)}",
        "static const uint16_t ORBE_BPE_MERGE_A[ORBE_BPE_MERGE_COUNT] = {",
    ]
    for i in range(0, len(merges), 16):
        lines.append("    " + ",".join(str(a) for a, _ in merges[i:i + 16]) + ",")
    lines += [
        "};",
        "static const uint16_t ORBE_BPE_MERGE_B[ORBE_BPE_MERGE_COUNT] = {",
    ]
    for i in range(0, len(merges), 16):
        lines.append("    " + ",".join(str(b) for _, b in merges[i:i + 16]) + ",")
    lines += ["};", ""]
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="vérifie que le fichier est à jour")
    args = ap.parse_args()
    text = render()
    if args.check:
        current = HEADER.read_text(encoding="utf-8") if HEADER.exists() else ""
        if current.replace("\r\n", "\n") != text:
            print("orbe_bpe_merges.h out of date")
            return 1
        print("orbe_bpe_merges.h up to date")
        return 0
    HEADER.write_text(text, encoding="utf-8", newline="\n")
    print(f"{HEADER} : {len(text)} octets")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
