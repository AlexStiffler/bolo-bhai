import ctypes as ct
import os
from ctypes import wintypes as w
from dataclasses import dataclass
from pathlib import PureWindowsPath

user = ct.WinDLL("user32", use_last_error=True)
ULONG_PTR = ct.c_size_t


class GuiInfo(ct.Structure):
    _fields_ = [
        ("size", w.DWORD),
        ("flags", w.DWORD),
        *[(field, w.HWND) for field in ("active", "focus", "capture", "menu", "move", "caret")],
        ("rect", w.RECT),
    ]


class Keyboard(ct.Structure):
    _fields_ = [
        ("vk", w.WORD),
        ("scan", w.WORD),
        ("flags", w.DWORD),
        ("time", w.DWORD),
        ("extra", ULONG_PTR),
    ]


class Mouse(ct.Structure):
    _fields_ = [
        ("x", w.LONG),
        ("y", w.LONG),
        ("data", w.DWORD),
        ("flags", w.DWORD),
        ("time", w.DWORD),
        ("extra", ULONG_PTR),
    ]


class InputData(ct.Union):
    _fields_ = [("keyboard", Keyboard), ("mouse", Mouse)]


class Input(ct.Structure):
    _fields_ = [("kind", w.DWORD), ("data", InputData)]


class MonitorInfo(ct.Structure):
    _fields_ = [
        ("size", w.DWORD),
        ("monitor", w.RECT),
        ("work", w.RECT),
        ("flags", w.DWORD),
        ("device", w.WCHAR * 32),
    ]


def api(name, result, *arguments):
    fn = getattr(user, name)
    fn.restype = result
    fn.argtypes = arguments
    return fn


foreground = api("GetForegroundWindow", w.HWND)
thread_process = api("GetWindowThreadProcessId", w.DWORD, w.HWND, ct.POINTER(w.DWORD))
gui_info = api("GetGUIThreadInfo", w.BOOL, w.DWORD, ct.POINTER(GuiInfo))
class_name = api("GetClassNameW", ct.c_int, w.HWND, w.LPWSTR, ct.c_int)
get_style = api("GetWindowLongW", w.LONG, w.HWND, ct.c_int)
key_state = api("GetAsyncKeyState", ct.c_short, ct.c_int)
send_input = api("SendInput", w.UINT, w.UINT, ct.POINTER(Input), ct.c_int)
sequence = api("GetClipboardSequenceNumber", w.DWORD)
monitor_from_window = api("MonitorFromWindow", w.HANDLE, w.HWND, w.DWORD)
monitor_info = api("GetMonitorInfoW", w.BOOL, w.HANDLE, ct.POINTER(MonitorInfo))
send_message = api(
    "SendMessageTimeoutW",
    ct.c_ssize_t,
    w.HWND,
    w.UINT,
    ULONG_PTR,
    ct.c_void_p,
    w.UINT,
    w.UINT,
    ct.POINTER(ULONG_PTR),
)


@dataclass(frozen=True)
class Target:
    window: int
    focus: int
    process: int
    control: str

    @property
    def native_editor(self):
        name = self.control.lower()
        return name == "edit" or name.startswith("richedit")

    @property
    def blocked(self):
        return self.native_editor and bool(get_style(self.focus, -16) & (0x0020 | 0x0800))


def executable_name(target):
    if target is None:
        return ""
    kernel = ct.WinDLL("kernel32", use_last_error=True)
    handle = kernel.OpenProcess
    handle.argtypes = (w.DWORD, w.BOOL, w.DWORD)
    handle.restype = w.HANDLE
    query = kernel.QueryFullProcessImageNameW
    query.argtypes = (w.HANDLE, w.DWORD, w.LPWSTR, ct.POINTER(w.DWORD))
    query.restype = w.BOOL
    close = kernel.CloseHandle
    close.argtypes = (w.HANDLE,)
    close.restype = w.BOOL
    focused_process = w.DWORD()
    thread_process(target.focus, ct.byref(focused_process))
    process = handle(0x1000, False, focused_process.value or target.process)
    if not process:
        return ""
    try:
        buffer = ct.create_unicode_buffer(32768)
        size = w.DWORD(len(buffer))
        if query(process, 0, buffer, ct.byref(size)):
            return PureWindowsPath(buffer.value).name.lower()
    finally:
        close(process)
    return ""


def capture():
    window = foreground()
    process = w.DWORD()
    info = GuiInfo(size=ct.sizeof(GuiInfo))
    if not window:
        return None
    thread = thread_process(window, ct.byref(process))
    if not thread or process.value == os.getpid() or not gui_info(thread, ct.byref(info)):
        return None
    if not info.focus or foreground() != window:
        return None
    name = ct.create_unicode_buffer(256)
    if not class_name(info.focus, name, len(name)):
        return None
    return Target(window, info.focus, process.value, name.value)


def down(key):
    return bool(key_state(key) & 0x8000)


def qt_screen(window, screens):
    info = MonitorInfo(size=ct.sizeof(MonitorInfo))
    if not monitor_info(monitor_from_window(window, 2), ct.byref(info)):
        return None
    return next((screen for screen in screens if screen.name() == info.device), None)


def modifiers_down():
    return any(map(down, (0x10, 0x11, 0x12, 0x5B, 0x5C)))


def can_insert(target):
    return target is not None and capture() == target and not target.blocked


def insert_native(target, text):
    if not can_insert(target):
        return False
    normalized = text.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\r\n")
    buffer = ct.create_unicode_buffer(normalized)
    result = ULONG_PTR()
    # EM_REPLACESEL addresses the captured editor and supports Unicode and undo.
    return bool(
        send_message(
            target.focus, 0x00C2, 1, ct.cast(buffer, ct.c_void_p), 0x0003, 250, ct.byref(result)
        )
    )


def paste(target):
    if not can_insert(target) or modifiers_down():
        return False
    events = (Input * 4)(
        *[
            Input(1, InputData(keyboard=Keyboard(key, 0, flags, 0, 0)))
            for key, flags in ((0x11, 0), (0x56, 0), (0x56, 2), (0x11, 2))
        ]
    )
    return send_input(len(events), events, ct.sizeof(Input)) == len(events)


CTRL_SHIFT_KEYS = {0x10, 0x11, 0xA0, 0xA1, 0xA2, 0xA3}


class NumpadShortcut:
    def __init__(self, enabled):
        self.held = False
        self.modifier_interrupted = False
        self.other_keys = set()
        self._enabled = enabled
        callback_type = ct.WINFUNCTYPE(ct.c_ssize_t, ct.c_int, w.WPARAM, w.LPARAM)
        self._next = api("CallNextHookEx", ct.c_ssize_t, w.HANDLE, ct.c_int, w.WPARAM, w.LPARAM)
        install = api("SetWindowsHookExW", w.HANDLE, ct.c_int, callback_type, w.HINSTANCE, w.DWORD)
        self._callback = callback_type(self._keyboard)
        get_module = ct.windll.kernel32.GetModuleHandleW
        get_module.argtypes = [w.LPCWSTR]
        get_module.restype = w.HINSTANCE
        self.handle = install(13, self._callback, get_module(None), 0)

    def _keyboard(self, code, message, event):
        if code != 0:
            return self._next(None, code, message, event)
        key = ct.cast(event, ct.POINTER(w.DWORD))[0]
        pressed = message in (0x0100, 0x0104)
        if key in CTRL_SHIFT_KEYS:
            if not pressed:
                self.modifier_interrupted = False
        elif pressed:
            self.other_keys.add(key)
            if down(0x11) and down(0x10):
                self.modifier_interrupted = True
        else:
            self.other_keys.discard(key)
        if key == 0x6D:
            if message in (0x0101, 0x0105) and self.held:
                self.held = False
                return 1
            if message in (0x0100, 0x0104) and (self.held or (down(0x11) and self._enabled())):
                self.held = True
                return 1
        return self._next(None, code, message, event)

    def close(self):
        if self.handle:
            api("UnhookWindowsHookEx", w.BOOL, w.HANDLE)(self.handle)
            self.handle = None
