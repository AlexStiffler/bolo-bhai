"""Interactive Windows smoke test. Run in an unlocked desktop session."""

import ctypes as ct
import os
import subprocess
import sys
import wave
from ctypes import wintypes as w
from time import monotonic, sleep

from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from app import main
from audio.recorder import Recorder, inputs, sd
from windows import native


def editor():
    create = native.api(
        "CreateWindowExW",
        w.HWND,
        w.DWORD,
        w.LPCWSTR,
        w.LPCWSTR,
        w.DWORD,
        ct.c_int,
        ct.c_int,
        ct.c_int,
        ct.c_int,
        w.HWND,
        w.HMENU,
        w.HINSTANCE,
        ct.c_void_p,
    )
    handle = create(0, "EDIT", "", 0x10CF0004, 100, 100, 450, 200, None, None, None, None)
    assert handle
    native.user.SetForegroundWindow(handle)
    native.user.SetFocus(handle)
    print(handle, os.getpid(), flush=True)
    msg = w.MSG()
    while native.user.GetMessageW(ct.byref(msg), None, 0, 0) > 0:
        if msg.message == 0x0010:
            break
        native.user.TranslateMessage(ct.byref(msg))
        native.user.DispatchMessageW(ct.byref(msg))


def send_keys(keys, flags):
    map_key = native.api("MapVirtualKeyW", w.UINT, w.UINT, w.UINT)
    events = (native.Input * len(keys))(
        *[
            native.Input(
                1, native.InputData(keyboard=native.Keyboard(0, map_key(key, 0), flags | 8, 0, 0))
            )
            for key in keys
        ]
    )
    assert native.send_input(len(keys), events, ct.sizeof(native.Input)) == len(keys)


def focus_test_editor(hwnd):
    foreground = native.api("SetForegroundWindow", w.BOOL, w.HWND)
    if foreground(hwnd):
        return
    # The smoke runner is launched from a background shell on the same desktop.
    current_thread = ct.windll.kernel32.GetCurrentThreadId()
    other_thread = native.thread_process(native.foreground(), None)
    editor_thread = native.thread_process(hwnd, None)
    attach = native.api("AttachThreadInput", w.BOOL, w.DWORD, w.DWORD, w.BOOL)
    if other_thread and attach(current_thread, other_thread, True):
        attached_editor = attach(current_thread, editor_thread, True)
        try:
            native.api("BringWindowToTop", w.BOOL, w.HWND)(hwnd)
            foreground(hwnd)
            native.api("SetFocus", w.HWND, w.HWND)(hwnd)
        finally:
            if attached_editor:
                attach(current_thread, editor_thread, False)
            attach(current_thread, other_thread, False)


def main_test(fixture):
    with wave.open(fixture, "rb") as source:
        assert source.getnchannels() == 1 and source.getsampwidth() == 2
        rate = source.getframerate()
        pcm = source.readframes(source.getnframes())

    app = QApplication([])
    main.apply_theme(app)
    assert QSystemTrayIcon.isSystemTrayAvailable()
    flow = main.Flow(app)
    assert flow.tray.isVisible()
    runtime = os.environ.get("FLOW_AI_SMOKE_CUDA_RUNTIME", "")
    model = os.environ.get("FLOW_AI_SMOKE_MODEL", "base")
    ollama_model = os.environ.get("FLOW_AI_SMOKE_OLLAMA_MODEL", "")
    flow.settings = main.Settings(
        model=model,
        language="English",
        dictionary="meeting,team meeting",
        writing_mode="Raw",
        app_modes={"python.exe": "Professional"},
        ollama_model=ollama_model,
        device="NVIDIA GPU (CUDA)" if runtime else "CPU",
        cuda_runtime=runtime,
    )
    notices = []
    rewrites = []
    flow.refiner.completed.connect(rewrites.append)
    flow.notify = notices.append

    def wait_until(predicate, timeout=15):
        deadline = monotonic() + timeout
        while monotonic() < deadline:
            app.processEvents()
            if predicate():
                return
            sleep(0.015)
        raise AssertionError(f"Timed out in phase {flow.phase}")

    # Read actual microphone frames without storing or displaying their contents.
    default_input = sd.default.device[0]
    selected_input = next((name for name, index in inputs() if index == default_input), "")
    microphone = Recorder(selected_input)
    captured = []
    errors = []
    microphone.audio_ready.connect(lambda data, _: captured.append(len(data)))
    microphone.failed.connect(errors.append)
    microphone.start()
    sleep(0.75)
    microphone.stop_requested.set()
    assert microphone.wait(5000)
    app.processEvents()
    assert captured and captured[0] > 8000, errors
    print("Physical microphone delivered audio frames through the input picker.", flush=True)

    class FixtureRecorder(Recorder):
        def run(self):
            if self.stop_requested.wait(5):
                self.audio_ready.emit(pcm, rate)

    main.Recorder = FixtureRecorder
    if runtime:
        wait_until(lambda: flow.worker_ready, timeout=90)
        resident_worker = flow.worker
    child = subprocess.Popen(
        [sys.executable, "-m", "tests.windows_smoke", "--editor"],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        hwnd, editor_pid = map(int, child.stdout.readline().split())
        focus_test_editor(hwnd)
        foreground = native.foreground()
        actual_keyboard = foreground == hwnd
        if actual_keyboard:
            target = native.capture()
            assert target and target.process == editor_pid, target
        else:
            print("Windows denied editor activation. Simulating input state for this run.")
            target = native.Target(hwnd, hwnd, editor_pid, "Edit")
            native.capture = lambda: target
            key_state = set()
            native.down = key_state.__contains__
            flow.numpad_shortcut.close()
        keys = (
            (0x11, 0x10)
            if os.environ.get("FLOW_AI_SMOKE_CTRL_SHIFT")
            else main.SHORTCUTS[flow.settings.shortcut]
        )
        try:
            if actual_keyboard:
                send_keys(keys, 0)
            else:
                key_state.update(keys)
            wait_until(lambda: flow.phase == "Recording", timeout=3)
            assert flow.overlay.isVisible()
            assert native.foreground() == foreground, (
                foreground,
                native.foreground(),
                int(flow.overlay.winId()),
            )
            assert flow.overlay.views.currentWidget() is flow.overlay.live_view
            assert flow.overlay.elapsed.text() == "00:00"
            assert flow.recording_writing_mode == "Professional"
        finally:
            if actual_keyboard:
                send_keys(keys[::-1], 2)
            else:
                key_state.clear()
        transcribe_start = monotonic()
        wait_until(lambda: flow.phase == "Idle", timeout=90 if runtime else 45)
        first_latency = monotonic() - transcribe_start
        result = native.ULONG_PTR()
        buffer = ct.create_unicode_buffer(512)

        def read_editor():
            assert native.send_message(
                hwnd, 0x000D, len(buffer), ct.cast(buffer, ct.c_void_p), 3, 250, ct.byref(result)
            )
            return buffer.value

        text = read_editor()
        if ollama_model:
            assert rewrites == [text] and "team meeting" in text.lower(), (rewrites, notices)
            assert "three" in text.lower() or "3" in text, text
            print("Live Ollama rewrite was inserted into the editor.", flush=True)
        else:
            assert any(
                fragment in text.lower()
                for fragment in (
                    "team meeting starts at three",
                    "team meeting starts at 3",
                )
            ), (text, flow.dialog is not None, notices)
        if runtime:
            assert flow.worker is resident_worker and flow.worker_ready
            flow.start(target)
            transcribe_start = monotonic()
            flow.stop()
            wait_until(lambda: flow.phase == "Idle", timeout=35 if ollama_model else 15)
            second_latency = monotonic() - transcribe_start
            assert flow.worker is resident_worker and flow.worker_ready
            if ollama_model:
                assert len(rewrites) == 2 and all(rewrites)
                assert read_editor() == "".join(rewrites)
            else:
                assert read_editor() == text + text
            print(
                f"Same RTX 3060 worker, {len(pcm) / (2 * rate):.2f}s audio: "
                f"{first_latency:.2f}s and {second_latency:.2f}s from stop to insertion.",
                flush=True,
            )
        assert native.insert_native(target, " Hindi: नमस्ते\nEnglish")
        original = read_editor()
        assert "नमस्ते\r\nEnglish" in original
        print("Tray, overlay focus, local speech recognition and Unicode insertion passed.")
        print(
            "Shortcut used Windows keyboard events."
            if actual_keyboard
            else "Shortcut used simulated key state."
        )

        flow.start(target)
        flow.stop()
        wait_until(lambda: flow.phase == "Transcribing")
        flow.cancel()
        wait_until(lambda: flow.phase == "Idle")
        assert flow.recorder is None and read_editor() == original
        if runtime:
            wait_until(lambda: flow.worker_ready, timeout=90)
            assert flow.worker is not resident_worker
            flow.pause.setChecked(True)
            wait_until(lambda: flow.worker is None)
            flow.pause.setChecked(False)
            wait_until(lambda: flow.worker_ready, timeout=90)
            print("GPU worker recovered after cancellation and reloaded after pause.")
        else:
            assert flow.worker is None
        print("Cancellation during processing passed.")
    finally:
        if "hwnd" in locals():
            native.api("PostMessageW", w.BOOL, w.HWND, w.UINT, native.ULONG_PTR, ct.c_ssize_t)(
                hwnd, 0x0010, 0, 0
            )
        try:
            child.wait(3)
        except subprocess.TimeoutExpired:
            child.terminate()
            child.wait(5)
        flow.exit()


if __name__ == "__main__":
    if sys.argv[1] == "--editor":
        editor()
    else:
        os.environ["HF_HUB_OFFLINE"] = "1"
        main_test(sys.argv[1])
