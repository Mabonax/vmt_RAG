import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from vmt_intelligence.engines.adapters.faster_whisper import FasterWhisperBackend
from vmt_intelligence.engines.speech import SpeechEngine, Transcript


class FakeSegment:
    start = 1.0
    end = 2.5
    text = " Hello world "
    no_speech_prob = 0.1


class FakeInfo:
    language = "en"


class FakeWhisper:
    def transcribe(self, path, **kwargs):
        return iter([FakeSegment()]), FakeInfo()


class SpeechAdapterTests(unittest.TestCase):
    def test_faster_whisper_backend_with_injected_model(self):
        backend = FasterWhisperBackend(model=FakeWhisper())
        with tempfile.TemporaryDirectory() as tmp:
            audio = Path(tmp) / "sample.wav"
            audio.write_bytes(b"audio")
            result = SpeechEngine(backend).transcribe(audio)
        self.assertEqual(result.text, "Hello world")
        self.assertEqual(result.language, "en")
        self.assertEqual(result.segments[0]["start"], 1.0)
        self.assertAlmostEqual(result.segments[0]["confidence"], 0.9)


if __name__ == "__main__":
    unittest.main()
