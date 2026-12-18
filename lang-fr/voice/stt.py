"""STT local francais (Whisper tiny via transformers). Banc hote uniquement.

Le modele est telecharge depuis Hugging Face au premier usage. Aucun acces
reseau n'est fait pendant la transcription. Pas de claim P4/firmware.
"""
from __future__ import annotations

from pathlib import Path
import math

import numpy as np

MAX_SECONDS = 30.0
DEFAULT_MODEL = "openai/whisper-tiny"


class WhisperSTT:
    """Transcription francaise locale, modele charge paresseusement."""

    def __init__(self, model: str = DEFAULT_MODEL, language: str = "fr"):
        if not isinstance(model, str) or not model.strip():
            raise ValueError("invalid model name")
        if not isinstance(language, str) or len(language) != 2:
            raise ValueError("invalid language code")
        self.model = model.strip()
        self.language = language
        self._pipe = None

    def _load(self):
        if self._pipe is None:
            from transformers import pipeline

            self._pipe = pipeline(
                "automatic-speech-recognition", model=self.model, device="cpu"
            )
        return self._pipe

    def transcribe(self, audio: np.ndarray, sample_rate: int = 16000) -> str:
        if not isinstance(audio, np.ndarray) or audio.ndim != 1:
            raise ValueError("audio must be a 1-D array")
        if type(sample_rate) is not int or not 8000 <= sample_rate <= 192000:
            raise ValueError("invalid sample rate")
        if audio.size == 0 or audio.size / sample_rate > MAX_SECONDS:
            raise ValueError("audio empty or longer than 30 s")
        if not np.isfinite(audio).all():
            raise ValueError("nonfinite audio")
        x = audio.astype(np.float32, copy=False)
        if sample_rate != 16000:
            try:
                from scipy.signal import resample_poly
                from math import gcd

                g = gcd(int(sample_rate), 16000)
                x = resample_poly(x, 16000 // g, int(sample_rate) // g).astype(np.float32)
            except ImportError:
                n = max(1, int(round(len(x) * 16000 / sample_rate)))
                x = np.interp(
                    np.linspace(0, max(0, len(x) - 1), n),
                    np.arange(len(x)), x,
                ).astype(np.float32)
        peak = float(np.max(np.abs(x))) if x.size else 0.0
        if peak > 0:
            x = x / peak
        result = self._load()(
            x,
            return_timestamps=False,
            generate_kwargs={"language": self.language, "task": "transcribe"},
        )
        text = result.get("text") if isinstance(result, dict) else None
        if not isinstance(text, str):
            raise ValueError("invalid transcription result")
        return " ".join(text.split())


def read_wav(path: str | Path, max_seconds: float = MAX_SECONDS) -> tuple[np.ndarray, int]:
    """Lit un WAV PCM (mono ou stereo) avec le module standard `wave`."""
    import wave

    with wave.open(str(path), "rb") as wf:
        sr = int(wf.getframerate())
        nch = int(wf.getnchannels())
        width = int(wf.getsampwidth())
        nframes = int(wf.getnframes())
        if sr <= 0 or nch < 1 or width not in (1, 2, 3, 4) or nframes <= 0:
            raise ValueError("unsupported wav")
        if nframes / sr > max_seconds:
            raise ValueError("wav longer than limit")
        raw = wf.readframes(nframes)
    if width == 1:
        data = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    elif width == 2:
        data = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    elif width == 3:
        b = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3).astype(np.int32)
        v = b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)
        v = np.where(v >= 0x800000, v - 0x1000000, v)
        data = v.astype(np.float32) / 8388608.0
    else:
        data = np.frombuffer(raw, dtype="<i4").astype(np.float32) / 2147483648.0
    if data.size != nframes * nch:
        raise ValueError("truncated wav")
    if not np.isfinite(data).all():
        raise ValueError("nonfinite wav")
    if nch > 1:
        data = data.reshape(-1, nch).mean(axis=1, dtype=np.float32)
    mono = data.reshape(-1)
    if mono.size == 0:
        raise ValueError("empty wav")
    return mono.astype(np.float32), sr
