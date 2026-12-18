"""Teste le module Engram C (orbe_engram.c) contre lang-fr/engram.py."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
FIRMWARE = ROOT / "firmware" / "orbe-llm"
MAIN = FIRMWARE / "main"
if str(HERE.parent) not in sys.path:
    sys.path.insert(0, str(HERE.parent))
if str(FIRMWARE) not in sys.path:
    sys.path.insert(0, str(FIRMWARE))

import engram  # noqa: E402
import gen_engram_header as geh  # noqa: E402

pytestmark = pytest.mark.skipif(not (ROOT / "lang-fr" / "artifacts" / "engram.npz").is_file(),
                               reason="artefact local engram.npz absent")


def _compiler() -> str:
    cc = os.environ.get("CC") or shutil.which("gcc") or shutil.which("clang") or shutil.which("cc")
    if not cc:
        raise RuntimeError("aucun compilateur C trouve")
    return cc


def _fmt(v: float) -> str:
    return f"{np.float32(v).item():.9e}f"


def test_engram_header_is_current():
    res = subprocess.run([sys.executable, str(FIRMWARE / "gen_engram_header.py"), "--check"],
                         check=True, capture_output=True, text=True)
    assert "up to date" in res.stdout


def _stepwise_reference(E_deq, tokens, hidden):
    """Même calcul que engram.integrate_engram, pas à pas sur une séquence."""
    d = E_deq["engram_table"].shape[1]
    hist = []
    out = []
    h = hidden.astype(np.float32).copy()
    for tok in tokens:
        hist.append(tok)
        if len(hist) < 3:
            out.append(h.copy())
            continue
        idx = engram.hash_ngram(hist[-3:], 4096)
        emb = E_deq["engram_table"][idx]
        gate = 1.0 / (1.0 + np.exp(-(h @ E_deq["gate_W"] + E_deq["gate_b"])))
        h = h + (gate * emb) @ E_deq["proj"]
        out.append(h.astype(np.float32).copy())
    return out


def test_c_engram_matches_python(tmp_path):
    E, _tok, meta = engram.load_npz(ROOT / "lang-fr" / "artifacts" / "engram.npz")
    assert int(meta["table_size"]) == 4096 and int(meta["ngram"]) == 3
    E_deq = {}
    for k, v in E.items():
        q, s = geh.quantize_q8(v)
        E_deq[k] = q.astype(np.float32) * np.float32(float(f"{np.float32(s).item():.9e}"))
    rng = np.random.default_rng(7)
    tokens = [527 % 512, 374 % 512, 795 % 512, 305, 402, 286, 108, 346, 46, 10, 10, 290, 305, 402, 286]
    hidden0 = rng.normal(0, 0.5, 64).astype(np.float32)
    ref = _stepwise_reference(E_deq, tokens, hidden0)

    lines = [
        '#include "orbe_engram.h"',
        "#include <stdio.h>",
        "#include <math.h>",
        "#include <string.h>",
        f"static const int tokens[{len(tokens)}] = {{{','.join(str(t) for t in tokens)}}};",
        f"static const float hidden0[64] = {{{','.join(_fmt(v) for v in hidden0)}}};",
    ]
    lines.append(f"static const float ref[{len(ref)}][64] = {{")
    for h in ref:
        lines.append("  {" + ",".join(_fmt(v) for v in h) + "},")
    lines += [
        "};",
        "int main(void) {",
        "  float h[64]; memcpy(h, hidden0, sizeof(h));",
        "  orbe_engram_reset();",
        "  int rc = 0;",
        f"  for (int i = 0; i < {len(tokens)}; i++) {{",
        "    if (orbe_engram_step(tokens[i], h) != 0) { puts(\"step refuse\"); return 1; }",
        "    const float *e = ref[i];",
        "    float maxd = 0.0f; int worst = 0;",
        "    for (int j = 0; j < 64; j++) { float d = fabsf(h[j] - e[j]); if (d > maxd) { maxd = d; worst = j; } }",
        "    if (maxd > 2e-4f) { printf(\"etape %d : maxd=%g (j=%d)\\n\", i, maxd, worst); rc = 1; }",
        "  }",
        "  orbe_engram_reset();",
        "  if (orbe_engram_dim() != 64) rc = 1;",
        "  if (orbe_engram_step(-1, h) != -1) { puts(\"tok negatif non refuse\"); rc = 1; }",
        "  if (orbe_engram_step(512, h) != -1) { puts(\"tok hors vocab non refuse\"); rc = 1; }",
        "  if (orbe_engram_step(0, NULL) != -1) { puts(\"hidden nul non refuse\"); rc = 1; }",
        '  if (rc == 0) puts("orbe_engram C ok");',
        "  return rc;",
        "}",
    ]
    src = tmp_path / "test_orbe_engram_gen.c"
    src.write_text("\n".join(lines) + "\n", encoding="utf-8")
    exe = tmp_path / ("test_orbe_engram.exe" if os.name == "nt" else "test_orbe_engram")
    cmd = [_compiler(), "-O2", "-std=c11", "-Wall", "-Wextra", "-Werror",
           "-I", str(MAIN), str(src), str(MAIN / "orbe_engram.c"), "-o", str(exe), "-lm"]
    subprocess.run(cmd, check=True, capture_output=True, text=True)
    res = subprocess.run([str(exe)], check=True, capture_output=True, text=True)
    assert "orbe_engram C ok" in res.stdout, res.stdout + res.stderr
