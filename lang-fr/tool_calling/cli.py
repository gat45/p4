"""CLI hote : un tour d'outils ORBE avec un vrai modele.

Exemples depuis lang-fr :
  python -m tool_calling.cli --message "Quelle memoire est libre ?" \
      --provider local --model Qwen/Qwen2.5-0.5B-Instruct --free-ram 2048 \
      --ram-reserve 512 --active-neurons 39 --total-neurons 100 --audio-active
  python -m tool_calling.cli --provider openai --base-url http://127.0.0.1:11434/v1 \
      --model qwen2.5:0.5b --message "..."
Les outils restent en lecture seule et sont valides avant execution.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tool_calling.parallel import Snapshot, run_turn
from tool_calling.adapters import LocalTransformersModel, openai_compatible


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--message", required=True)
    ap.add_argument("--provider", choices=("local", "openai"), default="local")
    ap.add_argument("--model", required=True)
    ap.add_argument("--base-url")
    ap.add_argument("--api-key")
    ap.add_argument("--timeout", type=float, default=120.0)
    ap.add_argument("--free-ram", type=int, default=2048)
    ap.add_argument("--ram-reserve", type=int, default=512)
    ap.add_argument("--active-neurons", type=int, default=39)
    ap.add_argument("--total-neurons", type=int, default=100)
    ap.add_argument("--audio-active", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    snapshot = Snapshot(
        args.free_ram, args.ram_reserve, args.active_neurons,
        args.total_neurons, bool(args.audio_active),
    )
    if args.provider == "local":
        base_model = LocalTransformersModel(args.model)
    else:
        base_model = openai_compatible(
            base_url=args.base_url, api_key=args.api_key,
            model=args.model, timeout=args.timeout,
        )

    trace = []

    def model(messages, tools, parallel_tool_calls):
        msg = base_model(messages=messages, tools=tools, parallel_tool_calls=parallel_tool_calls)
        if isinstance(msg, dict) and msg.get("tool_calls"):
            trace.append(msg["tool_calls"])
        return msg

    final = run_turn(
        model,
        [{"role": "user", "content": args.message}],
        snapshot,
    )
    result = {
        "message": args.message,
        "reply": final["content"],
        "tool_call_batches": trace,
        "tools_executed": sum(len(b) for b in trace),
    }
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        print("Reponse:", result["reply"])
        print("Appels outils:", result["tools_executed"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
