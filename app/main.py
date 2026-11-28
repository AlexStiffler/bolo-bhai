import csv
import json
import os
import sqlite3
import sys
import sysconfig
from dataclasses import replace
from pathlib import Path
from time import monotonic

from PySide6.QtCore import QLockFile, QObject, QProcess, QProcessEnvironment, Qt, QTimer
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon

from audio.recorder import Recorder
from config.managed import managed_cleanup
from config.settings import DEFAULT_SHORTCUT, DEVICES, LANGUAGES, SETTINGS_PATH, SHORTCUTS, Settings
from core.ollama import OllamaRefiner
from core.openai_cleanup import OpenAIRefiner
from core.shortcut import ModifierHold, Shortcut
from core.writing import (
    apply_dictionary,
    format_locally,
    is_word,
    ollama_payload,
    preserves_content,
)
from storage.activity import Activity
from ui.theme import apply_theme
from ui.widgets import Overlay, SettingsDialog, copy_dialog, icon
from windows import native, startup
from windows.insertion import Inserter

CLEANUP_TIMEOUT = 6


class Flow(QObject):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.settings = Settings.load()
        managed = managed_cleanup()
        if managed:
            self.settings = replace(
                self.settings, cleanup_provider="OpenAI", writing_mode="Professional"
            )
        self.activity = Activity()
        self.recording_writing_mode = None
        self.shortcut = Shortcut()
        self.modifier_hold = ModifierHold()
        self.modifier_recording = False
        self.refiner = OllamaRefiner(self)
        self.refiner.completed.connect(self.refinement_finished)
        self.openai = OpenAIRefiner(self, managed)
        self.openai.completed.connect(self.refinement_finished)
        self.active_refiner = None
        self.cleanup_warmer = OllamaRefiner(self)
        self.cleanup_warmer.completed.connect(self.cleanup_warmed)
        self.warm_cleanup_after = 0.0
        self.refinement_fallback = None
        self.inserter = Inserter()
        self.overlay = Overlay(self.cancel)
        self.tray = QSystemTrayIcon(icon(), self)
        self.menu = QMenu()
        self.action = self.menu.addAction("Start dictation", self.toggle)
        self.pause = self.menu.addAction("Pause")
        self.pause.setCheckable(True)
        self.pause.toggled.connect(self.set_paused)
        self.menu.addSeparator()
        self.menu.addAction("Exit", self.exit)
        self.tray.setContextMenu(self.menu)
        self.tray.setToolTip("Bolo Bhai · Local dictation")
        self.tray.show()
        self.recorder = None
        self.worker = None
        self.worker_ready = False
        self.worker_stopping = False
        self.rewarm_after_stop = False
        self.pending_audio = None
        self.warm_deadline = 0.0
        self.exiting = False
        self.target = None
        self.last_target = None
        self.phase = "Idle"
        self.dialog = None
        self.settings_dialog = None
        self.deadline = 0.0
        self.numpad_shortcut = native.NumpadShortcut(
            lambda: (
                self.settings.shortcut == DEFAULT_SHORTCUT
                and not self.pause.isChecked()
                and self.settings_dialog is None
            )
        )
        self.timer = QTimer(self, timerType=Qt.TimerType.PreciseTimer, interval=16)
        self.timer.timeout.connect(self.tick)
        self.timer.start()
        QTimer.singleShot(0, self.warm_gpu)
        QTimer.singleShot(0, self.warm_cleanup)

    def set_phase(self, phase):
        self.phase = phase
        self.action.setText(
            {
                "Recording": "Stop dictation",
                "Transcribing": "Cancel transcription",
                "Refining": "Cancel text cleanup",
            }.get(phase, "Start dictation")
        )
        self.action.setEnabled(
            phase in ("Idle", "Recording", "Transcribing", "Refining")
            and not self.pause.isChecked()
        )

    def notify(self, message):
        self.tray.showMessage("Bolo Bhai", message)

    def tick(self):
        if not self.menu.isVisible():
            target = native.capture()
            if target and target.control not in (
                "TrayNotifyWnd",
                "ToolbarWindow32",
                "Shell_TrayWnd",
                "#32768",
            ):
                if self.phase == "Idle":
                    self.last_target = target
                elif target != self.target:
                    self.target_changed = True
        if self.settings.shortcut == DEFAULT_SHORTCUT and self.numpad_shortcut.handle:
            pressed = native.down(0x11) and self.numpad_shortcut.held
        else:
            pressed = all(map(native.down, SHORTCUTS[self.settings.shortcut]))
        action = self.shortcut.update(
            pressed, self.settings.mode == "Push to talk", self.phase == "Recording"
        )
        enabled = not self.pause.isChecked() and self.settings_dialog is None
        held = enabled and native.down(0x11) and native.down(0x10)
        other_key = held and (
            bool(self.numpad_shortcut.other_keys) or self.numpad_shortcut.modifier_interrupted
            if self.numpad_shortcut.handle
            else any(native.down(key) for key in range(8, 255) if key not in native.CTRL_SHIFT_KEYS)
        )
        modifier_action = self.modifier_hold.update(held, other_key, monotonic())
        if modifier_action in ("stop", "cancel") and self.modifier_recording:
            self.modifier_recording = False
            if modifier_action == "stop" and enabled:
                self.stop()
            else:
                self.cancel()
        elif modifier_action == "start" and not pressed and self.phase == "Idle":
            self.start()
            self.modifier_recording = self.phase == "Recording"
        if self.phase == "Recording":
            self.overlay.recording(monotonic() - self.started, self.recorder.level)
        if self.phase == "Transcribing" and monotonic() >= self.deadline:
            self.cancel()
            self.notify("Local transcription timed out.")
        elif self.phase == "Refining" and monotonic() >= self.deadline:
            self.active_refiner.abort()
            self.refinement_finished(None, reason="AI cleanup took too long.")
        elif (
            self.phase != "Transcribing"
            and self.warm_deadline
            and monotonic() >= self.warm_deadline
        ):
            self.stop_worker()
            self.tray.setToolTip("Bolo Bhai · GPU warm-up timed out")
        if enabled and not self.modifier_recording:
            if action == "start" and self.phase == "Idle":
                self.start()
            elif action == "stop":
                self.stop()

    def toggle(self):
        if self.phase == "Recording":
            self.stop()
        elif self.phase in ("Transcribing", "Refining"):
            self.cancel()
        elif self.phase == "Idle":
            self.start(self.last_target)

    def start(self, target=None):
        if (
            self.phase != "Idle"
            or self.recorder is not None
            or self.worker_stopping
            or self.pause.isChecked()
            or self.settings_dialog
        ):
            return
        self.target = target or native.capture()
        self.target_changed = False
        if self.target and self.target.blocked:
            self.notify("Dictation is unavailable in this field.")
            return
        if self.dialog:
            self.dialog.close()
        self.inserter.restore()
        self.recording_writing_mode = self.settings.app_modes.get(
            native.executable_name(self.target), self.settings.writing_mode
        )
        if self.recording_writing_mode != "Raw":
            self.warm_cleanup()
        self.clipboard_at_start = native.sequence()
        self.started = monotonic()
        self.recorder = Recorder(self.settings.microphone)
        self.recorder.audio_ready.connect(self.audio_ready)
        self.recorder.failed.connect(self.audio_failed)
        self.recorder.finished.connect(self.recorder_finished)
        self.set_phase("Recording")
        self.overlay.begin_recording()
        point = QCursor.pos()
        screen = native.qt_screen(self.target.window, self.app.screens()) if self.target else None
        self.overlay.position(screen or self.app.screenAt(point) or self.app.primaryScreen())
        self.overlay.show()
        self.recorder.start()

    def stop(self):
        if self.phase == "Recording":
            self.set_phase("Stopping")
            self.overlay.processing("Finishing audio…")
            self.recorder.stop_requested.set()

    def audio_failed(self, message):
        if self.phase != "Cancelling":
            self.notify(message)
        self.set_phase("Cancelling")

    def recorder_finished(self):
        self.recorder.deleteLater()
        self.recorder = None
        if self.phase == "Cancelling" and not self.worker_stopping:
            self.reset()

    def audio_ready(self, pcm, rate):
        if self.phase == "Cancelling":
            return
        self.set_phase("Transcribing")
        self.overlay.processing()
        self.deadline = monotonic() + self.settings.timeout
        language = LANGUAGES[self.settings.language] or ""
        if DEVICES[self.settings.device] == "cuda":
            self.pending_audio = (pcm, rate, language)
            self.warm_gpu()
            if self.worker_ready:
                self.send_pending_audio()
            else:
                self.overlay.processing("Warming up Whisper…")
        else:
            self.launch_worker([self.settings.model, str(rate), language, "cpu"], pcm)

    def warm_cleanup(self):
        settings = self.settings
        if (
            self.exiting
            or self.pause.isChecked()
            or settings.cleanup_provider != "Ollama"
            or not settings.ollama_model
            or self.cleanup_warmer.reply is not None
            or monotonic() < self.warm_cleanup_after
            or all(mode == "Raw" for mode in (settings.writing_mode, *settings.app_modes.values()))
        ):
            return
        self.cleanup_warmer.start(
            {"model": settings.ollama_model, "prompt": "", "stream": False, "keep_alive": "30m"}
        )

    def cleanup_warmed(self, ready):
        self.warm_cleanup_after = monotonic() + (25 * 60 if ready else 30)

    def warm_gpu(self):
        if self.exiting or self.pause.isChecked() or DEVICES[self.settings.device] != "cuda":
            return
        if self.worker_stopping:
            self.rewarm_after_stop = True
        elif self.worker is None:
            self.warm_deadline = monotonic() + self.settings.timeout
            self.tray.setToolTip("Bolo Bhai · Warming GPU")
            self.launch_worker(["--resident", self.settings.model])

    def launch_worker(self, arguments, pcm=None):
        worker = QProcess(self)
        self.worker = worker
        worker.setWorkingDirectory(str(Path(__file__).resolve().parents[1]))
        env = QProcessEnvironment.systemEnvironment()
        env.insert("HF_HUB_OFFLINE", "1")
        env.insert("HF_HUB_DISABLE_TELEMETRY", "1")
        worker.setStandardErrorFile(QProcess.nullDevice())
        if pcm is None:
            worker.readyReadStandardOutput.connect(lambda: self.read_gpu_worker(worker))
        else:
            worker.started.connect(lambda: self.send_audio(worker, pcm))
        worker.finished.connect(
            lambda code, _: self.worker_finished(worker, code, resident=pcm is None)
        )
        worker.errorOccurred.connect(
            lambda error: self.worker_error(worker, error, resident=pcm is None)
        )
        executable = sys.executable
        prefix = ["--transcription-worker"]
        if getattr(sys, "frozen", False):
            executable = str(Path(sys.executable).with_name("BoloBhaiWorker.exe"))
        else:
            # Launch the interpreter directly so QProcess.kill stops inference itself.
            executable = sys._base_executable
            env.insert("PYTHONPATH", sysconfig.get_path("purelib"))
            prefix = ["-m", "transcription.worker"]
        device = DEVICES[self.settings.device]
        if device == "cuda" and self.settings.cuda_runtime:
            root = Path(self.settings.cuda_runtime)
            paths = sorted(path for path in root.glob("nvidia/*/bin") if path.is_dir())
            paths.append(root)
            env.insert("PATH", os.pathsep.join([*(str(path) for path in paths), env.value("PATH")]))
        worker.setProcessEnvironment(env)
        worker.start(executable, [*prefix, *arguments])

    @staticmethod
    def send_audio(worker, pcm):
        worker.write(pcm)
        worker.closeWriteChannel()

    def send_pending_audio(self):
        if self.pending_audio is not None:
            pcm, rate, language = self.pending_audio
            self.pending_audio = None
            self.overlay.processing()
            header = json.dumps([len(pcm), rate, language]).encode("ascii") + b"\n"
            self.worker.write(header)
            self.worker.write(pcm)

    def read_gpu_worker(self, worker):
        while worker is self.worker and not self.worker_stopping and worker.canReadLine():
            result = self.parse_result(bytes(worker.readLine()))
            if result.get("ready"):
                self.worker_ready = True
                self.warm_deadline = 0.0
                self.tray.setToolTip("Bolo Bhai · GPU ready")
                self.send_pending_audio()
            elif self.phase == "Transcribing":
                self.finish_transcription(result)
            elif result.get("error"):
                self.tray.setToolTip("Bolo Bhai · GPU unavailable")
                self.notify(result["error"])

    def worker_error(self, worker, error, *, resident):
        if error == QProcess.ProcessError.FailedToStart:
            self.worker_finished(worker, -1, resident=resident)

    @staticmethod
    def parse_result(raw):
        try:
            result = json.loads(raw)
        except (ValueError, UnicodeError):
            return {}
        return result if isinstance(result, dict) else {}

    def worker_finished(self, worker, code, *, resident):
        if worker is not self.worker:
            return
        if resident and code == 0:
            self.read_gpu_worker(worker)
        raw = bytes(worker.readAllStandardOutput())
        was_stopping = self.worker_stopping
        should_rewarm = self.rewarm_after_stop
        self.worker = None
        self.worker_ready = False
        self.worker_stopping = False
        self.rewarm_after_stop = False
        self.warm_deadline = 0.0
        self.pending_audio = None
        worker.deleteLater()
        if self.phase == "Cancelling":
            if self.recorder is None:
                self.reset()
        elif self.phase == "Transcribing":
            self.finish_transcription(self.parse_result(raw) if code == 0 else {})
        elif resident and not was_stopping:
            self.tray.setToolTip("Bolo Bhai · GPU unavailable")
        if should_rewarm:
            self.warm_gpu()

    def finish_transcription(self, result):
        self.pending_audio = None
        text = result.get("text")
        if text is None:
            self.reset()
            self.notify(result.get("error", "The transcription worker stopped unexpectedly."))
            return
        if not text:
            self.reset()
            self.notify("No speech detected.")
            return
        try:
            text = apply_dictionary(text, self.settings.dictionary)
        except (csv.Error, ValueError):
            self.notify("Dictionary corrections were skipped. Check the dictionary in Settings.")
        mode = self.recording_writing_mode or self.settings.writing_mode
        formatted = format_locally(text, mode)
        if (
            mode in ("Professional", "Casual", "Email")
            and formatted
            and is_word(formatted[-1])
            and any("\u0900" <= char <= "\u097f" for char in formatted)
        ):
            formatted += "।"
        provider = self.settings.cleanup_provider
        if mode != "Raw" and (
            provider == "OpenAI" or (provider == "Ollama" and self.settings.ollama_model)
        ):
            self.active_refiner = self.openai if provider == "OpenAI" else self.refiner
            self.refinement_fallback = formatted or text
            self.set_phase("Refining")
            self.overlay.processing("Polishing your words…")
            self.deadline = monotonic() + CLEANUP_TIMEOUT
            if provider == "OpenAI":
                custom = self.settings.custom_instructions if mode == "Custom" else ""
                self.openai.start(self.refinement_fallback, custom)
            else:
                self.refiner.start(
                    ollama_payload(
                        self.settings.ollama_model,
                        mode,
                        self.settings.custom_instructions,
                        self.refinement_fallback,
                        preserve=True,
                    )
                )
        else:
            self.deliver(formatted or text)

    def refinement_finished(self, edited, *, reason=None):
        if self.phase != "Refining":
            return
        fallback, self.refinement_fallback = self.refinement_fallback, None
        refiner, self.active_refiner = self.active_refiner, None
        if edited is not None and not preserves_content(fallback, edited):
            edited = None
            reason = (
                "OpenAI's edit changed the recognized words."
                if refiner is self.openai
                else "The AI edit changed dictated words."
            )
        if edited is None:
            detail = reason or refiner.failure or "AI cleanup could not finish."
            self.notify(detail + " Used the Whisper transcript with basic formatting.")
        self.deliver(edited or fallback)

    def deliver(self, text):
        if text:
            try:
                self.activity.record(
                    text, history=self.settings.save_history, totals=self.settings.save_totals
                )
            except (OSError, sqlite3.Error):
                self.notify("Bolo Bhai could not save local activity.")
        target = None if self.target_changed else self.target
        self.reset()
        if text and not self.inserter.insert(target, text, self.clipboard_at_start):
            if self.dialog:
                self.dialog.close()
            self.dialog = copy_dialog(text)
            self.dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            self.dialog.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
            self.dialog.destroyed.connect(self.clear_dialog)
            self.dialog.show()

    def clear_dialog(self):
        self.dialog = None

    def reset(self):
        self.overlay.hide()
        self.target = None
        self.recording_writing_mode = None
        self.set_phase("Idle")

    def stop_worker(self):
        self.pending_audio = None
        self.warm_deadline = 0.0
        self.rewarm_after_stop = False
        if self.worker is not None:
            self.worker_stopping = True
            self.worker.kill()

    def cancel(self):
        self.overlay.hide()
        if self.phase == "Idle":
            return
        if self.phase == "Refining":
            self.active_refiner.abort()
            self.active_refiner = None
            self.refinement_fallback = None
        transcribing = self.phase == "Transcribing"
        self.set_phase("Cancelling")
        if self.recorder is not None:
            self.recorder.stop_requested.set()
        if transcribing and self.worker is not None:
            self.stop_worker()
            self.warm_gpu()
        elif self.recorder is None and not self.worker_stopping:
            self.reset()

    def set_paused(self, paused):
        if paused:
            self.cancel()
            self.stop_worker()
            self.cleanup_warmer.abort()
            self.tray.setToolTip("Bolo Bhai · Paused")
        else:
            self.tray.setToolTip("Bolo Bhai · Local dictation")
            self.warm_gpu()
            self.warm_cleanup()
        self.set_phase(self.phase)

    def show_settings(self):
        if self.phase != "Idle" or self.settings_dialog:
            return
        status = "Paused" if self.pause.isChecked() else "Ready"
        if status == "Ready" and self.worker_ready:
            status = "GPU ready"
        try:
            at_sign_in = startup.enabled()
        except OSError:
            at_sign_in = False
        dialog = SettingsDialog(
            self.settings,
            status,
            self.activity,
            at_sign_in,
            native.executable_name(self.last_target),
        )
        self.settings_dialog = dialog
        if dialog.exec():
            settings = dialog.result_settings()
            try:
                settings.save()
                previous = self.settings
                self.settings = settings
                if (settings.ollama_model, settings.cleanup_provider) != (
                    previous.ollama_model,
                    previous.cleanup_provider,
                ):
                    self.cleanup_warmer.abort()
                    self.warm_cleanup_after = 0.0
                if (settings.device, settings.model, settings.cuda_runtime) != (
                    previous.device,
                    previous.model,
                    previous.cuda_runtime,
                ):
                    self.stop_worker()
                    self.tray.setToolTip("Bolo Bhai · Local dictation")
            except OSError:
                self.notify("Settings could not be saved.")
            else:
                if dialog.startup.isChecked() != at_sign_in:
                    try:
                        startup.set_enabled(dialog.startup.isChecked())
                    except OSError:
                        self.notify("Windows sign-in preference could not be changed.")
        self.settings_dialog = None
        dialog.deleteLater()
        self.warm_gpu()
        self.warm_cleanup()

    def exit(self):
        self.exiting = True
        self.cleanup_warmer.abort()
        self.timer.stop()
        self.numpad_shortcut.close()
        self.cancel()
        self.stop_worker()
        if self.worker is not None:
            self.worker.waitForFinished(2000)
        self.inserter.restore()
        self.tray.hide()
        if self.recorder is None:
            self.app.quit()
        else:
            self.recorder.finished.connect(self.app.quit)


def main():
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName("Bolo Bhai")
    app.setWindowIcon(icon())
    apply_theme(app)
    SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    lock = QLockFile(str(SETTINGS_PATH.with_name("instance.lock")))
    if not lock.tryLock(0):
        QMessageBox.information(None, "Bolo Bhai", "Bolo Bhai is already running.")
        return 1
    if not QSystemTrayIcon.isSystemTrayAvailable():
        QMessageBox.critical(None, "Bolo Bhai", "The Windows system tray is unavailable.")
        return 1
    flow = Flow(app)
    if "--dashboard" in sys.argv and not flow.openai.managed:
        QTimer.singleShot(0, flow.show_settings)
    result = app.exec()
    flow.tray.hide()
    lock.unlock()
    return result


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--transcription-worker":
        from transcription.worker import run

        del sys.argv[1]
        run()
    else:
        sys.exit(main())
