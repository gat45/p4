"""Pipeline voix hote : audio -> STT -> agent -> TTS -> audio.

Les backends sont injectes (stt/tts/agent). Aucun outil n'est appele ici :
les actions passent par tool_calling avec validation et confirmation.
"""
from __future__ import annotations

from .tts import normalize_text

MAX_REPLY_CHARS = 500


def run_text_turn(text: str, agent, tts) -> dict:
    clean = normalize_text(text, MAX_CHARS_FOR_INPUT)
    reply = agent(clean)
    if not isinstance(reply, str) or not reply.strip():
        raise ValueError("agent returned empty reply")
    reply_clean = normalize_text(reply, MAX_REPLY_CHARS)
    audio = tts.synthesize(reply_clean)
    return {
        "transcript": clean,
        "reply": reply_clean,
        "audio": audio,
        "sample_rate": int(tts.sample_rate),
    }


def run_voice_turn(audio, sample_rate: int, agent, stt, tts) -> dict:
    transcript = stt.transcribe(audio, sample_rate)
    if not isinstance(transcript, str) or not transcript.strip():
        raise ValueError("empty transcript")
    return run_text_turn(transcript, agent, tts)


MAX_CHARS_FOR_INPUT = 500
