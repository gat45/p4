"""Compile et execute le test C du registre d'outils firmware."""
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


def test_agent_tools_c(tmp_path):
    exe = tmp_path / ("agent_tools_test.exe" if os.name == "nt" else "agent_tools_test")
    cmd = [_compiler(), "-O2", "-std=c11", "-Wall", "-Wextra", "-Werror",
           "-I", str(MAIN), str(HERE / "c" / "test_agent_tools.c"),
           str(MAIN / "agent_tools.c"), "-o", str(exe)]
    subprocess.run(cmd, check=True, capture_output=True, text=True)
    res = subprocess.run([str(exe)], check=True, capture_output=True, text=True)
    assert "agent_tools C ok" in res.stdout, res.stdout
