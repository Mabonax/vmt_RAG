import tempfile
import unittest
from pathlib import Path

from vmt_intelligence.engines.multimodal_video import MultimodalVideoPipeline
from vmt_intelligence.engines.speech import SpeechEngine, Transcript
from vmt_intelligence.engines.vision import VisionResult


class FakeVision:
    def describe_bytes(self, _data, question, *, mime_type):
        return VisionResult("Person speaking at a desk.", "fake-vision")


class FakeCapture:
    def __init__(self, _path):
        self.position = 0
    def isOpened(self): return True
    def get(self, prop): return 5.0 if prop == 5 else 25.0 if prop == 7 else 0.0
    def set(self, _prop, value): self.position = value; return True
    def read(self): return True, object()
    def release(self): pass


class FakeCV2:
    CAP_PROP_FPS = 5
    CAP_PROP_FRAME_COUNT = 7
    CAP_PROP_POS_MSEC = 0
    def VideoCapture(self, path): return FakeCapture(path)
    def imencode(self, _ext, _frame): return True, memoryview(b"jpeg")


class FakeSpeechBackend:
    def transcribe(self, path, language=None):
        return Transcript("Welcome to the meeting.", "en", (
            {"start": 0.5, "end": 1.8, "text": "Welcome to the meeting.",
             "confidence": 0.97, "speaker": None},
        ), Path(path).name)


class FakeAudioExtractor:
    def extract(self, video, output, *, max_duration_seconds):
        Path(output).write_bytes(b"RIFF" + bytes(64))
        return Path(output)


class MultimodalVideoTests(unittest.TestCase):
    def test_combines_visual_and_speech_events_in_timestamp_order(self):
        import sys
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as folder:
            video = Path(folder) / "clip.mp4"
            audio = Path(folder) / "audio.wav"
            video.write_bytes(b"video")
            pipeline = MultimodalVideoPipeline(
                FakeVision(), speech_engine=SpeechEngine(FakeSpeechBackend()),
                audio_extractor=FakeAudioExtractor(), max_duration_seconds=30,
            )
            with patch.dict(sys.modules, {"cv2": FakeCV2()}):
                result = pipeline.analyze(
                    video, audio_output=audio, include_audio=True,
                    interval=2, max_frames=3, include_ocr=True,
                )
        self.assertEqual(result.audio_status, "transcribed")
        self.assertEqual(result.transcript, "Welcome to the meeting.")
        self.assertEqual(len(result.transcript_segments), 1)
        self.assertEqual(result.timeline[0]["event_type"], "visual")
        speech_events = [event for event in result.timeline if event["event_type"] == "speech"]
        self.assertEqual(len(speech_events), 1)
        self.assertEqual(speech_events[0]["timestamp_seconds"], 0.5)
        self.assertEqual(
            [event["timestamp_seconds"] for event in result.timeline],
            sorted(event["timestamp_seconds"] for event in result.timeline),
        )
        self.assertEqual(result.timeline[-1]["event_type"], "on_screen_text")

    def test_audio_is_not_requested_by_default(self):
        import sys
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as folder:
            video = Path(folder) / "clip.mp4"
            video.write_bytes(b"video")
            pipeline = MultimodalVideoPipeline(FakeVision())
            with patch.dict(sys.modules, {"cv2": FakeCV2()}):
                result = pipeline.analyze(video, interval=2, max_frames=2)
        self.assertEqual(result.audio_status, "not_requested")
        self.assertIsNone(result.transcript)
        self.assertEqual(result.transcript_segments, ())


if __name__ == "__main__":
    unittest.main()
