"""Compile et execute le test C ngram_safe du firmware (melange de logits)."""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
MAIN = HERE.parent.parent / "firmware" / "orbe-llm" / "main"


def _compiler() -> str:
    cc = os.environ.get("CC") or shutil.which("gcc") or shutil.which("clang") or shutil.which("cc")
    if not cc:
        raise RuntimeError("aucun compilateur C trouve")
    return cc


def test_ngram_safe_c(tmp_path):
    exe = tmp_path / ("ngram_safe_test.exe" if os.name == "nt" else "ngram_safe_test")
    cmd = [_compiler(), "-O3", "-std=c99", "-Wall", "-Wextra", "-Werror",
           "-I", str(MAIN), str(HERE / "c" / "test_ngram_safe.c"),
           str(MAIN / "ngram_safe.c"), str(MAIN / "ngram_lookup.c"),
           "-lm", "-o", str(exe)]
    subprocess.run(cmd, check=True, capture_output=True, text=True)
    res = subprocess.run([str(exe)], check=True, capture_output=True, text=True)
    assert "ngram_safe: all assertions passed" in res.stdout, res.stdout
