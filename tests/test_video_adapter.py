import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from vmt_intelligence.engines.adapters.opencv_video import OpenCVVideoAdapter
from vmt_intelligence.engines.vision import VisionResult


class FakeCapture:
    def __init__(self, _path):
        self.released = False
        self.position = 0

    def isOpened(self):
        return True

    def get(self, prop):
        if prop == 5:
            return 5.0
        if prop == 7:
            return 25.0
        return 0.0

    def set(self, _prop, value):
        self.position = value
        return True

    def read(self):
        return True, object()

    def release(self):
        self.released = True


class FakeCV2:
    CAP_PROP_FPS = 5
    CAP_PROP_FRAME_COUNT = 7
    CAP_PROP_POS_MSEC = 0

    def __init__(self):
        self.capture = None

    def VideoCapture(self, path):
        self.capture = FakeCapture(path)
        return self.capture

    def imencode(self, _extension, _frame):
        return True, memoryview(b"jpeg-frame")


class FakeVision:
    def __init__(self):
        self.calls = []

    def describe_bytes(self, data, question, *, mime_type):
        self.calls.append((data, question, mime_type))
        return VisionResult("A person is walking.", "fake-vision")


class VideoAdapterTests(unittest.TestCase):
    def test_samples_bounded_frames_and_optional_ocr(self):
        with tempfile.TemporaryDirectory() as folder:
            video = Path(folder) / "clip.mp4"
            video.write_bytes(b"video")
            cv2 = FakeCV2()
            vision = FakeVision()
            adapter = OpenCVVideoAdapter(vision)
            with patch.dict(sys.modules, {"cv2": cv2}):
                result = adapter.analyze(video, interval=2, max_frames=4, include_ocr=True)
        self.assertEqual(len(result.frames), 4)
        self.assertEqual(len(result.ocr_frames), 4)
        self.assertEqual(result.duration, 5.0)
        self.assertTrue(cv2.capture.released)
        self.assertEqual(len(vision.calls), 8)
        self.assertTrue(all(call[2] == "image/jpeg" for call in vision.calls))

    def test_rejects_excessive_duration_and_invalid_frame_limits(self):
        with tempfile.TemporaryDirectory() as folder:
            video = Path(folder) / "clip.mp4"
            video.write_bytes(b"video")
            with patch.dict(sys.modules, {"cv2": FakeCV2()}):
                with self.assertRaises(ValueError):
                    OpenCVVideoAdapter(FakeVision(), max_duration_seconds=2).analyze(video)
                with self.assertRaises(ValueError):
                    OpenCVVideoAdapter(FakeVision()).analyze(video, max_frames=21)


if __name__ == "__main__":
    unittest.main()
