"""Bounded video sampling and multimodal coordination over injected adapters."""
from dataclasses import dataclass
from pathlib import Path
from typing import Callable


@dataclass(frozen=True)
class VideoSummary:
    frames: tuple[tuple[float, str], ...]
    transcript: str | None = None
    duration: float | None = None
    ocr_frames: tuple[tuple[float, str], ...] = ()


class VideoEngine:
    def __init__(self, frame_describer: Callable[[Path, float], str],
                 transcriber: Callable[[Path], str] | None = None,
                 frame_ocr: Callable[[Path, float], str] | None = None,
                 max_frames: int = 120):
        if max_frames < 1:
            raise ValueError("max_frames must be positive.")
        self.frame_describer, self.transcriber = frame_describer, transcriber
        self.frame_ocr, self.max_frames = frame_ocr, max_frames

    @staticmethod
    def sample_timestamps(duration: float, interval: float, *, max_frames: int = 120) -> list[float]:
        if duration <= 0 or interval <= 0 or max_frames < 1:
            raise ValueError("duration, interval and max_frames must be positive.")
        count = min(max_frames, int(duration // interval) + 1)
        return [min(duration, round(i * interval, 3)) for i in range(count)]

    def analyze(self, video: str | Path, timestamps: list[float] | None = None,
                include_audio: bool = False, *, duration: float | None = None,
                interval: float | None = None, include_ocr: bool = False) -> VideoSummary:
        path = Path(video)
        if not path.is_file():
            raise FileNotFoundError(path)
        if timestamps is None:
            if duration is None or interval is None:
                raise ValueError("Pass timestamps or both duration and interval.")
            timestamps = self.sample_timestamps(duration, interval, max_frames=self.max_frames)
        ordered = sorted(set(float(t) for t in timestamps))
        if any(t < 0 or (duration is not None and t > duration) for t in ordered):
            raise ValueError("Frame timestamps must be non-negative and within duration.")
        if len(ordered) > self.max_frames:
            raise ValueError(f"Requested {len(ordered)} frames; configured maximum is {self.max_frames}.")
        if include_ocr and self.frame_ocr is None:
            raise RuntimeError("Frame OCR requested but no OCR callback is configured.")
        frames = tuple((t, self.frame_describer(path, t)) for t in ordered)
        ocr_frames = tuple((t, self.frame_ocr(path, t)) for t in ordered) if include_ocr else ()
        transcript = None
        if include_audio:
            if self.transcriber is None:
                raise RuntimeError("Audio analysis requested but no transcriber is configured.")
            transcript = self.transcriber(path)
        return VideoSummary(frames, transcript, duration, ocr_frames)
