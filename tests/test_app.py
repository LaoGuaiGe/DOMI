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
        value.warmed_path = value.model.text().strip()
        yield value
        value.worker = None
        value.warm_worker = None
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


class FakeSignal:
    def __init__(self):
        self.slots = []

    def connect(self, slot):
        self.slots.append(slot)

    def emit(self, *args):
        for slot in self.slots:
            slot(*args)


class FakeWarmup:
    def __init__(self, model):
        self.model = model
        self.ready, self.failed, self.finished = FakeSignal(), FakeSignal(), FakeSignal()
        self.start = Mock()
        self.wait = Mock(return_value=True)
        self.deleteLater = Mock()


def test_prewarm_gate_never_starts_capture_before_ready(window):
    window.model.setText('unready-model')
    with patch('voice_client.app.ModelWarmup', FakeWarmup), patch('voice_client.app.capture_focus') as focus:
        assert window.start_session(True) is False
        warmup = window.warm_worker
        warmup.start.assert_called_once()
        focus.assert_not_called()
        assert window.worker is None
        window.countdown()
        assert not window.countdown_timer.isActive()
        assert window.warm_worker is warmup


def test_prewarm_ready_then_finished_marks_usable(window):
    window.model.setText('ready-model')
    with patch('voice_client.app.ModelWarmup', FakeWarmup):
        window.request_preload()
        warmup = window.warm_worker
        warmup.ready.emit('ready-model', .25)
        assert window.warmed_path == 'ready-model'
        warmup.finished.emit()
        assert window.warm_worker is None
        warmup.deleteLater.assert_called_once()
        assert window.state.text().startswith('\u5c31\u7eea')


def test_prewarm_failure_is_not_ready_and_can_retry(window):
    window.model.setText('broken-model')
    with patch('voice_client.app.ModelWarmup', FakeWarmup):
        window.request_preload()
        warmup = window.warm_worker
        warmup.failed.emit('model unavailable')
        warmup.finished.emit()
        assert window.warmed_path != 'broken-model'
        assert window.warm_worker is None
        assert 'model unavailable' in window.state.text()
        window.request_preload()
        assert window.warm_worker is not warmup


def test_microphone_choice_persists_by_name(window):
    window.microphone.addItem('Test USB microphone', 999)
    window.microphone.setCurrentIndex(window.microphone.count() - 1)
    window.save_config()
    window.microphone.setCurrentIndex(0)
    window.load_config()
    assert window.microphone.currentText() == 'Test USB microphone'
    assert window.microphone.currentData() == 999


def test_legacy_voiceknob_settings_loaded_when_domi_missing(window):
    legacy = window.config_path.parent.parent / 'VoiceKnob' / 'settings.json'
    legacy.parent.mkdir(parents=True)
    legacy.write_text(json.dumps({'model': 'custom-legacy-path', 'endpoint': 'wss://example.com', 'host': '127.0.0.2', 'port': 9988}), encoding='utf-8')
    window.load_config()
    assert window.model.text() == 'custom-legacy-path'
    assert window.endpoint.text() == 'wss://example.com'
    assert window.port.text() == '9988'
    window.save_config()
    assert window.config_path.exists()
    assert legacy.exists()


def test_close_waits_for_warm_thread_before_destroying(window):
    warmup = FakeWarmup('loading')
    window.warm_worker = warmup
    warmup.wait.return_value = False
    event = Mock()
    with patch('voice_client.app.QTimer.singleShot') as retry:
        window.closeEvent(event)
    warmup.wait.assert_called_once_with(100)
    event.ignore.assert_called_once()
    event.accept.assert_not_called()
    retry.assert_called_once()
    assert not window._closing
    warmup.wait.return_value = True
    event = Mock()
    window.closeEvent(event)
    event.accept.assert_called_once()
