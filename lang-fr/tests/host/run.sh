#!/usr/bin/env bash
# Host-only regression suite; no ESP-IDF or actual board.
set -euo pipefail
cd "$(dirname "$0")/../.."
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=.
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
cc=${CC:-cc}
flags=(-std=c11 -O1 -Wall -Wextra -Werror)
if [[ ${SANITIZE:-0} == 1 ]]; then
    flags+=(-g -fsanitize=address,undefined)
    # Leak detection environment-dependent; default ASAN behavior preserved.
fi
"$cc" "${flags[@]}" -Itests/host/stub -I../firmware/orbe-llm/main tests/host/{heap_stub.c,test_transformer.c} ../firmware/orbe-llm/main/{lang_model.c,transformer_step.c} -lm -o "$work/tr"
"$work/tr"
for dir in ../firmware/orbe-llm/main firmware_integration_p4/main firmware_integration_standalone firmware_integration; do
    for f in lang_model.c transformer_step.c main.c; do
        if test -f "$dir/$f"; then "$cc" -std=c11 -Wall -Wextra -Werror -fsyntax-only -Itests/host/stub "$dir/$f"; fi
    done
    echo "host syntax OK: $dir"
done
python tests/host/test_speculative.py
python tests/host/test_router_policy.py
python tests/test_orbe_v2.py
python - "$work" <<'PY'
from pathlib import Path
import sys
import orbe_v2_verified as m
from bench_orbe_v2 import export
c=m.config(V=64,T=8,d=32,L=2,H=4,F=32,r=4,E=2,p=8)
export(m.init(c,7),c,Path(sys.argv[1]))
PY
"$cc" "${flags[@]}" -I"$work" -I. tests/c/test_orbe_v2_runtime.c orbe_v2_runtime.c -lm -o "$work/v2"
"$work/v2"
