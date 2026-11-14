import os
import json
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from unittest.mock import patch, Mock
import pytest
from PySide6.QtWidgets import QApplication
from voice_client.app import Window


@pytest.fixture
def window(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    app = QApplication.instance() or QApplication([])
    with patch('voice_client.app.QSystemTrayIcon.show'):
        value = Window()
        value.timer.stop()
        yield value
        value.worker = None
        value.close()
        app.processEvents()


def test_rejected_device_cannot_touch_current_session(window):
    window.start_session = Mock(return_value=False)
    window.push_audio = Mock()
    window.finish_session = Mock()
    window.start_device()
    window.push_device_audio(b'\0\0')
    window.finish_device()
    window.push_audio.assert_not_called()
    window.finish_session.assert_not_called()


def test_device_owner_receives_audio_and_finishes_once(window):
    window.start_session = Mock(return_value=True)
    window.push_audio = Mock()
    window.finish_session = Mock()
    window.start_device()
    window.push_device_audio(b'\0\0')
    window.finish_device()
    window.finish_device()
    window.push_audio.assert_called_once_with(b'\0\0')
    window.finish_session.assert_called_once()


def test_cancel_stops_pending_countdown(window):
    window.start_session = Mock()
    window.countdown()
    assert window.countdown_timer.isActive()
    window.cancel_session()
    assert not window.countdown_timer.isActive()
    assert not window.counting
    assert window.start_button.isEnabled()
    window.start_session.assert_not_called()


def test_window_construct_close(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    app = QApplication.instance() or QApplication([])
    with patch('voice_client.app.QSystemTrayIcon.show'):
        window = Window()
        window.timer.stop()
        assert window.mode.count() == 2
        assert window.preview.isReadOnly()
        assert window.auto_input.isChecked()
        window.close()
        app.processEvents()


def setup_model_choices(window, tmp_path, monkeypatch, saved):
    base = tmp_path / 'bundle'
    monkeypatch.setattr('voice_client.app.__file__', str(base / 'src' / 'voice_client' / 'app.py'))
    monkeypatch.delattr('sys.frozen', raising=False)
    preferred = base / 'models' / 'sherpa-onnx-streaming-zipformer-zh-int8-2025-06-30'
    preferred.mkdir(parents=True)
    (preferred / 'tokens.txt').write_text('test tokens', encoding='utf-8')
    for part in ('encoder', 'decoder', 'joiner'):
        (preferred / (part + '.onnx')).write_bytes(b'mock model')
    window.config_path.parent.mkdir(parents=True, exist_ok=True)
    window.config_path.write_text(json.dumps({'model': str(saved)}), encoding='utf-8')
    return preferred


def test_saved_legacy_model_migrates_to_bundled_chinese2025(window, tmp_path, monkeypatch):
    saved = tmp_path / 'old-models' / 'sherpa-onnx-streaming-zipformer-bilingual-zh-en-2023-02-20'
    preferred = setup_model_choices(window, tmp_path, monkeypatch, saved)
    window.load_config()
    assert window.model.text() == str(preferred)


def test_saved_custom_model_is_preserved(window, tmp_path, monkeypatch):
    saved = tmp_path / 'custom-model'
    setup_model_choices(window, tmp_path, monkeypatch, saved)
    window.load_config()
    assert window.model.text() == str(saved)


def test_empty_model_prefers_bundled_chinese2025(window, tmp_path, monkeypatch):
    preferred = setup_model_choices(window, tmp_path, monkeypatch, '')
    window.load_config()
    assert window.model.text() == str(preferred)


def test_partial_bundled_model_does_not_replace_saved_model(window, tmp_path, monkeypatch):
    saved = tmp_path / 'old-models' / 'sherpa-onnx-streaming-zipformer-bilingual-zh-en-2023-02-20'
    preferred = setup_model_choices(window, tmp_path, monkeypatch, saved)
    (preferred / 'encoder.onnx').unlink()
    window.load_config()
    assert window.model.text() == str(saved)
