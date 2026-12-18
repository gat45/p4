"""CLI banc voix : texte ou WAV -> reponse -> WAV.

Usage depuis lang-fr :
  python -m voice.cli --text "Bonjour Orbe" --out /tmp/reply.wav
  python -m voice.cli --wav question.wav --out /tmp/reply.wav
Agent par defaut : echo local. `--agent openai` utilise un endpoint compatible
OpenAI (ORBE_LLM_BASE_URL, ORBE_LLM_MODEL, ORBE_LLM_API_KEY).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .pipeline import run_text_turn, run_voice_turn
from .stt import DEFAULT_MODEL as STT_MODEL, WhisperSTT, read_wav
from .tts import DEFAULT_MODEL as TTS_MODEL, MmsTTS, write_wav


def echo_agent(text: str) -> str:
    return f"Vous avez dit : {text}"


def make_openai_agent(model: str, base_url: str | None, api_key: str | None):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from tool_calling.adapters import openai_compatible

    call = openai_compatible(base_url=base_url, api_key=api_key, model=model)

    def agent(text: str) -> str:
        resp = call(
            messages=[
                {"role": "system", "content": "Tu es ORBE, assistant francophone bref et clair."},
                {"role": "user", "content": text},
            ],
            tools=[],
            parallel_tool_calls=False,
        )
        content = resp.get("content")
        if not isinstance(content, str):
            raise ValueError("model returned no text")
        return content

    return agent


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--text")
    src.add_argument("--wav", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--stt-model", default=STT_MODEL)
    ap.add_argument("--tts-model", default=TTS_MODEL)
    ap.add_argument("--agent", choices=("echo", "openai"), default="echo")
    ap.add_argument("--model", help="modele chat pour --agent openai")
    ap.add_argument("--base-url")
    ap.add_argument("--api-key")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    if args.agent == "openai" and not args.model:
        ap.error("--model requis avec --agent openai")

    tts = MmsTTS(args.tts_model)
    if args.agent == "openai":
        agent = make_openai_agent(args.model, args.base_url, args.api_key)
    else:
        agent = echo_agent

    if args.wav is not None:
        audio, sr = read_wav(args.wav)
        result = run_voice_turn(audio, sr, agent, WhisperSTT(args.stt_model), tts)
    else:
        result = run_text_turn(args.text, agent, tts)
    out = write_wav(args.out, result["audio"], result["sample_rate"])
    summary = {
        "transcript": result["transcript"],
        "reply": result["reply"],
        "sample_rate": result["sample_rate"],
        "samples": int(result["audio"].size),
        "out": str(out),
    }
    if args.json:
        print(json.dumps(summary, ensure_ascii=False))
    else:
        print("Entree :", summary["transcript"])
        print("Reponse:", summary["reply"])
        print("Audio  :", summary["out"], f"({summary['sample_rate']} Hz, {summary['samples']} echantillons)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
