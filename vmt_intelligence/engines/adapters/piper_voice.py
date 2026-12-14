"""Optional local Piper text-to-speech adapter."""
from __future__ import annotations

from pathlib import Path
import wave


class PiperVoiceBackend:
    """Load a pre-provisioned Piper ONNX voice lazily; never download voices."""

    def __init__(self, model_path: str | Path, *, config_path: str | Path | None = None,
                 use_cuda: bool = False):
        self.model_path = Path(model_path).expanduser()
        self.config_path = Path(config_path).expanduser() if config_path else None
        self.use_cuda = use_cuda
        self._voice = None

    def _load(self):
        if self._voice is not None:
            return self._voice
        if not self.model_path.is_file():
            raise FileNotFoundError(f"Piper model file not found: {self.model_path}")
        if self.config_path is not None and not self.config_path.is_file():
            raise FileNotFoundError(f"Piper config file not found: {self.config_path}")
        try:
            from piper_tts import PiperVoice
        except ImportError as exc:
            raise RuntimeError("Install requirements-voice.txt to enable Piper text-to-speech.") from exc
        kwargs = {"use_cuda": self.use_cuda}
        if self.config_path is not None:
            kwargs["config_path"] = str(self.config_path)
        self._voice = PiperVoice.load(str(self.model_path), **kwargs)
        return self._voice

    def synthesize(self, text: str, output: Path, voice: str | None = None) -> Path:
        if voice and voice not in {self.model_path.stem, str(self.model_path)}:
            raise ValueError("Requested voice does not match the configured Piper model.")
        model = self._load()
        with wave.open(str(output), "wb") as wav_file:
            model.synthesize_wav(text, wav_file)
        return output
