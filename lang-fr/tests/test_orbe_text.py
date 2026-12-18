"""Teste le détokeniseur C et la fraîcheur de orbe_tokens.h."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
FIRMWARE = ROOT / "firmware" / "orbe-llm"
MAIN = FIRMWARE / "main"


def _compiler() -> str:
    cc = os.environ.get("CC") or shutil.which("gcc") or shutil.which("clang") or shutil.which("cc")
    if not cc:
        raise RuntimeError("aucun compilateur C trouve")
    return cc


def test_orbe_token_table_is_current():
    res = subprocess.run([sys.executable, str(FIRMWARE / "gen_token_table.py"), "--check"],
                         check=True, capture_output=True, text=True)
    assert "up to date" in res.stdout


def test_orbe_detokenize_c(tmp_path):
    exe = tmp_path / ("orbe_text_test.exe" if os.name == "nt" else "orbe_text_test")
    cmd = [_compiler(), "-O2", "-std=c11", "-Wall", "-Wextra", "-Werror",
           "-I", str(MAIN), str(HERE / "c" / "test_orbe_text.c"),
           str(MAIN / "orbe_text.c"), "-o", str(exe)]
    subprocess.run(cmd, check=True, capture_output=True, text=True)
    res = subprocess.run([str(exe)], check=True, capture_output=True, text=True)
    assert "orbe_text C ok" in res.stdout, res.stdout
