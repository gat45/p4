"""TTS local francais (MMS-TTS-fra, VITS). Banc hote uniquement.

Voix synthetique generique ; aucun claim firmware ni qualite percue.
"""
from __future__ import annotations

from pathlib import Path
import re

import numpy as np

DEFAULT_MODEL = "facebook/mms-tts-fra"
MAX_CHARS = 500


def normalize_text(text: str, max_chars: int = MAX_CHARS) -> str:
    if not isinstance(text, str):
        raise ValueError("text must be a string")
    clean = " ".join(text.split())
    if not clean or len(clean) > max_chars:
        raise ValueError("text empty or too long")
    if not re.search(r"[0-9A-Za-zÀ-ÖØ-öø-ÿ]", clean):
        raise ValueError("text has no speakable character")
    return clean


class MmsTTS:
    """Synthese vocale francaise locale, modele charge paresseusement."""

    def __init__(self, model: str = DEFAULT_MODEL):
        if not isinstance(model, str) or not model.strip():
            raise ValueError("invalid model name")
        self.model = model.strip()
        self._tokenizer = None
        self._model = None
        self._sample_rate = None

    def _load(self):
        if self._model is None:
            from transformers import AutoTokenizer, VitsModel

            self._tokenizer = AutoTokenizer.from_pretrained(self.model)
            self._model = VitsModel.from_pretrained(self.model)
            self._model.eval()
            self._sample_rate = int(self._model.config.sampling_rate)
        return self._tokenizer, self._model

    @property
    def sample_rate(self) -> int:
        if self._sample_rate is None:
            self._load()
        return self._sample_rate

    def synthesize(self, text: str) -> np.ndarray:
        clean = normalize_text(text)
        tokenizer, model = self._load()
        import torch

        inputs = tokenizer(clean, return_tensors="pt")
        with torch.no_grad():
            waveform = model(**inputs).waveform
        audio = waveform.detach().cpu().numpy().reshape(-1).astype(np.float32)
        if audio.size == 0 or not np.isfinite(audio).all():
            raise ValueError("invalid synthesized audio")
        return np.clip(audio, -1.0, 1.0)


def write_wav(path: str | Path, audio: np.ndarray, sample_rate: int) -> Path:
    """Ecrit un WAV PCM16 mono avec le module standard `wave`."""
    import wave

    if not isinstance(audio, np.ndarray) or audio.ndim != 1 or audio.size == 0:
        raise ValueError("invalid audio")
    if not np.isfinite(audio).all():
        raise ValueError("nonfinite audio")
    if type(sample_rate) is not int or not 8000 <= sample_rate <= 192000:
        raise ValueError("invalid sample rate")
    pcm = np.clip(np.rint(audio * 32767.0), -32768, 32767).astype("<i2")
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm.tobytes())
    return out
