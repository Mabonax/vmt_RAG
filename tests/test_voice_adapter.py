import sys
import tempfile
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from vmt_intelligence.engines.adapters.piper_voice import PiperVoiceBackend
from vmt_intelligence.engines.voice import VoiceEngine


class FakePiperVoice:
    def synthesize_wav(self, text, wav_file):
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(22050)
        wav_file.writeframes(b"\\x00\\x00" * 32)


class PiperVoiceAdapterTests(unittest.TestCase):
    def test_loads_preprovisioned_voice_and_writes_wav(self):
        with tempfile.TemporaryDirectory() as folder:
            model = Path(folder) / "voice.onnx"
            model.write_bytes(b"model")
            loads = []
            def load(path, **kwargs):
                loads.append((path, kwargs))
                return FakePiperVoice()
            module = SimpleNamespace(PiperVoice=SimpleNamespace(load=load))
            backend = PiperVoiceBackend(model)
            output = Path(folder) / "speech.wav"
            with patch.dict(sys.modules, {"piper_tts": module}):
                engine = VoiceEngine(backend)
                engine.synthesize("Hello from VMT.", output)
                engine.synthesize("Second utterance.", Path(folder) / "second.wav")
            self.assertEqual(len(loads), 1)
            self.assertTrue(output.is_file())
            with wave.open(str(output), "rb") as audio:
                self.assertEqual(audio.getframerate(), 22050)
                self.assertGreater(audio.getnframes(), 0)

    def test_missing_voice_model_fails_before_loading_optional_package(self):
        backend = PiperVoiceBackend("/missing/voice.onnx")
        with self.assertRaises(FileNotFoundError):
            backend._load()


if __name__ == "__main__":
    unittest.main()
