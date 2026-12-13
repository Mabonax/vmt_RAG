"""Coordinate timestamped video frames, OCR and speech into one evidence timeline."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from vmt_intelligence.engines.adapters.ffmpeg_audio import (
    AudioStreamNotFoundError, FFmpegAudioExtractor,
)
from vmt_intelligence.engines.adapters.opencv_video import OpenCVVideoAdapter
from vmt_intelligence.engines.speech import SpeechEngine


@dataclass(frozen=True)
class MultimodalVideoResult:
    duration_seconds: float
    frames: tuple[dict, ...]
    ocr_frames: tuple[dict, ...]
    transcript: str | None
    transcript_segments: tuple[dict, ...]
    timeline: tuple[dict, ...]
    audio_status: str
    language: str | None = None


class MultimodalVideoPipeline:
    """Compose existing vision and speech engines; never indexes uploaded media."""

    def __init__(self, vision_engine, *, speech_engine: SpeechEngine | None = None,
                 audio_extractor: FFmpegAudioExtractor | None = None,
                 max_duration_seconds: float = 900):
        self.video = OpenCVVideoAdapter(
            vision_engine, max_duration_seconds=max_duration_seconds
        )
        self.speech_engine = speech_engine
        self.audio_extractor = audio_extractor
        self.max_duration_seconds = float(max_duration_seconds)

    def analyze(self, video: str | Path, *, audio_output: str | Path | None = None,
                include_audio: bool = False, language: str | None = None,
                interval: float = 5, max_frames: int = 12,
                question: str = "Describe the key events and visual content.",
                include_ocr: bool = False) -> MultimodalVideoResult:
        summary = self.video.analyze(
            video, interval=interval, max_frames=max_frames,
            question=question, include_ocr=include_ocr,
        )
        frames = tuple(
            {"timestamp_seconds": timestamp, "description": description}
            for timestamp, description in summary.frames
        )
        ocr = tuple(
            {"timestamp_seconds": timestamp, "text": text}
            for timestamp, text in summary.ocr_frames
        )
        transcript = None
        segments: tuple[dict, ...] = ()
        audio_status = "not_requested"
        detected_language = None
        if include_audio:
            if self.speech_engine is None or self.audio_extractor is None:
                raise RuntimeError("Audio extraction and speech-to-text are not configured.")
            if audio_output is None:
                raise ValueError("An audio_output path is required when audio analysis is enabled.")
            try:
                extracted = self.audio_extractor.extract(
                    video, audio_output, max_duration_seconds=self.max_duration_seconds
                )
            except AudioStreamNotFoundError:
                audio_status = "no_audio_track"
            else:
                result = self.speech_engine.transcribe(extracted, language)
                transcript = result.text
                segments = tuple(result.segments)
                detected_language = result.language
                audio_status = "transcribed" if segments or transcript else "no_speech_detected"

        events: list[dict] = []
        for frame in frames:
            events.append({"timestamp_seconds": frame["timestamp_seconds"],
                           "event_type": "visual", "content": frame["description"]})
        for item in ocr:
            events.append({"timestamp_seconds": item["timestamp_seconds"],
                           "event_type": "on_screen_text", "content": item["text"]})
        for segment in segments:
            events.append({"timestamp_seconds": segment["start"],
                           "end_seconds": segment["end"], "event_type": "speech",
                           "content": segment["text"],
                           "confidence": segment.get("confidence"),
                           "speaker": segment.get("speaker")})
        events.sort(key=lambda event: (
            float(event["timestamp_seconds"]),
            {"speech": 0, "visual": 1, "on_screen_text": 2}.get(event["event_type"], 9),
        ))
        return MultimodalVideoResult(
            duration_seconds=float(summary.duration or 0),
            frames=frames, ocr_frames=ocr, transcript=transcript,
            transcript_segments=segments, timeline=tuple(events),
            audio_status=audio_status, language=detected_language,
        )
