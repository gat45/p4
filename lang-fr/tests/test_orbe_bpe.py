"""Teste l'encodeur BPE C contre lang-fr/bpe.py et la fraîcheur de l'en-tête."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
FIRMWARE = ROOT / "firmware" / "orbe-llm"
MAIN = FIRMWARE / "main"
if str(HERE.parent) not in sys.path:
    sys.path.insert(0, str(HERE.parent))

import bpe  # noqa: E402

pytestmark = pytest.mark.skipif(not (ROOT / "lang-fr" / "artifacts" / "bpe_1024_full.json").is_file(),
                               reason="artefact local bpe_1024_full.json absent")


def _compiler() -> str:
    cc = os.environ.get("CC") or shutil.which("gcc") or shutil.which("clang") or shutil.which("cc")
    if not cc:
        raise RuntimeError("aucun compilateur C trouve")
    return cc


def _c_bytes(data: bytes) -> str:
    if not data:
        return '""'
    return '"' + "".join(f"\\x{b:02x}" for b in data) + '"'


def test_merges_header_is_current():
    res = subprocess.run([sys.executable, str(FIRMWARE / "gen_bpe_header.py"), "--check"],
                         check=True, capture_output=True, text=True)
    assert "up to date" in res.stdout


def _sample_texts() -> list[str]:
    texts = [
        "Le petit chat",
        "Le petit chat était très flée.\n\nIl était une fois, il y avait",
        "",
        " ",
        "  ",
        "   chat",
        "a",
        "A1_b",
        "l'école, l'été !",
        "« Bonjour » dit-il…",
        "œufs, ÀÇÉ àâçèéêîôùû",
        "café\u00a0noir ”fin” 12€ 3¹ 2ª",
        "a" * 300,
        "chat\n\nchat\n\n",
        "Bonjour!!! ???",
        "Le   chat",
        "\t\tTab\r\nfin",
        "guillemets\"et\\barres/",
    ]
    rows = json.loads((ROOT / "lang-fr" / "data" / "frrows_1000.json").read_text(encoding="utf-8"))["rows"]
    stories = list(dict.fromkeys(r["text"] for r in rows))
    for s in stories[::97][:12]:
        texts.append(s[:400])
    return texts


def test_c_encoder_matches_python(tmp_path):
    tok = bpe.load(ROOT / "lang-fr" / "artifacts" / "bpe_1024_full.json")
    texts = _sample_texts()
    expected = [bpe.encode(t, tok) for t in texts]

    lines = [
        '#include "orbe_bpe.h"',
        "#include <stdio.h>",
        "#include <string.h>",
        "#include <stdint.h>",
        "#include <stddef.h>",
    ]
    for i, t in enumerate(texts):
        lines.append(f"static const unsigned char t{i}[] = {_c_bytes(t.encode('utf-8'))};")
        ids = expected[i] if expected[i] else [-1]
        lines.append(f"static const int e{i}[] = {{{','.join(str(v) for v in ids)}}};")
    lines += ["typedef struct { const unsigned char *t; size_t len; const int *e; size_t n; } Case;",
              "int main(void) {"]
    lines.append("  static const Case cases[] = {")
    for i, t in enumerate(texts):
        lines.append(f"    {{t{i}, {len(t.encode('utf-8'))}u, e{i}, {len(expected[i])}u}},")
    lines += [
        "  };",
        "  int rc = 0;",
        "  for (size_t c = 0; c < sizeof(cases) / sizeof(cases[0]); c++) {",
        "    int out[2048];",
        "    size_t n = orbe_encode((const char *)cases[c].t, cases[c].len, out, 2048);",
        "    if (n != cases[c].n) {",
        '      printf("cas %zu : n=%zu attendu=%zu\\n", c, n, cases[c].n); rc = 1; continue;',
        "    }",
        "    for (size_t i = 0; i < n; i++) {",
        "      if (out[i] != cases[c].e[i]) {",
        '        printf("cas %zu : id[%zu]=%d attendu=%d\\n", c, i, out[i], cases[c].e[i]); rc = 1; break;',
        "      }",
        "    }",
        "  }",
        "  int small[1];",
        '  const char *abc = "Le petit chat";',
        "  if (orbe_encode(abc, strlen(abc), small, 1) != SIZE_MAX) { puts(\"capacite non detectee\"); rc = 1; }",
        "  if (orbe_encode(NULL, 3, small, 1) != SIZE_MAX) { puts(\"null non detecte\"); rc = 1; }",
        "  if (orbe_encode(abc, 3, NULL, 0) != SIZE_MAX) { puts(\"sortie nulle non detectee\"); rc = 1; }",
        "  if (orbe_encode(abc, 0, NULL, 0) != 0) { puts(\"texte vide non nul\"); rc = 1; }",
        '  if (rc == 0) puts("orbe_bpe C ok");',
        "  return rc;",
        "}",
    ]
    src = tmp_path / "test_orbe_bpe_gen.c"
    src.write_text("\n".join(lines) + "\n", encoding="utf-8")
    exe = tmp_path / ("test_orbe_bpe.exe" if os.name == "nt" else "test_orbe_bpe")
    cmd = [_compiler(), "-O2", "-std=c11", "-Wall", "-Wextra", "-Werror",
           "-I", str(MAIN), str(src), str(MAIN / "orbe_bpe.c"), "-o", str(exe)]
    subprocess.run(cmd, check=True, capture_output=True, text=True)
    res = subprocess.run([str(exe)], check=True, capture_output=True, text=True)
    assert "orbe_bpe C ok" in res.stdout, res.stdout + res.stderr
