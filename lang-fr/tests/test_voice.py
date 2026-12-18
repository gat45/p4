"""Tests du banc voix hote (backends injectes ; test reel opt-in)."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from voice.pipeline import run_text_turn, run_voice_turn
from voice.tts import normalize_text, write_wav


class FakeSTT:
    def __init__(self, text):
        self.text = text

    def transcribe(self, audio, sample_rate):
        assert audio.ndim == 1 and sample_rate == 16000
        return self.text


class FakeTTS:
    sample_rate = 16000

    def __init__(self):
        self.seen = []

    def synthesize(self, text):
        self.seen.append(text)
        return np.zeros(160, dtype=np.float32)


def test_text_turn_orders_agent_and_tts():
    tts = FakeTTS()
    seen = []
    out = run_text_turn("  Bonjour   ORBE ", lambda t: seen.append(t) or "Salut", tts)
    assert seen == ["Bonjour ORBE"]
    assert out["transcript"] == "Bonjour ORBE"
    assert out["reply"] == "Salut"
    assert tts.seen == ["Salut"]
    assert out["sample_rate"] == 16000


def test_voice_turn_uses_transcript():
    tts = FakeTTS()
    out = run_voice_turn(np.zeros(160, np.float32), 16000, lambda t: "Réponse: " + t, FakeSTT("bonjour"), tts)
    assert out["reply"] == "Réponse: bonjour"


def test_invalid_inputs_rejected():
    tts = FakeTTS()
    with pytest.raises(ValueError):
        run_text_turn("", lambda t: "ok", tts)
    with pytest.raises(ValueError):
        run_text_turn("salut", lambda t: "   ", tts)
    with pytest.raises(ValueError):
        run_text_turn("salut", lambda t: "x" * 501, tts)
    with pytest.raises(ValueError):
        run_voice_turn(np.zeros(10, np.float32), 16000, lambda t: "ok", FakeSTT("  "), tts)
    with pytest.raises(ValueError):
        normalize_text("!!!")
    with pytest.raises(ValueError):
        normalize_text("a" * 501)


def test_write_wav(tmp_path):
    p = write_wav(tmp_path / "a.wav", np.zeros(80, np.float32), 16000)
    assert p.is_file() and p.stat().st_size > 44
    with pytest.raises(ValueError):
        write_wav(tmp_path / "b.wav", np.array([np.nan], np.float32), 16000)


def test_dummy_accounting():
    # Rappel explicite : ces tests ne chargent aucun modele.
    assert os.environ.get("ORBE_VOICE_REAL") is None or os.environ.get("ORBE_VOICE_REAL") in ("0", "1")


@pytest.mark.skipif(os.environ.get("ORBE_VOICE_REAL") != "1",
                    reason="definir ORBE_VOICE_REAL=1 pour charger Whisper+MMS")
def test_real_tts_stt_roundtrip(tmp_path):
    from voice.stt import WhisperSTT
    from voice.tts import MmsTTS

    tts = MmsTTS()
    audio = tts.synthesize("Bonjour, je suis Orbe.")
    path = write_wav(tmp_path / "tts.wav", audio, tts.sample_rate)
    from voice.stt import read_wav

    wav, sr = read_wav(path)
    text = WhisperSTT().transcribe(wav, sr)
    assert "orbe" in text.lower() or "bonjour" in text.lower()
