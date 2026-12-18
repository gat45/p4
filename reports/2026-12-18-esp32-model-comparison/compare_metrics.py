#!/usr/bin/env python3
"""Summarize the P4 scale benchmark; no training or device measurement."""
import argparse
import hashlib
import json
from pathlib import Path
from statistics import mean

def summarize(path):
    data = path.read_bytes()
    doc = json.loads(data)
    expected = ["mingru224", "dense3_96", "one_144"]
    variants = ["fp32", "ptq2", "ptq3", "ptq4"]
    seeds = doc["seed_list"]
    if not seeds or len(set(seeds)) != len(seeds):
        raise ValueError("Invalid benchmark seeds")
    out = {"source_sha256": hashlib.sha256(data).hexdigest(),
           "seeds": seeds, "rows": {}}
    for arm in expected:
        rows = [r for r in doc["rows"] if r["arm"] == arm]
        if sorted(r["seed"] for r in rows) != sorted(seeds):
            raise ValueError(f"{arm}: missing or duplicate seed")
        first = rows[0]
        if any((r["params"], r["state_bytes_fp16"]) !=
               (first["params"], first["state_bytes_fp16"]) for r in rows):
            raise ValueError(f"{arm}: inconsistent dimensions")
        record = {"params": first["params"],
                  "state_fp16_bytes": first["state_bytes_fp16"], "variants": {}}
        for v in variants:
            vals = [r["variants"][v] for r in rows]
            if len({x["payload"] for x in vals}) != 1:
                raise ValueError(f"{arm}/{v}: inconsistent size")
            record["variants"][v] = {
                "payload_bytes": vals[0]["payload"],
                "ppl_mean": mean(x["test"]["ppl"] for x in vals),
                "top1_mean": mean(x["test"]["top1"] for x in vals),
                "ppl_per_seed": [x["test"]["ppl"] for x in vals],
            }
        out["rows"][arm] = record
    a, b, c = (out["rows"][arm] for arm in expected)
    ppl = lambda x: x["variants"]["ptq3"]["ppl_mean"]
    out["derived"] = {
        "ppl_reduction_vs_l3_pct": 100*(1-ppl(a)/ppl(b)),
        "ppl_reduction_vs_l1_pct": 100*(1-ppl(a)/ppl(c)),
        "state_ratio": b["state_fp16_bytes"]/a["state_fp16_bytes"],
        "external_hardware_claims_reproduced": False,
    }
    return out

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scale_json", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    result = json.dumps(summarize(args.scale_json), indent=2, allow_nan=False) + "\n"
    if args.out:
        args.out.write_text(result)
    else:
        print(result, end="")
