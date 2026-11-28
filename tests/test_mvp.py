import io
import json
import subprocess
import sys
from types import SimpleNamespace

import pytest
from PySide6.QtWidgets import QApplication

from config.settings import Settings
from core.shortcut import Shortcut
from transcription import worker
from windows import native
from windows.insertion import Inserter


def test_settings_roundtrip_and_corruption(tmp_path):
    path = tmp_path / "settings.json"
    settings = Settings(language="Hindi", mode="Toggle")
    settings.save(path)
    assert Settings.load(path) == settings
    path.write_text('{"timeout": -5}')
    assert Settings.load(path) == Settings()


def test_push_to_talk_edges():
    shortcut = Shortcut()
    assert shortcut.update(True, True, False) == "start"
    assert shortcut.update(True, True, True) is None
    assert shortcut.update(False, True, True) == "stop"


def test_toggle_edges():
    shortcut = Shortcut()
    assert shortcut.update(True, False, False) == "start"
    assert shortcut.update(False, False, True) is None
    assert shortcut.update(True, False, True) == "stop"


@pytest.mark.parametrize(("data", "key"), [(bytes(40), "error"), (bytes(16000), "text")])
def test_worker_short_and_silent(data, key):
    result = subprocess.run(
        [sys.executable, "-m", "transcription.worker", "missing", "16000", ""],
        input=data,
        capture_output=True,
        check=True,
        timeout=10,
    )
    assert key in json.loads(result.stdout)


@pytest.mark.parametrize("language", ["en", "hi", ""])
def test_worker_preserves_provider_text(monkeypatch, language):
    pcm = b"\x01\x00" * 16000
    expected = "नमस्ते, review API v2."

    class Provider:
        def __init__(self, model, device):
            assert (model, device) == ("base", "cuda")

        def transcribe(self, audio, rate, lang):
            assert (audio, rate, lang) == (pcm, 16000, language or None)
            return expected

    monkeypatch.setattr(worker, "FasterWhisper", Provider)
    monkeypatch.setattr(sys, "argv", ["worker", "base", "16000", language, "cuda"])
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(buffer=io.BytesIO(pcm)))
    result = worker.main()
    assert (result["text"], result["device"]) == (expected, "cuda")


def test_target_mismatch_and_password(monkeypatch):
    target = native.Target(1, 2, 100, "Edit")
    monkeypatch.setattr(native, "capture", lambda: target)
    monkeypatch.setattr(native, "get_style", lambda *_: 0x20)
    assert not native.can_insert(target)
    monkeypatch.setattr(native, "get_style", lambda *_: 0)
    assert native.can_insert(target)
    monkeypatch.setattr(native, "capture", lambda: native.Target(1, 3, 100, "Edit"))
    assert not native.can_insert(target)


def test_clipboard_respects_sequence(monkeypatch, app):
    assert app is not None
    inserter = Inserter()
    target = native.Target(1, 2, 100, "Custom")
    # Virtualize the user's clipboard so the test never overwrites their data.
    from PySide6.QtCore import QMimeData

    class Clipboard:
        number = 1
        data = QMimeData()

        def mimeData(self):
            return self.data

        def setMimeData(self, data):
            self.data = data
            self.number += 1

        def setText(self, text):
            data = QMimeData()
            data.setText(text)
            self.setMimeData(data)

        def text(self):
            return self.data.text()

    clipboard = Clipboard()
    monkeypatch.setattr(QApplication, "clipboard", lambda: clipboard)
    monkeypatch.setattr(native, "sequence", lambda: clipboard.number)
    monkeypatch.setattr(native, "can_insert", lambda _: True)
    monkeypatch.setattr(native, "modifiers_down", lambda: False)
    monkeypatch.setattr(native, "paste", lambda _: True)
    clipboard.setText("previous")
    assert not inserter.insert(target, "dictation", clipboard.number - 1)
    assert inserter.insert(target, "dictation", clipboard.number)
    inserter.restore()
    assert clipboard.text() == "previous"
    assert inserter.insert(target, "dictation", clipboard.number)
    clipboard.setText("user change")
    inserter.restore()
    assert clipboard.text() == "user change"


def test_resident_worker_loads_once(monkeypatch, capsys):
    pcm = b"\x01\x00" * 16000
    header = json.dumps([len(pcm), 16000, "en"]).encode() + b"\n"
    calls = []

    class Provider:
        def __init__(self, model, device):
            calls.append((model, device))

        def warm_up(self):
            calls.append("warm")

        def transcribe(self, audio, rate, language):
            assert (audio, rate, language) == (pcm, 16000, "en")
            return "Test speech"

    monkeypatch.setattr(worker, "FasterWhisper", Provider)
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(buffer=io.BytesIO((header + pcm) * 2)))
    worker.serve("base")
    ready, first, second = map(json.loads, capsys.readouterr().out.splitlines())
    assert ready == {"ready": True}
    assert first["text"] == second["text"] == "Test speech"
    assert calls == [("base", "cuda"), "warm"]


def test_ctrl_shift_alone_starts_after_hold_and_stops_on_release():
    from core.shortcut import ModifierHold

    chord = ModifierHold()
    assert chord.update(True, False, 1) is None
    assert chord.update(True, False, 1.2) is None
    assert chord.update(True, False, 1.25) == "start"
    assert chord.update(True, False, 1.3) is None
    assert chord.update(False, False, 1.4) == "stop"


def test_ctrl_shift_other_shortcuts_are_ignored_or_cancelled():
    from core.shortcut import ModifierHold

    chord = ModifierHold()
    assert chord.update(True, False, 1) is None
    assert chord.update(True, True, 1.1) is None
    assert chord.update(True, False, 2) is None
    assert chord.update(False, False, 2.1) is None
    assert chord.update(True, False, 3) is None
    assert chord.update(True, False, 3.3) == "start"
    assert chord.update(True, True, 3.4) == "cancel"
    assert chord.update(False, False, 3.5) is None
