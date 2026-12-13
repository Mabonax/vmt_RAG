"""Optional faster-whisper speech backend; CPU/int8 by default."""
from pathlib import Path
from vmt_intelligence.engines.speech import Transcript


class FasterWhisperBackend:
    def __init__(self, model_size: str = "small", *, device: str = "cpu",
                 compute_type: str = "int8", model=None):
        self.model_size, self.device, self.compute_type = model_size, device, compute_type
        self._model = model

    def _load(self):
        if self._model is None:
            try:
                from faster_whisper import WhisperModel
            except ImportError as exc:
                raise RuntimeError("Install requirements-speech.txt to enable faster-whisper.") from exc
            self._model = WhisperModel(self.model_size, device=self.device,
                                       compute_type=self.compute_type)
        return self._model

    def transcribe(self, audio: Path, language: str | None = None) -> Transcript:
        segments, info = self._load().transcribe(str(audio), language=language,
                                                  vad_filter=True, word_timestamps=False)
        rows = []
        text = []
        for segment in segments:
            value = segment.text.strip()
            if value:
                text.append(value)
                rows.append({"start": float(segment.start), "end": float(segment.end),
                             "text": value, "confidence": max(0.0, min(1.0, 1.0 - float(segment.no_speech_prob)))})
        return Transcript(" ".join(text), getattr(info, "language", language), tuple(rows), audio.name)
