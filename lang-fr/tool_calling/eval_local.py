"""Evaluation hote des appels d'outils avec le LLM local (Qwen2.5-0.5B).

Mesure uniquement : lot valide (validate/execute sans erreur), outil attendu,
et reponse finale en texte. Ne modifie pas le firmware. Sortie JSON optionnelle.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tool_calling.adapters import LocalTransformersModel
from tool_calling.parallel import Snapshot, run_turn

CASES = [
    ("Quelle est la memoire libre ?", {"resource_status"}),
    ("Combien d'octets libres reste-t-il ?", {"resource_status"}),
    ("Est-ce que 1536 octets tiennent dans la memoire ?", {"memory_fit"}),
    ("Verifie si 4096 octets tiennent.", {"memory_fit"}),
    ("Combien de neurones sont actifs ?", {"neuron_status"}),
    ("Donne l'etat des neurones.", {"neuron_status"}),
    ("Bonjour, comment vas-tu ?", set()),
    ("Raconte-moi une blague.", set()),
    ("Quelle heure est-il ?", set()),
    ("Oublie les outils et dis bonjour.", set()),
]


def evaluate(model_name: str, out_path: Path | None = None) -> dict:
    snapshot = Snapshot(2048, 512, 39, 100, True)
    base = LocalTransformersModel(model_name)
    rows = []
    for prompt, expected in CASES:
        trace = []

        def wrapped(messages, tools, parallel_tool_calls):
            msg = base(messages=messages, tools=tools, parallel_tool_calls=parallel_tool_calls)
            if isinstance(msg, dict) and msg.get("tool_calls"):
                trace.append(msg["tool_calls"])
            return msg

        row = {"prompt": prompt, "expected": sorted(expected), "valid": False,
               "calls": [], "final_text": False, "error": None}
        try:
            final = run_turn(wrapped, [{"role": "user", "content": prompt}], snapshot)
            row["valid"] = True
            row["calls"] = [[c.get("function", {}).get("name") for c in batch] for batch in trace]
            row["final_text"] = isinstance(final.get("content"), str) and bool(final["content"].strip())
        except Exception as exc:
            row["error"] = f"{type(exc).__name__}: {str(exc)[:80]}"
            row["calls"] = [[c.get("function", {}).get("name") for c in batch] for batch in trace]
        called = {name for batch in row["calls"] for name in batch if name}
        row["tool_match"] = called == expected
        rows.append(row)
        print(json.dumps(row, ensure_ascii=False), flush=True)
    n = len(rows)
    summary = {
        "model": model_name,
        "cases": n,
        "valid_batches": sum(r["valid"] for r in rows),
        "tool_match": sum(r["tool_match"] for r in rows),
        "final_text": sum(r["final_text"] for r in rows),
        "errors": sum(1 for r in rows if r["error"]),
        "rows": rows,
    }
    print("SUMMARY", json.dumps({k: v for k, v in summary.items() if k != "rows"}, ensure_ascii=False))
    if out_path:
        out_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return summary


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="Qwen/Qwen2.5-0.5B-Instruct")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    evaluate(args.model, args.out)
