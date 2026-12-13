import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

from vmt_intelligence.api.app import create_app
from vmt_intelligence.engines.speech import SpeechEngine, Transcript
from vmt_intelligence.engines.vision import VisionResult


class VideoCapture:
    def __init__(self, _path): pass
    def isOpened(self): return True
    def get(self, prop): return 5.0 if prop == 5 else 15.0 if prop == 7 else 0.0
    def set(self, _prop, _value): return True
    def read(self): return True, object()
    def release(self): pass


class VideoVision:
    def describe_bytes(self, _data, _question, *, mime_type):
        return VisionResult("A person is presenting.", "fake-vision")


class VideoSpeechBackend:
    def transcribe(self, path, language=None):
        return Transcript("The launch is complete.", "en", (
            {"start": 0.7, "end": 1.9, "text": "The launch is complete.",
             "speaker": None, "confidence": 0.96},
        ), Path(path).name)


class FakeExtractor:
    def extract(self, video, output, *, max_duration_seconds):
        Path(output).write_bytes(b"RIFF" + bytes(64))
        return Path(output)


class MultimodalVideoApiTests(unittest.TestCase):
    def test_authenticated_video_endpoint_returns_aligned_audio_and_visual_timeline(self):
        with tempfile.TemporaryDirectory() as folder:
            media_temp = Path(folder) / "media"
            with patch.dict(os.environ, {"VMT_MEDIA_TEMP": str(media_temp)}):
                app = create_app(
                    api_token="video-secret", vision_engine=VideoVision(),
                    speech_engine=SpeechEngine(VideoSpeechBackend()),
                )
                client = TestClient(app)
                fake_cv2 = SimpleNamespace(
                    CAP_PROP_FPS=5, CAP_PROP_FRAME_COUNT=7, CAP_PROP_POS_MSEC=0,
                    VideoCapture=lambda path: VideoCapture(path),
                    imencode=lambda _extension, _frame: (True, memoryview(b"jpeg-frame")),
                )
                mp4 = bytes.fromhex("000000186674797069736f6d") + b"video-data"
                with patch.dict("sys.modules", {"cv2": fake_cv2}), patch(
                    "vmt_intelligence.api.app.FFmpegAudioExtractor", return_value=FakeExtractor()
                ):
                    response = client.post(
                        "/v1/video/analyze",
                        headers={"Authorization": "Bearer video-secret"},
                        files={"file": ("clip.mp4", mp4, "video/mp4")},
                        data={"include_audio": "true", "interval": "1", "max_frames": "3"},
                    )
            self.assertEqual(response.status_code, 200, response.text)
            payload = response.json()
            self.assertEqual(payload["audio_analysis"], "transcribed")
            self.assertEqual(payload["audio_transcript"], "The launch is complete.")
            self.assertEqual(len(payload["audio_transcript_segments"]), 1)
            self.assertTrue(any(event["event_type"] == "visual" for event in payload["timeline"]))
            self.assertTrue(any(event["event_type"] == "speech" for event in payload["timeline"]))
            self.assertEqual(list(media_temp.glob("*")), [])


if __name__ == "__main__":
    unittest.main()
