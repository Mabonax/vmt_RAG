"""Optional OpenCV video frame sampler backed by the existing vision engine."""
from __future__ import annotations

from pathlib import Path

from vmt_intelligence.engines.video import VideoEngine, VideoSummary


class OpenCVVideoAdapter:
    """Sample bounded video frames and describe them with a configured VisionEngine.

    Audio extraction/transcription is deliberately separate and is not performed here.
    """

    def __init__(self, vision_engine, *, max_duration_seconds: float = 900):
        if max_duration_seconds <= 0:
            raise ValueError("max_duration_seconds must be positive.")
        self.vision_engine = vision_engine
        self.max_duration_seconds = max_duration_seconds

    def analyze(self, video: str | Path, *, interval: float = 5,
                max_frames: int = 12, question: str = "Describe the scene.",
                include_ocr: bool = False) -> VideoSummary:
        path = Path(video)
        if not path.is_file():
            raise FileNotFoundError(path)
        if not 1 <= max_frames <= 20:
            raise ValueError("max_frames must be between 1 and 20.")
        if not 1 <= interval <= 60:
            raise ValueError("interval must be between 1 and 60 seconds.")
        if not question.strip() or len(question) > 2000:
            raise ValueError("Question must contain 1 to 2000 characters.")
        try:
            import cv2
        except ImportError as exc:
            raise RuntimeError("Install requirements-video.txt to enable video frame analysis.") from exc

        capture = cv2.VideoCapture(str(path))
        if not capture.isOpened():
            capture.release()
            raise ValueError("Video could not be opened by the configured decoder.")
        try:
            fps = float(capture.get(cv2.CAP_PROP_FPS))
            frame_count = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
            if fps <= 0 or frame_count <= 0:
                raise ValueError("Video metadata does not contain a valid frame rate and frame count.")
            duration = frame_count / fps
            if duration <= 0 or duration > self.max_duration_seconds:
                raise ValueError("Video duration is outside the configured analysis limit.")
            timestamps = VideoEngine.sample_timestamps(duration, interval, max_frames=max_frames)
            frames: list[tuple[float, str]] = []
            ocr_frames: list[tuple[float, str]] = []
            for timestamp in timestamps:
                capture.set(cv2.CAP_PROP_POS_MSEC, timestamp * 1000)
                success, frame = capture.read()
                if not success or frame is None:
                    continue
                encoded_ok, encoded = cv2.imencode(".jpg", frame)
                if not encoded_ok:
                    continue
                image_bytes = encoded.tobytes()
                description = self.vision_engine.describe_bytes(
                    image_bytes, question, mime_type="image/jpeg"
                )
                frames.append((timestamp, description.text))
                if include_ocr:
                    recognized = self.vision_engine.describe_bytes(
                        image_bytes,
                        "Transcribe all visible text exactly. Preserve line breaks; do not summarize.",
                        mime_type="image/jpeg",
                    )
                    ocr_frames.append((timestamp, recognized.text))
            if not frames:
                raise ValueError("No decodable video frames were available at the requested sample points.")
            return VideoSummary(tuple(frames), None, duration, tuple(ocr_frames))
        finally:
            capture.release()
