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
        payload = b"\\x89PNG\\r\\n\\x1a\\n" + b"fake-image-data"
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
        wav = b"RIFF" + b"\\x00\\x00\\x00\\x00" + b"WAVE" + b"audio-data"
        response = client.post("/v1/speech/transcribe", headers=self.headers,
            files={"file": ("sample.wav", wav, "audio/wav")},
            data={"language": "en"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["text"], "hello world")
        self.assertEqual(response.json()["segments"][0]["confidence"], 0.98)
        self.assertFalse(speech.seen_path.exists())

    def test_speech_backend_is_explicitly_required(self):
        client = TestClient(create_app(api_token="multimodal-secret"))
        wav = b"RIFF" + b"\\x00\\x00\\x00\\x00" + b"WAVE" + b"audio-data"
        response = client.post("/v1/speech/transcribe", headers=self.headers,
            files={"file": ("sample.wav", wav, "audio/wav")})
        self.assertEqual(response.status_code, 503)

    def test_ocr_endpoint_returns_page_aware_result(self):
        ocr = FakeOCR()
        client = TestClient(create_app(api_token="multimodal-secret", ocr_engine=ocr))
        png = b"\\x89PNG\\r\\n\\x1a\\n" + b"image-data"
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
                files={"file": ("large.png", b"\\x89PNG\\r\\n\\x1a\\n" + b"extra", "image/png")})
        self.assertEqual(response.status_code, 413)
        self.assertEqual(list(self.media_temp.glob("*")), [])


if __name__ == "__main__":
    unittest.main()
