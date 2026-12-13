import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

from vmt_intelligence.engines.adapters.ffmpeg_audio import (
    AudioStreamNotFoundError, FFmpegAudioExtractor,
)


class FFmpegAudioExtractorTests(unittest.TestCase):
    def test_extracts_first_audio_stream_with_bounded_command(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "clip.mp4"
            target = Path(folder) / "audio.wav"
            source.write_bytes(b"video")
            def run(command, **kwargs):
                if command[0] == "ffprobe":
                    return Mock(returncode=0, stdout=b"1\n", stderr=b"")
                target.write_bytes(b"RIFF" + bytes(40))
                return Mock(returncode=0, stdout=b"", stderr=b"")
            with patch("vmt_intelligence.engines.adapters.ffmpeg_audio.subprocess.run", side_effect=run) as called:
                result = FFmpegAudioExtractor(ffmpeg="ffmpeg", ffprobe="ffprobe").extract(
                    source, target, max_duration_seconds=60
                )
            self.assertEqual(result, target)
            ffmpeg_call = called.call_args_list[1].args[0]
            self.assertIn("0:a:0", ffmpeg_call)
            self.assertIn("60.0", ffmpeg_call)
            self.assertFalse(called.call_args_list[1].kwargs.get("shell", True))

    def test_no_audio_stream_is_reported_without_running_ffmpeg(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "clip.mp4"
            source.write_bytes(b"video")
            with patch("vmt_intelligence.engines.adapters.ffmpeg_audio.subprocess.run",
                       return_value=Mock(returncode=0, stdout=b"", stderr=b"")) as called:
                with self.assertRaises(AudioStreamNotFoundError):
                    FFmpegAudioExtractor(ffmpeg="ffmpeg", ffprobe="ffprobe").extract(
                        source, Path(folder) / "audio.wav"
                    )
            self.assertEqual(called.call_count, 1)

    def test_rejects_failed_decode_and_removes_partial_output(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "clip.mp4"
            target = Path(folder) / "audio.wav"
            source.write_bytes(b"video")
            def run(command, **kwargs):
                if command[0] == "ffprobe":
                    return Mock(returncode=0, stdout=b"0\n", stderr=b"")
                target.write_bytes(b"partial")
                return Mock(returncode=1, stdout=b"", stderr=b"decode failed")
            with patch("vmt_intelligence.engines.adapters.ffmpeg_audio.subprocess.run", side_effect=run):
                with self.assertRaises(ValueError):
                    FFmpegAudioExtractor(ffmpeg="ffmpeg", ffprobe="ffprobe").extract(source, target)
            self.assertFalse(target.exists())


if __name__ == "__main__":
    unittest.main()
