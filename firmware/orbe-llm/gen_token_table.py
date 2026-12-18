"""Génère main/orbe_tokens.h depuis le tokenizer BPE 1024 du modèle P4."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOKENIZER = ROOT / "lang-fr" / "artifacts" / "bpe_1024_full.json"
HEADER = Path(__file__).resolve().parent / "main" / "orbe_tokens.h"


def _c_bytes(data: bytes) -> str:
    out = []
    for b in data:
        if 32 <= b <= 126 and chr(b) not in '"\\?':
            out.append(chr(b))
        elif b == 10:
            out.append("\\n")
        elif b == 13:
            out.append("\\r")
        elif b == 9:
            out.append("\\t")
        else:
            out.append(f"\\{b:03o}")
    return "".join(out)


def render() -> str:
    tok = json.loads(TOKENIZER.read_text(encoding="utf-8"))
    count = int(tok["vocab_size"])
    expansions = tok["expansions"]
    assert len(expansions) == count, (len(expansions), count)
    tokens = []
    for i in range(count):
        if str(i) not in expansions:
            raise ValueError(f"token {i} manquant")
        raw = bytes(expansions[str(i)])
        tokens.append(raw)

    offsets = [0]
    for raw in tokens:
        offsets.append(offsets[-1] + len(raw))
    if offsets[-1] > 0xFFFF:
        raise ValueError("table trop grande pour uint16_t")

    lines = [
        "/* Généré par gen_token_table.py depuis lang-fr/artifacts/bpe_1024_full.json. Ne pas éditer. */",
        "#pragma once",
        "#include <stdint.h>",
        f"#define ORBE_TOKEN_COUNT {count}",
        "static const uint16_t ORBE_TOKEN_OFF[ORBE_TOKEN_COUNT + 1] = {",
    ]
    for i in range(0, len(offsets), 16):
        lines.append("    " + ",".join(str(v) for v in offsets[i:i + 16]) + ",")
    lines += [
        "};",
        f"static const char ORBE_TOKEN_DATA[{offsets[-1] + 1}] =",
    ]
    blob = b"".join(tokens)
    for i in range(0, len(blob), 24):
        lines.append(f'    "{_c_bytes(blob[i:i + 24])}"')
    lines[-1] += ";"
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="vérifie que le fichier est à jour")
    args = ap.parse_args()
    text = render()
    if args.check:
        current = HEADER.read_text(encoding="utf-8") if HEADER.exists() else ""
        if current.replace("\r\n", "\n") != text:
            print("orbe_tokens.h out of date")
            return 1
        print("orbe_tokens.h up to date")
        return 0
    HEADER.write_text(text, encoding="utf-8", newline="\n")
    print(f"{HEADER} : 1024 tokens, {len(text)} octets")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
