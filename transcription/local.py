import sys
import wave
from io import BytesIO
from pathlib import Path
from typing import Protocol

HINGLISH_AUTO = "hinglish-auto"
SAMPLE_RATE = 16000


def has_hindi_evidence(probabilities):
    scores = dict(probabilities)
    hindi = scores.get("hi", 0)
    other = max(
        (score for language, score in scores.items() if language not in {"en", "hi"}), default=0
    )
    return hindi >= 0.15 and hindi >= 2 * other


class Transcriber(Protocol):
    def transcribe(self, pcm: bytes, rate: int, language: str | None) -> str: ...


class FasterWhisper:
    def __init__(self, model: str, device: str = "cpu"):
        from faster_whisper import WhisperModel

        if model == "base" and getattr(sys, "frozen", False):
            model = str(Path(__file__).resolve().parents[1] / "models" / "whisper-base")
        compute_type = "int8_float16" if device == "cuda" else "int8"
        self.model = WhisperModel(
            model, device=device, compute_type=compute_type, local_files_only=True
        )

    def warm_up(self):
        import numpy as np

        # Consume a synthetic segment to initialize CUDA kernels and decoder caches.
        segments, _ = self.model.transcribe(
            np.zeros(16000, dtype=np.float32),
            language="en",
            beam_size=1,
            max_new_tokens=1,
        )
        for _ in segments:
            pass

    def transcribe(self, pcm, rate, language):
        with BytesIO() as audio:
            with wave.open(audio, "wb") as wav:
                wav.setparams((1, 2, rate, 0, "NONE", "not compressed"))
                wav.writeframes(pcm)
            audio.seek(0)
            if language == HINGLISH_AUTO:
                segments = self.transcribe_hinglish(audio)
            else:
                segments, _ = self.model.transcribe(audio, language=language, vad_filter=True)
            return "".join(segment.text for segment in segments).strip()

    def transcribe_hinglish(self, audio):
        from faster_whisper.audio import decode_audio

        samples = decode_audio(audio, sampling_rate=SAMPLE_RATE)
        segments, info = self.model.transcribe(samples, vad_filter=True)
        if info.language in ("en", "ur") and len(samples) >= 8 * SAMPLE_RATE:
            # The first 30-second encoder window can let English dominate mixed speech.
            # A separate look at the end can reveal Hindi without decoding the text twice.
            _, _, probabilities = self.model.detect_language(
                audio=samples[-8 * SAMPLE_RATE :], vad_filter=True
            )
            if has_hindi_evidence(probabilities):
                segments, _ = self.model.transcribe(samples, language="hi", vad_filter=True)
        return segments
