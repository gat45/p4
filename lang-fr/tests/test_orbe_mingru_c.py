"""Teste le runtime C du minGRU borné d224 (orbe_mingru.c) contre le Python."""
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

import gen_mingru_header as gmh  # noqa: E402
from precision_lab import p4_bounded_mingru as rec  # noqa: E402

pytestmark = pytest.mark.skipif(not (ROOT / "lang-fr" / "artifacts" / "mingru224_seed63.npz").is_file(),
                               reason="artefact local mingru224_seed63.npz absent")


def _compiler() -> str:
    cc = os.environ.get("CC") or shutil.which("gcc") or shutil.which("clang") or shutil.which("cc")
    if not cc:
        raise RuntimeError("aucun compilateur C trouve")
    return cc


def _fmt(v: float) -> str:
    return f"{np.float32(v).item():.9e}f"


def test_mingru_header_is_current():
    res = subprocess.run([sys.executable, str(FIRMWARE / "gen_mingru_header.py"), "--check"],
                         check=True, capture_output=True, text=True)
    assert "up to date" in res.stdout


def _dequantized():
    path = ROOT / "lang-fr" / "artifacts" / "mingru224_seed63.npz"
    z = np.load(path, allow_pickle=False)
    P = {}
    for k in gmh.NAMES:
        q, s = gmh.quantize_q8(z[k])
        s = np.float32(float(f"{np.float32(s).item():.9e}"))
        P[k] = q.astype(np.float32) * s
    return P


def test_c_mingru_matches_python(tmp_path):
    P = _dequantized()
    assert sum(v.size for v in P.values()) == 331200
    prompt = [527, 374, 795]
    gen_n = 6
    # Référence Python : forward pas à pas avec poids déquantisés Q8.
    h = np.zeros(224, np.float32)
    logits = None
    for tok in prompt + [0] * gen_n:
        pass
    lines_logits = []
    argmax_seq = []

    def step(tok):
        nonlocal h
        x = P["E"][tok]
        gate = x @ P["Wz"] + P["bz"]
        z = np.where(gate >= 0, 1 / (1 + np.exp(-np.abs(gate))),
                     np.exp(-np.abs(gate)) / (1 + np.exp(-np.abs(gate))))
        c = np.tanh(x @ P["Wc"] + P["bc"])
        h = (1 - z) * h + z * c
        return h @ P["E"].T + P["bo"]

    seq = list(prompt)
    for tok in prompt:
        logits = step(tok)
    for _ in range(gen_n):
        nxt = int(logits.argmax())
        argmax_seq.append(nxt)
        seq.append(nxt)
        logits = step(nxt)
    final_logits = logits.astype(np.float32)

    C = [
        '#include "orbe_mingru.h"',
        "#include <stdio.h>",
        "#include <math.h>",
        f"static const int input[{len(seq)}] = {{{','.join(str(t) for t in seq)}}};",
        f"static const float expected[{len(final_logits)}] = {{{','.join(_fmt(v) for v in final_logits)}}};",
        "int main(void) {",
        "  if (orbe_mingru_init() != 0) { puts(\"init\"); return 1; }",
        "  if (orbe_mingru_vocab_size() != 1024) { puts(\"vocab\"); return 1; }",
        "  int rc = 0;",
        f"  for (int i = 0; i < {len(seq)}; i++) {{",
        "    int r = orbe_mingru_step(input[i]);",
        "    if (r != 0) { printf(\"step %d -> %d\\n\", i, r); return 1; }",
        "  }",
        "  const float *lg = orbe_mingru_logits();",
        "  float maxd = 0.0f; int worst = 0;",
        "  for (int v = 0; v < 1024; v++) { float d = fabsf(lg[v] - expected[v]); if (d > maxd) { maxd = d; worst = v; } }",
        "  if (maxd > 5e-3f) { printf(\"logits : maxd=%g (v=%d)\\n\", maxd, worst); rc = 1; }",
        "  int best = 0; for (int v = 1; v < 1024; v++) if (lg[v] > lg[best]) best = v;",
        f"  int exp_best = {int(final_logits.argmax())};",
        "  if (best != exp_best) { printf(\"argmax %d != %d\\n\", best, exp_best); rc = 1; }",
        "  if (orbe_mingru_int8() != 0) { puts(\"defaut flottant\"); rc = 1; }",
        "  orbe_mingru_set_int8(1);",
        "  if (orbe_mingru_int8() != 1) { puts(\"mode int8\"); rc = 1; }",
        "  orbe_mingru_reset();",
        f"  for (int i = 0; i < {len(seq)}; i++) {{",
        "    int r = orbe_mingru_step(input[i]);",
        "    if (r != 0) { printf(\"int8 step %d -> %d\\n\", i, r); return 1; }",
        "  }",
        "  lg = orbe_mingru_logits();",
        "  float maxd8 = 0.0f;",
        "  for (int v = 0; v < 1024; v++) { float d = fabsf(lg[v] - expected[v]); if (d > maxd8) maxd8 = d; }",
        "  printf(\"int8 logits maxd=%g\\n\", maxd8);",
        "  if (maxd8 > 0.25f) { printf(\"int8 logits : maxd=%g\\n\", maxd8); rc = 1; }",
        "  int best8 = 0; for (int v = 1; v < 1024; v++) if (lg[v] > lg[best8]) best8 = v;",
        "  if (best8 != exp_best) { printf(\"int8 argmax %d != %d\\n\", best8, exp_best); rc = 1; }",
        "  orbe_mingru_set_int8(0);",
        "  if (orbe_mingru_step(-1) != -1 || orbe_mingru_step(1024) != -1) { puts(\"bornes\"); rc = 1; }",
        "  orbe_mingru_reset();",
        "  if (orbe_mingru_step(input[0]) != 0) { puts(\"reset\"); rc = 1; }",
        '  if (rc == 0) puts("orbe_mingru C ok");',
        "  return rc;",
        "}",
    ]
    src = tmp_path / "test_orbe_mingru_gen.c"
    src.write_text("\n".join(C) + "\n", encoding="utf-8")
    exe = tmp_path / ("test_orbe_mingru.exe" if os.name == "nt" else "test_orbe_mingru")
    cmd = [_compiler(), "-O2", "-std=c11", "-Wall", "-Wextra", "-Werror",
           "-I", str(MAIN), str(src), str(MAIN / "orbe_mingru.c"), "-o", str(exe), "-lm"]
    subprocess.run(cmd, check=True, capture_output=True, text=True)
    res = subprocess.run([str(exe)], check=True, capture_output=True, text=True)
    assert "orbe_mingru C ok" in res.stdout, res.stdout + res.stderr
