"""Optional bounded FFmpeg audio extraction from a local video file."""
from __future__ import annotations

from pathlib import Path
import shutil
import subprocess


class AudioStreamNotFoundError(ValueError):
    """Raised when a video has no audio stream."""


class FFmpegAudioExtractor:
    """Extract the first audio stream to mono 16 kHz WAV without invoking a shell."""

    def __init__(self, *, ffmpeg: str | None = None, ffprobe: str | None = None,
                 timeout_seconds: float = 900, max_output_bytes: int = 100_000_000):
        self.ffmpeg = ffmpeg or shutil.which("ffmpeg")
        self.ffprobe = ffprobe or shutil.which("ffprobe")
        self.timeout_seconds = float(timeout_seconds)
        self.max_output_bytes = int(max_output_bytes)
        if self.timeout_seconds <= 0 or self.max_output_bytes < 1:
            raise ValueError("FFmpeg timeout and output limit must be positive.")

    def extract(self, video: str | Path, output: str | Path, *,
                max_duration_seconds: float = 900) -> Path:
        source, target = Path(video), Path(output)
        if not source.is_file():
            raise FileNotFoundError(source)
        if not self.ffmpeg or not self.ffprobe:
            raise RuntimeError("FFmpeg and ffprobe must be installed to extract video audio.")
        if max_duration_seconds <= 0:
            raise ValueError("max_duration_seconds must be positive.")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.unlink(missing_ok=True)
        try:
            probe = subprocess.run(
                [self.ffprobe, "-v", "error", "-select_streams", "a:0",
                 "-show_entries", "stream=index", "-of", "csv=p=0", str(source)],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                check=False, timeout=min(self.timeout_seconds, 30), shell=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise TimeoutError("FFprobe exceeded its inspection time limit.") from exc
        if probe.returncode != 0:
            raise ValueError("FFprobe could not inspect the uploaded video.")
        if not probe.stdout.strip():
            raise AudioStreamNotFoundError("The uploaded video has no audio stream.")
        command = [
            self.ffmpeg, "-nostdin", "-v", "error", "-i", str(source),
            "-map", "0:a:0", "-vn", "-ac", "1", "-ar", "16000",
            "-t", str(float(max_duration_seconds)), "-fs", str(self.max_output_bytes),
            "-f", "wav", str(target),
        ]
        try:
            result = subprocess.run(
                command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, check=False, timeout=self.timeout_seconds,
                shell=False,
            )
        except subprocess.TimeoutExpired as exc:
            target.unlink(missing_ok=True)
            raise TimeoutError("FFmpeg audio extraction exceeded its time limit.") from exc
        if result.returncode != 0 or not target.is_file():
            target.unlink(missing_ok=True)
            raise ValueError("FFmpeg could not decode the video's audio stream.")
        if target.stat().st_size > self.max_output_bytes:
            target.unlink(missing_ok=True)
            raise ValueError("Extracted audio exceeds the configured output limit.")
        if target.stat().st_size < 44:
            target.unlink(missing_ok=True)
            raise ValueError("FFmpeg produced an invalid or empty WAV file.")
        return target
