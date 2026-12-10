"""Video ingestion orchestrator. Frame extraction and audio transcription are adapters."""
from dataclasses import dataclass
from pathlib import Path
from typing import Callable


@dataclass(frozen=True)
class VideoSummary:
    frames: tuple[tuple[float, str], ...]
    transcript: str | None = None


class VideoEngine:
    def __init__(self, frame_describer: Callable[[Path, float], str], transcriber: Callable[[Path], str] | None = None):
        self.frame_describer, self.transcriber = frame_describer, transcriber

    def analyze(self, video: str | Path, timestamps: list[float], include_audio: bool = False) -> VideoSummary:
        path = Path(video)
        if not path.is_file():
            raise FileNotFoundError(path)
        if any(t < 0 for t in timestamps):
            raise ValueError("Frame timestamps must be non-negative.")
        frames = tuple((t, self.frame_describer(path, t)) for t in sorted(set(timestamps)))
        transcript = None
        if include_audio:
            if self.transcriber is None:
                raise RuntimeError("Audio analysis requested but no transcriber is configured.")
            transcript = self.transcriber(path)
        return VideoSummary(frames, transcript)
