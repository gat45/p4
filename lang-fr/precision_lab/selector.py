"""Selection deterministe d'un profil de quantification sous budget.

Ne modifie pas le firmware : Q8 reste le defaut. Un profil experimental n'est
propose que si allow_experimental=True, que le budget est respecte et que la
degradation de PPL reste sous max_ppl_ratio. Le resultat est un nom de profil,
pas une promotion automatique.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def select_profile(table: dict, budget_bytes: int, max_ppl_ratio: float = 1.05,
                   allow_experimental: bool = False, default: str = "Q8") -> dict:
    if not isinstance(table, dict) or not table or default not in table:
        raise ValueError("table must contain the default profile")
    if type(budget_bytes) is not int or budget_bytes <= 0:
        raise ValueError("invalid budget")
    if not (isinstance(max_ppl_ratio, (int, float)) and 1.0 <= max_ppl_ratio <= 10.0):
        raise ValueError("invalid max_ppl_ratio")
    base = table[default]
    if not isinstance(base, dict) or not isinstance(base.get("ppl"), (int, float)):
        raise ValueError("default profile has no ppl")
    base_ppl = float(base["ppl"])
    if base_ppl <= 0:
        raise ValueError("invalid default ppl")
    chosen = default
    for name, row in table.items():
        if name == default or not isinstance(row, dict):
            continue
        size = row.get("bytes")
        ppl = row.get("ppl")
        if type(size) is not int or size <= 0:
            continue
        if not isinstance(ppl, (int, float)) or ppl <= 0:
            continue
        if not allow_experimental and not bool(row.get("experimental", False)):
            continue
        if size > budget_bytes or float(ppl) > base_ppl * max_ppl_ratio:
            continue
        cur = table[chosen]
        if size < cur["bytes"] or (size == cur["bytes"] and ppl < cur["ppl"]):
            chosen = name
    row = table[chosen]
    return {
        "selected": chosen,
        "is_default": chosen == default,
        "bytes": row["bytes"],
        "ppl": row["ppl"],
        "budget": budget_bytes,
        "ppl_ratio": float(row["ppl"]) / base_ppl,
        "allow_experimental": bool(allow_experimental),
        "max_ppl_ratio": max_ppl_ratio,
        "deployment": "suggestion seulement; Q8 reste le defaut de production",
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", type=Path, required=True)
    ap.add_argument("--budget", type=int, required=True)
    ap.add_argument("--max-ppl-ratio", type=float, default=1.05)
    ap.add_argument("--allow-experimental", action="store_true")
    args = ap.parse_args(argv)
    raw = json.loads(args.results.read_text(encoding="utf-8"))
    table = {}
    for name, row in raw.items():
        if isinstance(row, dict) and {"bytes", "ppl"} <= set(row):
            table[name] = row
    print(json.dumps(
        select_profile(table, args.budget, args.max_ppl_ratio, args.allow_experimental),
        indent=2, ensure_ascii=False,
    ))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
