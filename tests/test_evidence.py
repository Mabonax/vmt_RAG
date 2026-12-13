import unittest

from vmt_intelligence.engines.evidence import evidence_locator


class EvidenceLocatorTests(unittest.TestCase):
    def test_extracts_video_timestamp_and_provenance(self):
        text = """# Multimodal Evidence Record
- Original filename: townhall.mp4
- Media type: video
- Original SHA-256: aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa

- [00:01:250–00:03:500] **SPEECH:** Welcome.
"""
        # Millisecond timestamps use a decimal point.
        text = text.replace("00:01:250", "00:01.250").replace("00:03:500", "00:03.500")
        result = evidence_locator("townhall-evidence.md", text)
        self.assertEqual(result["media_type"], "video")
        self.assertEqual(result["original_filename"], "townhall.mp4")
        self.assertEqual(result["timestamp_start_seconds"], 1.25)
        self.assertEqual(result["timestamp_end_seconds"], 3.5)
        self.assertEqual(result["original_sha256"], "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa")

    def test_extracts_single_timestamp(self):
        result = evidence_locator("recording-evidence.md", "- [01:05.000] **VISUAL:** Slide.")
        self.assertEqual(result["timestamp_start_seconds"], 65.0)
        self.assertNotIn("timestamp_end_seconds", result)

    def test_regular_documents_have_no_media_locator(self):
        self.assertEqual(evidence_locator("policy.pdf", "Policy text."), {"evidence_type": "document"})


if __name__ == "__main__":
    unittest.main()
