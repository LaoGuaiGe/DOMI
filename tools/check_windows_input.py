"""Real SendInput smoke test into an owned Qt editor, never another app."""
import ctypes
import json
import time
from PySide6.QtWidgets import QApplication, QLineEdit
from voice_client.windows_input import capture_focus, write_focused

app = QApplication([])
editor = QLineEdit()

editor.setWindowTitle('VoiceKnob 输入验证（自动关闭）')
editor.resize(600, 80)
editor.show()
editor.activateWindow()
editor.setFocus()
app.processEvents()
api = ctypes.windll.user32
api.GetForegroundWindow.restype = ctypes.c_void_p
api.SetForegroundWindow.argtypes = [ctypes.c_void_p]
api.BringWindowToTop.argtypes = [ctypes.c_void_p]
foreground_thread = api.GetWindowThreadProcessId(api.GetForegroundWindow(), None)
current_thread = ctypes.windll.kernel32.GetCurrentThreadId()
attached = api.AttachThreadInput(current_thread, foreground_thread, True)
try:
    api.BringWindowToTop(int(editor.winId()))
    api.SetForegroundWindow(int(editor.winId()))
finally:
    if attached:
        api.AttachThreadInput(current_thread, foreground_thread, False)
time.sleep(.2)
app.processEvents()
target = capture_focus()
if target.hwnd != int(editor.winId()):
    raise RuntimeError('未取得测试窗口焦点，未发送任何文字')
import subprocess, sys
worker = subprocess.Popen([sys.executable, '-c', 'from voice_client.windows_input import *; import sys; write_focused(FocusToken(int(sys.argv[1]),int(sys.argv[2])),sys.argv[3])', str(target.hwnd), str(target.focused), '中文输入验证，VoiceKnob 123。'])
while worker.poll() is None:
    app.processEvents()
    time.sleep(.005)
assert worker.returncode == 0
for _ in range(10):
    app.processEvents()
    time.sleep(.02)
result = editor.text()
editor.close()
assert result == '中文输入验证，VoiceKnob 123。', repr(result)
print(json.dumps({'native_input': 'passed', 'text': result}, ensure_ascii=False))
