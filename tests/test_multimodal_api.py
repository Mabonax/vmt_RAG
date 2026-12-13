import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from vmt_intelligence.api.app import create_app
from vmt_intelligence.engines.speech import Transcript
from vmt_intelligence.engines.vision import VisionResult
from vmt_intelligence.engines.ocr import OCRPage, OCRResult


class FakeVision:
    def __init__(self):
        self.seen_path = None

    def describe(self, path, question):
        self.seen_path = Path(path)
        return VisionResult("A test image.", "fake-vision")


class FakeSpeech:
    def __init__(self):
        self.seen_path = None

    def transcribe(self, path, language=None):
        self.seen_path = Path(path)
        return Transcript("hello world", language or "en",
                          ({"start": 0.0, "end": 1.2, "text": "hello world",
                            "speaker": None, "confidence": 0.98},), Path(path).name)


class FakeOCR:
    def __init__(self):
        self.seen_path = None

    def extract(self, path):
        self.seen_path = Path(path)
        page = OCRPage(1, "INVOICE 123", "ocr")
        return OCRResult(page.text, 1, "fake-ocr", (page,))


class MultimodalApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.media_temp = Path(self.temp.name) / "media"
        self.old_media_temp = os.environ.get("VMT_MEDIA_TEMP")
        os.environ["VMT_MEDIA_TEMP"] = str(self.media_temp)
        self.addCleanup(self.restore_media_temp)
        self.headers = {"Authorization": "Bearer multimodal-secret"}

    def restore_media_temp(self):
        if self.old_media_temp is None:
            os.environ.pop("VMT_MEDIA_TEMP", None)
        else:
            os.environ["VMT_MEDIA_TEMP"] = self.old_media_temp

    def test_vision_endpoint_authenticates_and_cleans_temporary_upload(self):
        vision = FakeVision()
        client = TestClient(create_app(api_token="multimodal-secret", vision_engine=vision))
        payload = bytes.fromhex("89504e470d0a1a0a") + b"fake-image-data"
        denied = client.post("/v1/vision", files={"file": ("test.png", payload, "image/png")})
        self.assertEqual(denied.status_code, 401)
        response = client.post("/v1/vision", headers=self.headers,
            files={"file": ("test.png", payload, "image/png")},
            data={"question": "What is shown?"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["text"], "A test image.")
        self.assertFalse(vision.seen_path.exists())
        self.assertEqual(list(self.media_temp.glob("*")), [])

    def test_vision_rejects_extension_and_signature_mismatch(self):
        client = TestClient(create_app(api_token="multimodal-secret", vision_engine=FakeVision()))
        wrong_extension = client.post("/v1/vision", headers=self.headers,
            files={"file": ("test.exe", b"binary", "application/octet-stream")})
        self.assertEqual(wrong_extension.status_code, 415)
        bad_signature = client.post("/v1/vision", headers=self.headers,
            files={"file": ("test.png", b"not-a-png", "image/png")})
        self.assertEqual(bad_signature.status_code, 415)

    def test_speech_endpoint_returns_segments_and_cleans_upload(self):
        speech = FakeSpeech()
        client = TestClient(create_app(api_token="multimodal-secret", speech_engine=speech))
        wav = b"RIFF" + bytes(4) + b"WAVE" + b"audio-data"
        response = client.post("/v1/speech/transcribe", headers=self.headers,
            files={"file": ("sample.wav", wav, "audio/wav")},
            data={"language": "en"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["text"], "hello world")
        self.assertEqual(response.json()["segments"][0]["confidence"], 0.98)
        self.assertFalse(speech.seen_path.exists())

    def test_speech_backend_is_explicitly_required(self):
        client = TestClient(create_app(api_token="multimodal-secret"))
        wav = b"RIFF" + bytes(4) + b"WAVE" + b"audio-data"
        response = client.post("/v1/speech/transcribe", headers=self.headers,
            files={"file": ("sample.wav", wav, "audio/wav")})
        self.assertEqual(response.status_code, 503)

    def test_ocr_endpoint_returns_page_aware_result(self):
        ocr = FakeOCR()
        client = TestClient(create_app(api_token="multimodal-secret", ocr_engine=ocr))
        png = bytes.fromhex("89504e470d0a1a0a") + b"image-data"
        response = client.post("/v1/ocr", headers=self.headers,
            files={"file": ("scan.png", png, "image/png")})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["text"], "INVOICE 123")
        self.assertEqual(response.json()["page_results"][0]["page"], 1)
        self.assertFalse(ocr.seen_path.exists())

    def test_media_upload_size_is_bounded(self):
        client = TestClient(create_app(api_token="multimodal-secret", vision_engine=FakeVision()))
        with patch.dict(os.environ, {"VMT_MAX_IMAGE_BYTES": "8"}):
            response = client.post("/v1/vision", headers=self.headers,
                files={"file": ("large.png", bytes.fromhex("89504e470d0a1a0a") + b"extra", "image/png")})
        self.assertEqual(response.status_code, 413)
        self.assertEqual(list(self.media_temp.glob("*")), [])



    def test_video_endpoint_samples_frames_and_reports_audio_as_unconfigured(self):
        from types import SimpleNamespace
        from vmt_intelligence.engines.vision import VisionResult

        class Capture:
            def __init__(self, _path):
                self.released = False
            def isOpened(self): return True
            def get(self, prop): return 5.0 if prop == 5 else 10.0 if prop == 7 else 0.0
            def set(self, _prop, _value): return True
            def read(self): return True, object()
            def release(self): self.released = True

        capture_holder = {}
        def video_capture(path):
            capture_holder["capture"] = Capture(path)
            return capture_holder["capture"]
        fake_cv2 = SimpleNamespace(
            CAP_PROP_FPS=5, CAP_PROP_FRAME_COUNT=7, CAP_PROP_POS_MSEC=0,
            VideoCapture=video_capture,
            imencode=lambda _extension, _frame: (True, memoryview(b"jpeg-frame")),
        )

        class VideoVision:
            def describe_bytes(self, data, question, *, mime_type):
                return VisionResult("A scene description.", "fake-vision")

        client = TestClient(create_app(api_token="multimodal-secret", vision_engine=VideoVision()))
        mp4 = bytes.fromhex("000000186674797069736f6d") + b"video-data"
        with patch.dict("sys.modules", {"cv2": fake_cv2}):
            response = client.post("/v1/video/analyze", headers=self.headers,
                files={"file": ("clip.mp4", mp4, "video/mp4")},
                data={"interval": "1", "max_frames": "3"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(len(response.json()["frames"]), 3)
        self.assertEqual(response.json()["audio_analysis"], "not_configured")
        self.assertIsNone(response.json()["audio_transcript"])
        self.assertTrue(capture_holder["capture"].released)



    def test_voice_endpoint_returns_wav_and_cleans_generated_file(self):
        import wave
        from vmt_intelligence.engines.voice import VoiceEngine

        class FakeVoiceBackend:
            def synthesize(self, text, output, voice=None):
                with wave.open(str(output), "wb") as wav_file:
                    wav_file.setnchannels(1)
                    wav_file.setsampwidth(2)
                    wav_file.setframerate(22050)
                    wav_file.writeframes(bytes(64))
                return output

        client = TestClient(create_app(api_token="multimodal-secret",
                                       voice_engine=VoiceEngine(FakeVoiceBackend())))
        response = client.post("/v1/voice/synthesize", headers=self.headers,
                               json={"text": "Hello from VMT."})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.headers["content-type"], "audio/wav")
        self.assertTrue(response.content.startswith(b"RIFF"))
        self.assertEqual(list(self.media_temp.glob("*")), [])

    def test_voice_endpoint_is_disabled_without_backend_configuration(self):
        client = TestClient(create_app(api_token="multimodal-secret"))
        response = client.post("/v1/voice/synthesize", headers=self.headers,
                               json={"text": "Hello."})
        self.assertEqual(response.status_code, 503)


if __name__ == "__main__":
    unittest.main()
