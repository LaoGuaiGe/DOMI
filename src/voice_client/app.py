import ctypes
import json
import os
from pathlib import Path
import queue
import secrets
import sys
import time

import sounddevice as sd
from PySide6.QtCore import QThread, Signal, QTimer, QLockFile
from PySide6.QtGui import QAction, QColor, QIcon, QPixmap, QFont
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout,
    QHBoxLayout, QLabel, QPushButton, QLineEdit, QFileDialog, QComboBox,
    QTextEdit, QCheckBox, QSystemTrayIcon, QMenu, QGroupBox, QFormLayout, QProgressBar, QMessageBox, QScrollArea)

from .session import AudioSession, StableText
from .recognition import OfflineRecognizer
from .windows_input import capture_target, capture_focus, write_focused
from .device_server import DeviceServer
from .metrics import SessionMetrics


class ModelWarmup(QThread):
    ready = Signal(str, float)
    failed = Signal(str)

    def __init__(self, model):
        super().__init__()
        self.model = model

    def run(self):
        try:
            began = time.monotonic()
            recognizer = OfflineRecognizer(self.model)
            recognizer.close()
            self.ready.emit(self.model, time.monotonic() - began)
        except Exception as exc:
            self.failed.emit(str(exc))


class RecognizerWorker(QThread):
    result = Signal(str, str, bool)
    status = Signal(str)
    failed = Signal(str)
    level = Signal(int)

    def __init__(self, session, model, mic, mode, endpoint, mic_device=None):
        super().__init__()
        self.session, self.model, self.mic = session, model, mic
        self.mode, self.endpoint = mode, endpoint
        self.mic_device = mic_device

    def run(self):
        recognizer = stream = None
        try:
            if self.session.cancelled:
                return
            if self.mic and not self.session.finished:
                def callback(indata, frames, timing, status):
                    try:
                        if status:
                            self.session.cancel()
                            self.failed.emit('麦克风音频缓冲异常，已停止本次输入；请重新录音')
                            return
                        self.session.push(bytes(indata))
                        import numpy as np
                        samples = np.frombuffer(indata, dtype='<i2').astype(np.float32)
                        self.level.emit(min(100, int(np.max(np.abs(samples), initial=0) / 327.68)))
                    except Exception as exc:
                        self.failed.emit(str(exc))
                stream = sd.RawInputStream(samplerate=16000, channels=1,
                    dtype='int16', blocksize=1600, callback=callback, device=self.mic_device)
                stream.start()
            if self.mode == 'offline':
                recognizer = OfflineRecognizer(self.model)
            else:
                from .online import OnlineRecognizer
                recognizer = OnlineRecognizer(self.endpoint)
            self.status.emit('正在收音 · 松开 F8 结束' if self.mic else '设备正在传输音频')
            while not self.session.cancelled:
                try:
                    data = self.session.queue.get(timeout=.1)
                except queue.Empty:
                    if self.session.finished:
                        break
                    continue
                text, endpoint = recognizer.accept(data)
                if text:
                    self.result.emit(self.session.id, text, endpoint)
            if not self.session.cancelled:
                text = recognizer.finish()
                self.result.emit(self.session.id, text, True)
        except Exception as exc:
            self.failed.emit(str(exc))
        finally:
            try:
                if stream is not None:
                    stream.close()
            finally:
                if recognizer is not None:
                    recognizer.close()


class Window(QMainWindow):
    device_start = Signal()
    device_audio = Signal(bytes)
    device_finish = Signal()
    device_error = Signal(str)

    def __init__(self):
        super().__init__()
        self.setWindowTitle('DOMI · 实时语音输入 · 0.2.0')
        self.resize(920, 740)
        self.session = self.worker = self.server = None
        self.warm_worker = None
        self.warmed_path = None
        self._closing = False
        self.target = None
        self.inject_failed = False
        self.hotkey_down = False
        self.hotkey_owns = False
        self.config_path = Path(os.getenv('LOCALAPPDATA', str(Path.home()))) / 'DOMI' / 'settings.json'
        self.build_ui()
        self.load_config()
        self.model.editingFinished.connect(self.request_preload)
        self.mode.currentIndexChanged.connect(self.request_preload)
        self.device_owns = False
        self.device_start.connect(self.start_device)
        self.device_audio.connect(self.push_device_audio)
        self.device_finish.connect(self.finish_device)
        self.device_error.connect(self.on_device_error)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll_hotkey)
        self.timer.start(30)
        self.countdown_timer = QTimer(self)
        self.countdown_timer.setSingleShot(True)
        self.countdown_timer.timeout.connect(self.end_countdown)
        pixmap = QPixmap(32, 32)
        pixmap.fill(QColor('#6d5dfc'))
        self.setWindowIcon(QIcon(pixmap))
        self.tray = QSystemTrayIcon(self.windowIcon(), self)
        self.tray.setToolTip('DOMI · 按住 F8 说话')
        menu = QMenu()
        show = QAction('打开 DOMI', self)
        show.triggered.connect(self.showNormal)
        quit_action = QAction('退出', self)
        quit_action.triggered.connect(self.close)
        menu.addAction(show)
        menu.addAction(quit_action)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda reason: self.showNormal() if reason == QSystemTrayIcon.Trigger else None)
        self.tray.show()

    def build_ui(self):
        root = QWidget()
        root.setObjectName('content')
        root.setStyleSheet('QWidget#content{background:#f5f7fc}')
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet('QScrollArea{border:0}')
        scroll.setWidget(root)
        self.setCentralWidget(scroll)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(30, 24, 30, 24)
        title = QLabel('DOMI  /  实时语音输入')
        title.setStyleSheet('font-size:28px;font-weight:700')
        layout.addWidget(title)
        layout.addWidget(QLabel('本地中文语音输入 · 将想法直接说进光标所在的位置'))
        self.state = QLabel('准备中 · 模型就绪后，切换到目标输入框，按住 F8 说话')
        self.state.setWordWrap(True)
        self.state.setStyleSheet('background:#e8edff;color:#364a8d;padding:14px;border-radius:8px')
        layout.addWidget(self.state)
        settings = QGroupBox('识别设置')
        form = QFormLayout(settings)
        self.mode = QComboBox()
        self.mode.addItems(['离线识别（音频留在本机）', '在线实时网关（需配置服务）'])
        form.addRow('识别方式', self.mode)
        self.model = QLineEdit()
        self.model.setPlaceholderText('选择包含 encoder / decoder / joiner / tokens.txt 的模型文件夹')
        browse = QPushButton('选择模型')
        browse.clicked.connect(self.browse_model)
        row = QHBoxLayout()
        row.addWidget(self.model)
        row.addWidget(browse)
        form.addRow('离线模型', row)
        self.endpoint = QLineEdit()
        self.endpoint.setPlaceholderText('wss://你的实时识别网关（协议见说明）')
        form.addRow('在线地址', self.endpoint)
        self.microphone = QComboBox()
        self.microphone.addItem('系统默认麦克风', None)
        try:
            apis = sd.query_hostapis()
            for index, device in enumerate(sd.query_devices()):
                if device['max_input_channels'] > 0:
                    self.microphone.addItem(device['name'] + ' · ' + apis[device['hostapi']]['name'], index)
        except Exception:
            pass
        form.addRow('麦克风', self.microphone)
        self.level_meter = QProgressBar()
        self.level_meter.setRange(0, 100)
        self.level_meter.setValue(0)
        self.level_meter.setFormat('收音 %p%')
        form.addRow(self.level_meter)
        self.auto_input = QCheckBox('将稳定文字持续输入目标软件（不自动发送）')
        self.auto_input.setChecked(True)
        form.addRow(self.auto_input)
        layout.addWidget(settings)
        device = QGroupBox('硬件接入 · Wi-Fi / WebSocket')
        form2 = QFormLayout(device)
        self.host = QLineEdit('127.0.0.1')
        self.port = QLineEdit('8765')
        self.token = QLineEdit(secrets.token_urlsafe(24))
        self.token.setEchoMode(QLineEdit.Password)
        self.token.setPlaceholderText('每次启动生成；硬件需配置相同配对码')
        form2.addRow('监听地址', self.host)
        form2.addRow('端口', self.port)
        form2.addRow('配对码', self.token)
        self.listen_button = QPushButton('启动设备接收')
        self.listen_button.clicked.connect(self.toggle_server)
        form2.addRow(self.listen_button)
        layout.addWidget(device)
        controls = QHBoxLayout()
        self.start_button = QPushButton('3 秒后开始麦克风测试')
        self.start_button.clicked.connect(self.countdown)
        stop = QPushButton('结束本次输入')
        stop.clicked.connect(self.finish_session)
        cancel = QPushButton('取消')
        cancel.clicked.connect(self.cancel_session)
        controls.addWidget(self.start_button)
        controls.addWidget(stop)
        controls.addWidget(cancel)
        layout.addLayout(controls)
        layout.addWidget(QLabel('识别预览（目标软件只写入稳定部分；晚到修正会保留在这里）'))
        self.preview = QTextEdit()
        self.preview.setReadOnly(True)
        layout.addWidget(self.preview, 1)
        self.performance = QLabel('本次性能：等待输入（仅内存统计，不保存语音或正文）')
        layout.addWidget(self.performance)
        footer = QHBoxLayout()
        copy = QPushButton('复制完整识别结果')
        copy.clicked.connect(lambda: QApplication.clipboard().setText(self.preview.toPlainText()))
        save = QPushButton('保存设置')
        save.clicked.connect(self.save_config)
        footer.addWidget(copy)
        footer.addStretch()
        footer.addWidget(save)
        layout.addLayout(footer)
        layout.addWidget(QLabel('F8 为开发调试入口；蓝牙协议与真实硬件尚待联调。在线模式不会自动启用。'))
        self.setStyleSheet('QMainWindow{background:#f5f7fc} QGroupBox{font-weight:600;margin-top:8px;padding:14px} QPushButton{padding:8px 13px} QLineEdit,QComboBox,QTextEdit{padding:6px;background:white;color:#18233b} QLabel{color:#283650}')

    def browse_model(self):
        path = QFileDialog.getExistingDirectory(self, '选择离线模型文件夹')
        if path:
            self.model.setText(path)
            self.request_preload()

    def load_config(self):
        data = {}
        try:
            source = self.config_path
            legacy_config = self.config_path.parent.parent / 'VoiceKnob' / 'settings.json'
            if not source.exists() and legacy_config.exists():
                source = legacy_config
            data = json.loads(source.read_text(encoding='utf-8'))
            if not isinstance(data, dict):
                data = {}
            self.model.setText(data.get('model', ''))
            self.endpoint.setText(data.get('endpoint', ''))
            self.host.setText(data.get('host', '127.0.0.1'))
            self.port.setText(str(data.get('port', 8765)))
            mic_index = self.microphone.findText(data.get('microphone', ''))
            if mic_index >= 0:
                self.microphone.setCurrentIndex(mic_index)
        except (OSError, ValueError, TypeError):
            pass
        base = Path(sys.executable).parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parents[2]
        preferred = base / 'models' / 'sherpa-onnx-streaming-zipformer-zh-int8-2025-06-30'
        legacy = 'sherpa-onnx-streaming-zipformer-bilingual-zh-en-2023-02-20'
        complete_preferred = (preferred / 'tokens.txt').is_file() and all(
            any(path.stat().st_size > 0 for path in preferred.glob(part + '*.onnx'))
            for part in ('encoder', 'decoder', 'joiner'))
        if (not self.model.text() or Path(self.model.text()).name == legacy) and complete_preferred:
            self.model.setText(str(preferred))
        if not self.model.text():
            for folder in (base / 'models').glob('*'):
                if (folder / 'tokens.txt').exists():
                    self.model.setText(str(folder))
                    break

    def save_config(self):
        try:
            self.config_path.parent.mkdir(parents=True, exist_ok=True)
            self.config_path.write_text(json.dumps(dict(model=self.model.text(), endpoint=self.endpoint.text(),
                host=self.host.text(), port=int(self.port.text()), microphone=self.microphone.currentText()), ensure_ascii=False), encoding='utf-8')
            self.state.setText('设置已保存（不保存录音、识别正文或配对码）')
        except Exception as exc:
            self.error(str(exc))

    def countdown(self):
        if self.worker or getattr(self, 'counting', False):
            return
        if self.mode.currentIndex() == 0 and self.warmed_path != self.model.text().strip():
            self.request_preload()
            return
        self.counting = True
        self.start_button.setEnabled(False)
        self.state.setText('请在 3 秒内点击目标输入框…')
        self.countdown_timer.start(3000)

    def end_countdown(self):
        self.counting = False
        self.start_button.setEnabled(True)
        self.start_session(True)

    def poll_hotkey(self):
        if sys.platform != 'win32':
            return
        down = bool(ctypes.windll.user32.GetAsyncKeyState(0x77) & 0x8000)
        if self.worker and self.input_enabled and not self.inject_failed:
            edited = any(ctypes.windll.user32.GetAsyncKeyState(key) & 0x8000
                for key in [1, 2, 8, 13, 33, 34, 35, 36, 37, 38, 39, 40, 46] + list(range(0x30, 0x5B)))
            if edited or capture_target() != self.target.hwnd:
                self.inject_failed = True
                self.state.setText('检测到切窗或手动编辑，已暂停写入；识别结果保留在预览中')
        if down and not self.hotkey_down and not self.worker and not getattr(self, 'counting', False):
            self.hotkey_owns = self.start_session(True)
        elif not down and self.hotkey_down and self.hotkey_owns:
            self.finish_session()
            self.hotkey_owns = False
        self.hotkey_down = down

    def start_session(self, microphone):
        if self.worker:
            self.error('上一段语音仍在处理中，请稍候')
            return False
        if self.mode.currentIndex() == 0 and (self.warm_worker or self.warmed_path != self.model.text().strip()):
            self.request_preload()
            return False
        try:
            self.target = capture_focus()
        except Exception as exc:
            self.error(str(exc))
            return False
        if self.auto_input.isChecked() and self.target.hwnd == int(self.winId()):
            self.error('请先点击其他软件的输入框，再按住 F8；也可取消自动输入以仅测试识别')
            return False
        self.input_enabled = self.auto_input.isChecked()
        self.inject_failed = False
        self.text_state = StableText()
        self.session = AudioSession()
        self.metrics = SessionMetrics()
        self.preview.clear()
        self.state.setText('正在开始收音…')
        self.worker = RecognizerWorker(self.session, self.model.text().strip(), microphone,
            'offline' if self.mode.currentIndex() == 0 else 'online', self.endpoint.text(), self.microphone.currentData())
        self.worker.result.connect(self.on_result)
        self.worker.status.connect(self.state.setText)
        self.worker.failed.connect(self.error)
        self.worker.level.connect(self.level_meter.setValue)
        self.worker.finished.connect(self.worker_done)
        self.worker.start()
        return True

    def push_audio(self, pcm):
        if self.session and self.worker:
            try:
                self.session.push(pcm)
            except Exception as exc:
                self.error(str(exc))

    def start_device(self):
        self.countdown_timer.stop()
        self.counting = False
        self.start_button.setEnabled(True)
        self.device_owns = self.start_session(False)

    def push_device_audio(self, pcm):
        if self.device_owns:
            self.push_audio(pcm)

    def finish_device(self):
        if self.device_owns:
            self.finish_session()
        self.device_owns = False

    def on_result(self, sid, text, final):
        if not self.session or sid != self.session.id or self.session.cancelled:
            return
        if text:
            self.metrics.result()
        self.preview.setPlainText(text)
        delta, conflict = self.text_state.update(text, final)
        if conflict:
            self.inject_failed = True
            self.state.setText('识别有晚到修正：为避免误删，已暂停写入；完整结果可复制')
        if delta and self.input_enabled and not self.inject_failed:
            try:
                write_focused(self.target, delta)
                self.metrics.committed()
            except Exception as exc:
                self.inject_failed = True
                self.state.setText(f'已暂停自动写入：{exc}；完整结果仍保留在预览中')
        self.update_performance()

    def finish_session(self):
        if self.session and self.worker:
            self.metrics.stopping()
            self.session.finish()
            self.state.setText('正在处理最后一段语音…')

    def cancel_session(self):
        self.device_owns = False
        self.countdown_timer.stop()
        self.counting = False
        self.start_button.setEnabled(True)
        if self.session:
            self.session.cancel()
            self.state.setText('已取消；目标软件中已经输入的文字保留')

    def worker_done(self):
        self.device_owns = False
        old = self.worker
        self.worker = None
        self.level_meter.setValue(0)
        if hasattr(self, 'metrics'):
            self.metrics.finish()
            self.update_performance()
        if old:
            old.deleteLater()
        if self.state.text().startswith(('正在', '设备正在')):
            self.state.setText('本次输入完成 · 就绪')
        if self.mode.currentIndex() == 0 and self.warmed_path != self.model.text().strip():
            self.request_preload()

    def update_performance(self):
        values = self.metrics.summary()
        def display(key):
            return '—' if values[key] is None else f'{values[key]} ms'
        self.performance.setText(f"本次性能：首识别 {display('first_result_ms')}  /  首写入 {display('first_commit_ms')}  /  收尾 {display('tail_ms')}")

    def request_preload(self):
        if self._closing or self.worker:
            return
        if self.mode.currentIndex() != 0:
            self.state.setText('在线模式 · 按住 F8 连接已配置的实时网关')
            return
        path = self.model.text().strip()
        if self.warm_worker:
            self.state.setText('正在准备离线模型，请等待“就绪”后再说话…')
            return
        if self.warmed_path == path:
            self.state.setText('就绪 · 按住 F8 说话，松开结束')
            return
        self.state.setText('正在准备离线模型，请等待“就绪”后再说话…')
        self.warmed_path = None
        self.warm_worker = ModelWarmup(path)
        self.warm_worker.ready.connect(self.model_ready)
        self.warm_worker.failed.connect(self.error)
        self.warm_worker.finished.connect(self.warmup_done)
        self.warm_worker.start()

    def model_ready(self, path, elapsed):
        if not self._closing and self.model.text().strip() == path:
            self.warmed_path = path
            self.state.setText(f'就绪 · 模型准备耗时 {elapsed:.1f} 秒；按住 F8 说话')

    def warmup_done(self):
        previous = self.warm_worker
        self.warm_worker = None
        if previous:
            previous.deleteLater()
            if not self._closing and previous.model != self.model.text().strip():
                self.request_preload()

    def error(self, message):
        self.state.setText('提示：' + message)

    def on_device_error(self, message):
        if message == '设备取消本次输入' and self.device_owns:
            self.cancel_session()
        else:
            self.error(message)

    def toggle_server(self):
        if self.server:
            self.server.stop()
            self.server = None
            self.listen_button.setText('启动设备接收')
            self.state.setText('设备接收已停止')
            return
        try:
            self.server = DeviceServer(self.host.text(), int(self.port.text()), self.token.text(),
                self.device_start.emit, self.device_audio.emit, self.device_finish.emit, self.device_error.emit)
            self.server.start()
            self.listen_button.setText('停止设备接收')
            self.state.setText('设备接收已启动；等待硬件配对')
        except Exception as exc:
            self.server = None
            self.error(str(exc))

    def closeEvent(self, event):
        self._closing = True
        self.countdown_timer.stop()
        self.timer.stop()
        if self.server:
            self.server.stop()
        if self.session:
            self.session.cancel()
        if self.worker and not self.worker.wait(4000):
            self.state.setText('引擎正在释放资源，请稍后关闭')
            self.timer.start()
            self._closing = False
            event.ignore()
            return
        if self.warm_worker and not self.warm_worker.wait(100):
            self.state.setText('模型准备线程正在退出，请稍后关闭')
            self._closing = False
            self.timer.start()
            event.ignore()
            QTimer.singleShot(500, self.close)
            return
        self.tray.hide()
        event.accept()


def main():
    application = QApplication(sys.argv)
    application.setFont(QFont('Microsoft YaHei UI', 10))
    application.setApplicationName('DOMI')
    instance_lock = None
    if not any(flag in sys.argv for flag in ('--smoke-test', '--check-model')):
        lock_dir = Path(os.getenv('LOCALAPPDATA', str(Path.home()))) / 'DOMI'
        lock_dir.mkdir(parents=True, exist_ok=True)
        instance_lock = QLockFile(str(lock_dir / 'application.lock'))
        if not instance_lock.tryLock(0):
            QMessageBox.information(None, 'DOMI 已在运行', '请从系统托盘打开 DOMI，避免多个实例同时录音或输入。')
            return 0
    window = Window()
    if '--check-model' in sys.argv:
        recognizer = OfflineRecognizer(window.model.text())
        recognizer.accept(b'\0\0' * 16000)
        recognizer.finish()
        recognizer.close()
        window.close()
        return 0
    window.show()
    if '--smoke-test' in sys.argv:
        QTimer.singleShot(1200, window.close)
        QTimer.singleShot(1500, application.quit)
    else:
        QTimer.singleShot(0, window.request_preload)
    return application.exec()


if __name__ == '__main__':
    raise SystemExit(main())
