"""Teste le module Engram C P4 (orbe_engram.c) contre Python et le runtime."""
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

import train_engram_p4 as tep  # noqa: E402
import gen_engram_header as geh  # noqa: E402

ARTIFACT = ROOT / "lang-fr" / "artifacts" / "engram_p4.npz"
pytestmark = pytest.mark.skipif(not ARTIFACT.is_file(),
                               reason="artefact local engram_p4.npz absent")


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


def _dequantized(meta):
    z = np.load(ARTIFACT, allow_pickle=False)
    E_deq = {}
    for k in ("engram_table", "gate_W", "gate_b", "proj"):
        q, s = geh.quantize_q8(z[k])
        s = np.float32(float(f"{np.float32(s).item():.9e}"))
        E_deq[k] = q.astype(np.float32) * s
    return E_deq, int(meta["table_size"]), int(meta["ngram"]), int(meta["vocab"])


def test_c_engram_matches_python(tmp_path):
    z = np.load(ARTIFACT, allow_pickle=False)
    meta = json.loads(str(z["meta"]))
    d = int(meta["d"])
    assert d == 96 and int(meta["vocab"]) == 1024
    assert int(meta["table_size"]) == 4096 and int(meta["ngram"]) == 3
    E_deq, table_size, ngram, vocab = _dequantized(meta)
    assert E_deq["engram_table"].shape == (table_size, d)

    rng = np.random.default_rng(7)
    tokens = [527, 374, 795, 305, 402, 286, 108, 346, 46, 10, 10, 290, 305, 402, 286]
    hidden0 = rng.normal(0, 0.5, d).astype(np.float32)

    # Référence pas à pas : même calcul que orbe_engram.c / engram.integrate_engram.
    hist = []
    ref = []
    h = hidden0.copy()
    for tok in tokens:
        hist.append(int(tok))
        if len(hist) < ngram:
            ref.append(h.copy())
            continue
        idx = tep.hash_ngram(hist[-ngram:], table_size)
        emb = E_deq["engram_table"][idx]
        gate = 1.0 / (1.0 + np.exp(-(h @ E_deq["gate_W"] + E_deq["gate_b"])))
        h = h + (gate * emb) @ E_deq["proj"]
        ref.append(h.astype(np.float32).copy())

    lines = [
        '#include "orbe_engram.h"',
        "#include <stdio.h>",
        "#include <math.h>",
        "#include <string.h>",
        f"static const int tokens[{len(tokens)}] = {{{','.join(str(t) for t in tokens)}}};",
        f"static const float hidden0[{d}] = {{{','.join(_fmt(v) for v in hidden0)}}};",
    ]
    lines.append(f"static const float ref[{len(ref)}][{d}] = {{")
    for row in ref:
        lines.append("  {" + ",".join(_fmt(v) for v in row) + "},")
    lines += [
        "};",
        "int main(void) {",
        f"  float h[{d}]; memcpy(h, hidden0, sizeof(h));",
        "  orbe_engram_reset();",
        "  int rc = 0;",
        f"  for (int i = 0; i < {len(tokens)}; i++) {{",
        "    if (orbe_engram_step(tokens[i], h) != 0) { puts(\"step refuse\"); return 1; }",
        "    const float *e = ref[i];",
        "    float maxd = 0.0f; int worst = 0;",
        f"    for (int j = 0; j < {d}; j++) {{ float df = fabsf(h[j] - e[j]); if (df > maxd) {{ maxd = df; worst = j; }} }}",
        "    if (maxd > 2e-4f) { printf(\"etape %d : maxd=%g (j=%d)\\n\", i, maxd, worst); rc = 1; }",
        "  }",
        "  orbe_engram_reset();",
        f"  if (orbe_engram_dim() != {d}) rc = 1;",
        f"  if (orbe_engram_vocab() != {vocab}) rc = 1;",
        "  if (orbe_engram_step(-1, h) != -1) { puts(\"tok negatif non refuse\"); rc = 1; }",
        f"  if (orbe_engram_step({vocab}, h) != -1) {{ puts(\"tok hors vocab non refuse\"); rc = 1; }}",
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


def test_transformer_with_engram_matches_python(tmp_path):
    """Vérifie le branchement dans transformer_step.c (avant LayerNorm finale)."""
    z = np.load(ARTIFACT, allow_pickle=False)
    meta_e = json.loads(str(z["meta"]))
    P, meta, _sha = tep.load_transformer_header()
    E_deq, table_size, ngram, _vocab = _dequantized(meta_e)
    # Même séquence que le prompt de référence, 9 tokens.
    tokens = [527, 374, 795, 305, 402, 286, 108, 346, 46]
    ids = np.array([tokens], np.int64)
    x = tep.forward_pre_ln(P, ids, meta)[0]  # (T, d)
    hist = []
    x_mod = x.copy()
    for t, tok in enumerate(tokens):
        hist.append(tok)
        if len(hist) < ngram:
            continue
        idx = tep.hash_ngram(hist[-ngram:], table_size)
        emb = E_deq["engram_table"][idx]
        gate = 1.0 / (1.0 + np.exp(-(x_mod[t] @ E_deq["gate_W"] + E_deq["gate_b"])))
        x_mod[t] = x_mod[t] + (gate * emb) @ E_deq["proj"]
    xf, _, _ = tep.layernorm(x_mod, P["lnfg"], P["lnfb"])
    logits = (xf @ P["wte"].T).astype(np.float32)  # (T, V)
    final_logits = logits[-1]
    expect_next = [int(logits[t].argmax()) for t in range(len(tokens))]

    lines = [
        '#include "transformer_step.h"',
        "#include <stdio.h>",
        "#include <math.h>",
        f"static const int input[{len(tokens)}] = {{{','.join(str(t) for t in tokens)}}};",
        f"static const float expected[{len(final_logits)}] = {{{','.join(_fmt(v) for v in final_logits)}}};",
        "int main(void) {",
        "  if (transformer_init() != 0) { puts(\"init\"); return 1; }",
        "  int rc = 0;",
        f"  static const int expect_next[{len(expect_next)}] = {{{','.join(str(v) for v in expect_next)}}};",
        f"  for (int i = 0; i < {len(tokens)}; i++) {{",
        "    if (transformer_step(input[i]) != 0) { puts(\"step\"); return 1; }",
        "    const float *lg = transformer_logits();",
        "    int best = 0; for (int v = 1; v < 1024; v++) if (lg[v] > lg[best]) best = v;",
        "    if (best != expect_next[i]) { printf(\"argmax t=%d %d != %d\\n\", i, best, expect_next[i]); rc = 1; }"
        "  }",
        "  const float *lg = transformer_logits();",
        "  float maxd = 0.0f;",
        "  for (int v = 0; v < 1024; v++) { float d = fabsf(lg[v] - expected[v]); if (d > maxd) maxd = d; }",
        "  if (maxd > 5e-3f) { printf(\"logits maxd=%g\\n\", maxd); rc = 1; }",
        "  transformer_deinit();",
        '  if (rc == 0) puts("transformer engram ok");',
        "  return rc;",
        "}",
    ]
    src = tmp_path / "test_transformer_engram.c"
    src.write_text("\n".join(lines) + "\n", encoding="utf-8")
    exe = tmp_path / ("test_transformer_engram.exe" if os.name == "nt" else "test_transformer_engram")
    stub = HERE / "host" / "stub"
    cmd = [_compiler(), "-O2", "-std=c11", "-Wall", "-Wextra", "-Werror",
           "-DORBE_ENGRAM=1", "-I", str(stub), "-I", str(MAIN), str(src),
           str(MAIN / "transformer_step.c"), str(MAIN / "orbe_engram.c"),
           str(HERE / "host" / "heap_stub.c"), "-o", str(exe), "-lm"]
    subprocess.run(cmd, check=True, capture_output=True, text=True)
    res = subprocess.run([str(exe)], check=True, capture_output=True, text=True)
    assert "transformer engram ok" in res.stdout, res.stdout + res.stderr
