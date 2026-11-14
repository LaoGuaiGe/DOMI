from pathlib import Path
from unittest.mock import Mock
import pytest
from voice_client.recognition import OfflineRecognizer


def test_missing_tokens_reports_path(tmp_path):
    with pytest.raises(FileNotFoundError, match="tokens.txt"):
        OfflineRecognizer(str(tmp_path))


def test_missing_encoder_reports_component(tmp_path):
    (tmp_path / "tokens.txt").write_text("", encoding="utf-8")
    with pytest.raises(FileNotFoundError, match="encoder"):
        OfflineRecognizer(str(tmp_path))


def test_finished_rejects_audio_and_finish_is_idempotent():
    recognizer = OfflineRecognizer.__new__(OfflineRecognizer)
    recognizer.ended = True
    recognizer.last = "最后一句"
    with pytest.raises(RuntimeError):
        recognizer.accept(b"\0\0")
    assert recognizer.finish() == "最后一句"


def test_odd_pcm_rejected_before_decoder():
    recognizer = OfflineRecognizer.__new__(OfflineRecognizer)
    recognizer.ended = False
    with pytest.raises(ValueError):
        recognizer.accept(b"\0")


def test_endpoint_retains_confirmed_prefix():
    recognizer = OfflineRecognizer.__new__(OfflineRecognizer)
    recognizer.ended = False
    recognizer.prefix = ""
    recognizer.stream = Mock()
    recognizer.recognizer = Mock()
    recognizer.recognizer.is_ready.return_value = False
    recognizer.recognizer.get_result.side_effect = ["你好", "世界"]
    recognizer.recognizer.is_endpoint.side_effect = [True, False]
    assert recognizer.accept(b"\0\0") == ("你好", True)
    recognizer.recognizer.reset.assert_called_once_with(recognizer.stream)
    assert recognizer.accept(b"\0\0") == ("你好世界", False)


def test_real_model_silence_has_no_hallucination():
    folder = Path("models/sherpa-onnx-streaming-zipformer-bilingual-zh-en-2023-02-20")
    if not (folder / "tokens.txt").exists():
        pytest.skip("Downloaded integration model not present")
    recognizer = OfflineRecognizer(str(folder))
    try:
        for _ in range(30):
            text, _ = recognizer.accept(bytes(3200))
            assert text == ""
        assert recognizer.finish() == ""
    finally:
        recognizer.close()
