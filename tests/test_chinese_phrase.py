from pathlib import Path
import wave

import pytest
from voice_client.recognition import OfflineRecognizer


def test_new_chinese_model_workflow_phrase_without_postprocessing():
    model = Path('models/sherpa-onnx-streaming-zipformer-zh-int8-2025-06-30')
    if not (model / 'tokens.txt').is_file():
        pytest.skip('Chinese 2025 integration model not downloaded')
    recognizer = OfflineRecognizer(str(model))
    try:
        with wave.open('tests/fixtures/project-workflow-synthetic.wav', 'rb') as source:
            while pcm := source.readframes(1600):
                recognizer.accept(pcm)
        assert recognizer.finish() == '个人项目通用工作流'
    finally:
        recognizer.close()


def test_model_reused_but_streams_are_separate():
    model = Path('models/sherpa-onnx-streaming-zipformer-zh-int8-2025-06-30')
    if not (model / 'tokens.txt').is_file():
        pytest.skip('Chinese 2025 integration model not downloaded')
    first = OfflineRecognizer(str(model))
    second = OfflineRecognizer(str(model))
    try:
        assert first.recognizer is second.recognizer
        assert first.stream is not second.stream
        assert first.finish() == ''
        assert second.finish() == ''
    finally:
        first.close()
        second.close()
