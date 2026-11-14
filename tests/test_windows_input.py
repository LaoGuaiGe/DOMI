from unittest.mock import Mock, patch
import ctypes
import pytest
from voice_client import windows_input as w


def api():
    value = Mock()
    value.GetAsyncKeyState.return_value = 0
    value.SendMessageTimeoutW.return_value = 1
    def qt_name(hwnd, buffer, length):
        buffer.value = 'Qt682QWindowIcon'
        return len(buffer.value)
    value.GetClassNameW.side_effect = qt_name
    return value


def test_controls():
    assert w.sanitize_text("你好\r\n世界\n继续") == "你好 世界 继续"
    for text in ("\t", "\x1b", "\x00", "\b"):
        with pytest.raises(w.InputError):
            w.sanitize_text(text)


def test_focus_change_prevents_injection():
    with patch.object(w, "capture_target", return_value=2), patch.object(w, "_api") as get:
        with pytest.raises(w.InputError):
            w.write_text(1, "中文")
        get.assert_not_called()


def test_unicode_and_newlines_are_only_character_messages():
    backend = api()
    with patch.object(w, "capture_target", return_value=1), patch.object(w, "_api", return_value=backend):
        w.write_text(1, "中😀\n")
    calls = backend.SendMessageTimeoutW.call_args_list
    assert len(calls) == 4
    assert all(call.args[0] == 1 and call.args[1] == 0x102 for call in calls)
    assert [call.args[2] for call in calls] == [0x4e2d, 0xd83d, 0xde00, 32]


def test_partial_input_fails_without_retry():
    backend = api()
    backend.SendMessageTimeoutW.side_effect = [1, 0]
    with patch.object(w, "capture_target", return_value=1), patch.object(w, "_api", return_value=backend):
        with pytest.raises(w.InputError):
            w.write_text(1, "文本后续")
    assert backend.SendMessageTimeoutW.call_count == 2

def test_modifier_prevents_shortcut():
    backend = api()
    backend.GetAsyncKeyState.return_value = 0x8000
    with patch.object(w, "capture_target", return_value=1), patch.object(w, "_api", return_value=backend):
        with pytest.raises(w.InputError):
            w.write_text(1, "文本")
    backend.SendMessageTimeoutW.assert_not_called()


def test_backend_routes_only_qt():
    backend = api()
    with patch.object(w, '_api', return_value=backend), patch.object(w, '_class_name', side_effect=['Chrome_WidgetWin_1', 'Qt682QWindowIcon']):
        assert w.backend_name(w.FocusToken(1, 2)) == 'qt-wm-char'
    for cls in ['Windows.UI.Core.CoreWindow', 'Chrome_WidgetWin_1', 'CASCADIA_HOSTING_WINDOW_CLASS', 'Edit', '']:
        with patch.object(w, '_api', return_value=backend), patch.object(w, '_class_name', return_value=cls):
            assert w.backend_name(w.FocusToken(1, 2)) == 'unicode-sendinput'


def test_sendinput_layout_matches_windows_abi():
    assert ctypes.sizeof(w._INPUT) == (40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28)
    assert w._INPUT.value.offset == (8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 4)


def test_non_qt_sends_unicode_batch_no_messages():
    backend = api()
    backend.SendInput.side_effect = lambda n, records, size: n
    with patch.object(w, '_api', return_value=backend), patch.object(w, 'capture_target', return_value=1), patch.object(w, 'backend_name', return_value='unicode-sendinput'):
        w.write_text(1, '中😀\n')
    n, records, size = backend.SendInput.call_args.args
    assert n == 8
    assert size == ctypes.sizeof(w._INPUT)
    assert [record.ki.wScan for record in records] == [0x4e2d]*2 + [0xd83d]*2 + [0xde00]*2 + [32]*2
    assert [record.ki.dwFlags for record in records] == [4, 6]*4
    assert all(record.type == 1 and record.ki.wVk == 0 for record in records)
    backend.SendMessageTimeoutW.assert_not_called()


def test_sendinput_partial_no_retry():
    backend = api()
    backend.SendInput.return_value = 1
    with patch.object(w, '_api', return_value=backend), patch.object(w, 'capture_target', return_value=1), patch.object(w, 'backend_name', return_value='unicode-sendinput'):
        with pytest.raises(w.InputError):
            w.write_text(1, '测试')
    backend.SendInput.assert_called_once()
