import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from vmt_intelligence.api.app import create_app
from vmt_intelligence.documents.lifecycle import DocumentStore
from vmt_intelligence.engines.speech import Transcript


class FakeSpeech:
    def transcribe(self, path, language=None):
        return Transcript(
            "The project launch is scheduled for Monday.",
            language or "en",
            ({"start": 1.25, "end": 3.5,
              "text": "The project launch is scheduled for Monday.",
              "speaker": None, "confidence": 0.96},),
            Path(path).name,
        )


class FakeVision:
    def describe(self, path, question):
        from vmt_intelligence.engines.vision import VisionResult
        return VisionResult("A meeting room with a presentation screen.", "test-vision")


class FakeOCR:
    def extract(self, path):
        from vmt_intelligence.engines.ocr import OCRPage, OCRResult
        page = OCRPage(1, "PROJECT LAUNCH", "ocr")
        return OCRResult(page.text, 1, "test-ocr", (page,))


class MultimodalIngestionApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.documents = root / "documents"
        self.media_temp = root / "media-temp"
        self.store = DocumentStore(root / "documents.sqlite3", self.documents, root / "archive")
        self.client = TestClient(create_app(
            api_token="reader-token", admin_token="admin-token",
            document_store=self.store, speech_engine=FakeSpeech(),
            vision_engine=FakeVision(), ocr_engine=FakeOCR(),
            tool_audit_path=root / "tool-audit.sqlite3",
        ))
        self.headers = {"Authorization": "Bearer admin-token"}
        self.env = patch.dict(os.environ, {"VMT_MEDIA_TEMP": str(self.media_temp)})
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_audio_ingestion_creates_acl_protected_searchable_markdown(self):
        wav = b"RIFF" + bytes(4) + b"WAVE" + b"audio-content"
        denied = self.client.post(
            "/v1/media/ingest",
            headers={"Authorization": "Bearer reader-token"},
            files={"file": ("briefing.wav", wav, "audio/wav")},
            data={"allowed_principals": "alice"},
        )
        self.assertEqual(denied.status_code, 403)

        response = self.client.post(
            "/v1/media/ingest", headers=self.headers,
            files={"file": ("briefing.wav", wav, "audio/wav")},
            data={"media_type": "audio", "allowed_principals": "alice",
                  "classification": "confidential"},
        )
        self.assertEqual(response.status_code, 202, response.text)
        payload = response.json()
        document = payload["document"]
        self.assertEqual(document["status"], "queued")
        self.assertEqual(document["classification"], "confidential")
        self.assertEqual(payload["media_source"]["filename"], "briefing.wav")
        self.assertFalse(payload["media_source"]["original_media_retained"])
        self.assertTrue(self.store.can_read_document(document["id"], "alice"))
        self.assertFalse(self.store.can_read_document(document["id"], "bob"))
        evidence_path = self.documents / document["relative_path"]
        evidence = evidence_path.read_text(encoding="utf-8")
        self.assertIn("The project launch is scheduled for Monday.", evidence)
        self.assertIn("[00:01.250–00:03.500]", evidence)
        self.assertIn("Original SHA-256", evidence)
        self.assertFalse(any(self.media_temp.glob("*")))
        self.assertEqual(len(self.store.list_jobs()), 1)

    def test_image_ingestion_preserves_caption_and_ocr_evidence(self):
        png = bytes.fromhex("89504e470d0a1a0a") + b"image-content"
        response = self.client.post(
            "/v1/media/ingest", headers=self.headers,
            files={"file": ("poster.png", png, "image/png")},
            data={"allowed_principals": "alice"},
        )
        self.assertEqual(response.status_code, 202, response.text)
        document = response.json()["document"]
        evidence = (self.documents / document["relative_path"]).read_text(encoding="utf-8")
        self.assertIn("A meeting room with a presentation screen.", evidence)
        self.assertIn("PROJECT LAUNCH", evidence)
        self.assertEqual(document["content_type"], "text/markdown")

    def test_rejects_mismatched_declared_media_type(self):
        wav = b"RIFF" + bytes(4) + b"WAVE" + b"audio-content"
        response = self.client.post(
            "/v1/media/ingest", headers=self.headers,
            files={"file": ("briefing.wav", wav, "audio/wav")},
            data={"media_type": "video"},
        )
        self.assertEqual(response.status_code, 415)
        self.assertEqual(list(self.documents.rglob("*.md")), [])


if __name__ == "__main__":
    unittest.main()
