"""Unicode keyboard input, with a scoped Qt WM_CHAR compatibility workaround.

A successful SendMessageTimeout only proves message delivery, not that a custom
editor accepted the text. Do not silently retry with another backend. Native Qt
input is verified by tools/check_windows_input.py; other apps require real tests.
"""
import ctypes
import sys
import unicodedata
from dataclasses import dataclass


class InputError(RuntimeError):
    pass


def _api():
    if sys.platform != "win32":
        raise InputError("当前输入适配仅支持 Windows")
    return ctypes.WinDLL("user32", use_last_error=True)


def capture_target() -> int:
    api = _api()
    api.GetForegroundWindow.restype = ctypes.c_void_p
    hwnd = api.GetForegroundWindow()
    if not hwnd:
        raise InputError("未找到前台窗口")
    return int(hwnd)


@dataclass(frozen=True)
class FocusToken:
    """Window and focused child at session start; child checks are best effort."""
    hwnd: int
    focused: int


class _GUIINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint32), ("flags", ctypes.c_uint32)] + [
        (name, ctypes.c_void_p) for name in
        ("active", "focus", "capture", "menu", "move", "caret")
    ] + [("rect", ctypes.c_int32 * 4)]


def _focused(api) -> int:
    info = _GUIINFO()
    info.cbSize = ctypes.sizeof(info)
    return int(info.focus or 0) if api.GetGUIThreadInfo(0, ctypes.byref(info)) else 0


def capture_focus() -> FocusToken:
    return FocusToken(capture_target(), _focused(_api()))


def sanitize_text(text: str) -> str:
    text = text.replace("\r\n", " ").replace("\r", " ").replace("\n", " ")
    if any(unicodedata.category(c) in ("Cc", "Cs") for c in text):
        raise InputError("拒绝输入控制字符")
    return text


def write_text(hwnd: int, text: str) -> None:
    write_focused(FocusToken(hwnd, 0), text)


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", ctypes.c_uint16), ("wScan", ctypes.c_uint16),
                ("dwFlags", ctypes.c_uint32), ("time", ctypes.c_uint32),
                ("dwExtraInfo", ctypes.c_size_t)]


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", ctypes.c_int32), ("dy", ctypes.c_int32),
                ("mouseData", ctypes.c_uint32), ("dwFlags", ctypes.c_uint32),
                ("time", ctypes.c_uint32), ("dwExtraInfo", ctypes.c_size_t)]


class _HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", ctypes.c_uint32), ("wParamL", ctypes.c_uint16),
                ("wParamH", ctypes.c_uint16)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("ki", _KEYBDINPUT), ("mi", _MOUSEINPUT), ("hi", _HARDWAREINPUT)]


class _INPUT(ctypes.Structure):
    _anonymous_ = ("value",)
    _fields_ = [("type", ctypes.c_uint32), ("value", _INPUTUNION)]


def _class_name(api, hwnd: int) -> str:
    api.GetClassNameW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
    api.GetClassNameW.restype = ctypes.c_int
    buffer = ctypes.create_unicode_buffer(256)
    return buffer.value if api.GetClassNameW(hwnd, buffer, len(buffer)) else ""


def backend_name(target: FocusToken) -> str:
    api = _api()
    # Qt's VK_PACKET handling can corrupt the first Latin character after Chinese.
    # Do not apply the workaround to UWP/Search/Chromium or ordinary native apps.
    names = (_class_name(api, target.hwnd), _class_name(api, target.focused)) if target.focused else (_class_name(api, target.hwnd),)
    return "qt-wm-char" if any(name.startswith("Qt") for name in names) else "unicode-sendinput"


def write_focused(target: FocusToken, text: str) -> None:
    text = sanitize_text(text)
    if not target.hwnd or capture_target() != target.hwnd:
        raise InputError("输入窗口已切换，已暂停写入")
    api = _api()
    if target.focused and _focused(api) != target.focused:
        raise InputError("输入控件已切换，已暂停写入")
    # Avoid Ctrl/Alt/Shift/Win combinations, including while push-to-talk is held.
    if any(api.GetAsyncKeyState(key) & 0x8000 for key in (16, 17, 18, 91, 92)):
        raise InputError("修饰键仍按下，已暂停写入")
    if backend_name(target) == "unicode-sendinput":
        units = text.encode("utf-16-le")
        records = []
        for i in range(0, len(units), 2):
            for flags in (4, 6):
                entry = _INPUT()
                entry.type = 1
                entry.ki = _KEYBDINPUT(0, int.from_bytes(units[i:i+2], "little"), flags, 0, 0)
                records.append(entry)
        if records:
            api.SendInput.argtypes = [ctypes.c_uint, ctypes.POINTER(_INPUT), ctypes.c_int]
            api.SendInput.restype = ctypes.c_uint
            # Recheck after constructing the batch; never refocus another window.
            if capture_target() != target.hwnd or (target.focused and _focused(api) != target.focused):
                raise InputError("输入目标已切换，已暂停写入")
            batch = (_INPUT * len(records))(*records)
            if api.SendInput(len(records), batch, ctypes.sizeof(_INPUT)) != len(records):
                raise InputError("Unicode 输入未被系统完整接受（可能是权限限制）；请检查已输入内容，勿自动重试")
        return
    api.SendMessageTimeoutW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t, ctypes.c_uint, ctypes.c_uint, ctypes.POINTER(ctypes.c_size_t)]
    api.SendMessageTimeoutW.restype = ctypes.c_ssize_t
    units = text.encode("utf-16-le")
    for i in range(0, len(units), 2):
        if capture_target() != target.hwnd:
            raise InputError("输入窗口已切换，已暂停写入")
        if target.focused and _focused(api) != target.focused:
            raise InputError("输入控件已切换，已暂停写入")
        result = ctypes.c_size_t()
        if not api.SendMessageTimeoutW(target.focused or target.hwnd, 0x102, int.from_bytes(units[i:i+2], 'little'), 1, 2, 1000, ctypes.byref(result)):
            raise InputError("WM_CHAR 输入消息失败或超时；可能已部分输入，请检查目标内容，勿自动重试")
