"""Real ASR + Qt controller; injected sink, never types into another app."""
import os
import time
import wave
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import pytest
from PySide6.QtWidgets import QApplication
from voice_client.app import Window
from voice_client.windows_input import FocusToken


def test_warmed_model_to_incremental_sink_without_duplicates(tmp_path, monkeypatch):
    model = Path('models/sherpa-onnx-streaming-zipformer-zh-int8-2025-06-30').resolve()
    if not (model / 'tokens.txt').exists():
        pytest.skip('Chinese 2025 integration model not downloaded')
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    application = QApplication.instance() or QApplication([])
    written = []

    def wait_until(condition):
        deadline = time.monotonic() + 25
        while not condition() and time.monotonic() < deadline:
            application.processEvents()
            time.sleep(.01)
        application.processEvents()
        assert condition()

    with patch('voice_client.app.QSystemTrayIcon.show'), \
            patch('voice_client.app.capture_focus', return_value=FocusToken(999, 0)), \
            patch('voice_client.app.write_focused', side_effect=lambda target, text: written.append(text)):
        window = Window()
        window.timer.stop()
        window.model.setText(str(model))
        try:
            window.request_preload()
            wait_until(lambda: window.warm_worker is None)
            assert window.warmed_path == str(model)
            assert window.start_session(False)
            with wave.open('tests/fixtures/project-workflow-synthetic.wav', 'rb') as source:
                while pcm := source.readframes(1600):
                    window.push_audio(pcm)
            window.finish_session()
            wait_until(lambda: window.worker is None)
            assert window.preview.toPlainText() == '个人项目通用工作流'
            assert ''.join(written) == '个人项目通用工作流'
            assert not window.inject_failed
            assert window.metrics.summary()['first_commit_ms'] is not None
        finally:
            if window.worker:
                window.cancel_session()
                wait_until(lambda: window.worker is None)
            window.close()
