import csv
import sqlite3
from collections import deque
from datetime import datetime
from math import ceil
from pathlib import Path

import sounddevice as sd
from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from audio.recorder import inputs
from config.settings import CLEANUP_PROVIDERS, DEVICES, LANGUAGES, SHORTCUTS, Settings
from core.openai_protocol import MODEL
from core.writing import MODES, parse_dictionary
from windows import credentials


def icon():
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.GlobalColor.transparent)
    with QPainter(pixmap) as painter:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#1a61cc"))
        painter.drawRoundedRect(2, 2, 60, 60, 17, 17)
        pen = QPen(QColor("#ffffff"), 4)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        for index, height in enumerate((12, 26, 36, 26, 12)):
            x = 16 + index * 8
            painter.drawLine(x, 32 - height // 2, x, 32 + height // 2)
    return QIcon(pixmap)


class Waveform(QWidget):
    def __init__(self):
        super().__init__()
        self.levels = deque(maxlen=23)
        self.reset()
        self.setFixedSize(103, 26)
        self.setAccessibleName("Live microphone level")
        self.pen = QPen(QColor("#1a61cc"), 2.2)
        self.pen.setCapStyle(Qt.PenCapStyle.RoundCap)

    def reset(self):
        self.levels.clear()
        self.levels.extend([0.0] * self.levels.maxlen)

    def paintEvent(self, event):
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(self.pen)
            center = self.height() // 2
            for index, level in enumerate(self.levels):
                x = 2 + index * 4
                height = ceil(1 + 9 * level)
                painter.setOpacity(0.24 + 0.76 * index / (self.levels.maxlen - 1))
                painter.drawLine(x, center - height, x, center + height)


class ActivityRing(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(18, 18)
        self.angle = 0
        self.timer = QTimer(self, interval=32)
        self.timer.timeout.connect(self.advance)

    def advance(self):
        self.angle = (self.angle - 14) % 360
        self.update()

    def showEvent(self, event):
        self.timer.start()
        super().showEvent(event)

    def hideEvent(self, event):
        self.timer.stop()
        super().hideEvent(event)

    def paintEvent(self, event):
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            ring = QRectF(3, 3, 12, 12)
            pen = QPen(QColor("#d8e7f9"), 1.8)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.drawEllipse(ring)
            pen.setColor(QColor("#1a61cc"))
            painter.setPen(pen)
            painter.drawArc(ring, self.angle * 16, 105 * 16)


class Overlay(QWidget):
    def __init__(self, cancel):
        super().__init__(
            None,
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(242, 48)
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        body = QWidget(objectName="dictationPill")
        body.setStyleSheet("""
            #dictationPill {
                background: #f7faff;
                border: 1px solid #c2d6f2;
                border-radius: 24px;
            }
            #liveDot { background: #1a61cc; border-radius: 3px; }
            #elapsed { color: #203e64; font-size: 13px; font-weight: 600; }
            #processing { color: #203e64; font-size: 13px; font-weight: 600; }
            #cancel {
                border-radius: 14px; border: 1px solid #d6e3f6;
                background: #eaf2fe; color: #2c507d; padding: 0;
                font-size: 18px; font-weight: 400;
            }
            #cancel:hover { background: #fce8e6; color: #a32b28; border-color: #efc2be; }
            #cancel:pressed { background: #f5d3cf; }
        """)
        outer.addWidget(body)
        row = QHBoxLayout(body)
        row.setContentsMargins(15, 0, 9, 0)
        row.setSpacing(9)
        self.views = QStackedWidget()
        row.addWidget(self.views, 1)
        close = QPushButton("×", objectName="cancel")
        close.setFixedSize(28, 28)
        close.setAccessibleName("Cancel dictation")
        close.setToolTip("Cancel dictation")
        close.setCursor(Qt.CursorShape.PointingHandCursor)
        close.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        close.clicked.connect(cancel)
        row.addWidget(close)

        self.live_view = QWidget()
        live = QHBoxLayout(self.live_view)
        live.setContentsMargins(0, 0, 4, 0)
        live.setSpacing(8)
        dot = QWidget(objectName="liveDot")
        dot.setFixedSize(6, 6)
        self.wave = Waveform()
        self.elapsed = QLabel(objectName="elapsed")
        self.elapsed.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.elapsed.setAccessibleName("Recording duration")
        live.addWidget(dot)
        live.addWidget(self.wave, 1)
        live.addWidget(self.elapsed)
        self.views.addWidget(self.live_view)

        self.processing_view = QWidget()
        processing = QHBoxLayout(self.processing_view)
        processing.setContentsMargins(0, 0, 0, 0)
        processing.setSpacing(8)
        processing.addWidget(ActivityRing())
        self.status = QLabel(objectName="processing")
        processing.addWidget(self.status, 1)
        self.views.addWidget(self.processing_view)

    def position(self, screen):
        area = screen.availableGeometry()
        self.move(area.center().x() - self.width() // 2, area.bottom() - self.height() - 38)

    def begin_recording(self):
        self.wave.reset()
        self.views.setCurrentWidget(self.live_view)
        self.recording(0, 0)

    def recording(self, elapsed, level):
        minutes, seconds = divmod(int(elapsed), 60)
        duration = f"{minutes:02d}:{seconds:02d}"
        if self.elapsed.text() != duration:
            self.elapsed.setText(duration)
        self.wave.levels.append(level)
        self.wave.update()

    def processing(self, message="Putting it into words…"):
        self.status.setText(message)
        self.views.setCurrentWidget(self.processing_view)


class DictionaryDialog(QDialog):
    def __init__(self, source, parent):
        super().__init__(parent)
        self.setWindowTitle("Bolo Bhai Dictionary")
        self.resize(540, 330)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("One correction per line, in CSV format."))
        self.editor = QPlainTextEdit(source)
        self.editor.setPlaceholderText("open ai,OpenAI")
        layout.addWidget(self.editor)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setProperty("variant", "primary")
        buttons.addButton("Import CSV", QDialogButtonBox.ButtonRole.ActionRole).clicked.connect(
            self.import_csv
        )
        buttons.addButton("Export CSV", QDialogButtonBox.ButtonRole.ActionRole).clicked.connect(
            self.export_csv
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def accept(self):
        try:
            parse_dictionary(self.editor.toPlainText())
        except (csv.Error, ValueError) as error:
            QMessageBox.warning(self, "Check dictionary", str(error))
        else:
            super().accept()

    def import_csv(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Replace dictionary from CSV", "", "CSV (*.csv)"
        )
        if path:
            try:
                source = Path(path).read_text(encoding="utf-8-sig")
                parse_dictionary(source)
            except (OSError, UnicodeError, csv.Error, ValueError) as error:
                QMessageBox.warning(self, "Could not import dictionary", str(error))
            else:
                if (
                    self.editor.toPlainText().strip()
                    and QMessageBox.question(
                        self, "Replace dictionary", "Replace the current dictionary with this CSV?"
                    )
                    != QMessageBox.StandardButton.Yes
                ):
                    return
                self.editor.setPlainText(source)

    def export_csv(self):
        source = self.editor.toPlainText()
        try:
            parse_dictionary(source)
            path, _ = QFileDialog.getSaveFileName(
                self, "Export dictionary", "dictionary.csv", "CSV (*.csv)"
            )
            if path:
                Path(path).write_text(source, encoding="utf-8-sig")
        except (OSError, csv.Error, ValueError) as error:
            QMessageBox.warning(self, "Could not export dictionary", str(error))


APP_PRESETS = {
    "Outlook (classic)": "outlook.exe",
    "Outlook (new)": "olk.exe",
    "Microsoft Teams": "ms-teams.exe",
    "WhatsApp": "whatsapp.exe",
    "ChatGPT": "chatgpt.exe",
    "Google Chrome": "chrome.exe",
    "Microsoft Edge": "msedge.exe",
    "Visual Studio Code": "code.exe",
    "Notepad": "notepad.exe",
    "Microsoft Word": "winword.exe",
}


class AppProfiles(QWidget):
    def __init__(self, profiles, foreground_app):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Choose a writing mode by Windows application."))
        details = "Profiles use the app executable. Browsers share one mode across tabs."
        if foreground_app:
            details += f" Last focused app: {foreground_app}."
        hint = QLabel(details)
        hint.setWordWrap(True)
        hint.setProperty("muted", True)
        layout.addWidget(hint)

        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["Executable", "Writing mode"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().hide()
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        layout.addWidget(self.table)
        for executable, mode in sorted(profiles.items()):
            self.add_row(executable, mode)

        actions = QHBoxLayout()
        presets = QComboBox()
        presets.addItem("Custom executable", "")
        for label, executable in APP_PRESETS.items():
            presets.addItem(label, executable)
        actions.addWidget(presets, 1)
        add = QPushButton("Add")
        add.clicked.connect(lambda: self.add_row(presets.currentData()))
        actions.addWidget(add)
        remove = QPushButton("Remove")
        remove.clicked.connect(self.remove_row)
        actions.addWidget(remove)
        layout.addLayout(actions)

    def add_row(self, executable, mode="Professional"):
        row = self.table.rowCount()
        self.table.insertRow(row)
        item = QTableWidgetItem(executable)
        self.table.setItem(row, 0, item)
        select = QComboBox()
        select.addItems(list(MODES))
        select.setCurrentText(mode)
        self.table.setCellWidget(row, 1, select)
        self.table.selectRow(row)
        if not executable:
            self.table.editItem(item)

    def remove_row(self):
        if self.table.currentRow() >= 0:
            self.table.removeRow(self.table.currentRow())

    def profiles(self):
        result = {}
        for row in range(self.table.rowCount()):
            executable = self.table.item(row, 0).text().strip().lower()
            if (
                not executable.endswith(".exe")
                or len(executable) <= 4
                or any(character in executable for character in "/\\:")
            ):
                raise ValueError("Enter an executable name such as notepad.exe.")
            if executable in result:
                raise ValueError(f"Only one profile can be saved for {executable}.")
            result[executable] = self.table.cellWidget(row, 1).currentText()
        return result


class HistoryPane(QWidget):
    def __init__(self, activity, enabled):
        super().__init__()
        self.activity = activity
        self.rows = []
        layout = QVBoxLayout(self)
        self.enabled = QCheckBox("Save future transcripts on this PC")
        self.enabled.setChecked(enabled)
        layout.addWidget(self.enabled)
        hint = QLabel("Your most recent 100 saved transcripts. Audio is never saved.")
        hint.setProperty("muted", True)
        layout.addWidget(hint)
        self.entries = QListWidget()
        self.entries.setMaximumHeight(150)
        self.entries.currentRowChanged.connect(self.preview)
        layout.addWidget(self.entries)
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setPlaceholderText("Select a saved transcript.")
        layout.addWidget(self.text, 1)
        buttons = QHBoxLayout()
        self.copy = QPushButton("Copy")
        self.copy.clicked.connect(lambda: QApplication.clipboard().setText(self.text.toPlainText()))
        buttons.addWidget(self.copy)
        self.clear = QPushButton("Clear saved history…")
        self.clear.clicked.connect(self.clear_history)
        buttons.addWidget(self.clear)
        buttons.addStretch()
        layout.addLayout(buttons)
        self.refresh()

    def refresh(self):
        try:
            self.rows = self.activity.history()
        except (OSError, sqlite3.Error):
            self.rows = []
            self.text.setPlaceholderText("Saved history could not be opened.")
        self.entries.clear()
        for stamp, text in self.rows:
            date = datetime.fromisoformat(stamp).astimezone().strftime("%d %b, %H:%M")
            preview = " ".join(text.split())[:75]
            self.entries.addItem(f"{date}    {preview}")
        self.entries.setCurrentRow(0 if self.rows else -1)
        self.preview(self.entries.currentRow())
        self.clear.setEnabled(bool(self.rows))

    def preview(self, row):
        self.text.setPlainText(self.rows[row][1] if row >= 0 else "")
        self.copy.setEnabled(row >= 0)

    def clear_history(self):
        if (
            QMessageBox.question(
                self,
                "Clear saved history",
                "Delete all saved transcripts? Usage totals will be kept.",
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        try:
            self.activity.clear_history()
        except (OSError, sqlite3.Error):
            QMessageBox.warning(self, "Bolo Bhai", "Saved transcripts could not be deleted.")
        self.refresh()


class SettingsDialog(QDialog):
    def __init__(self, settings, status, activity, startup_enabled, foreground_app):
        super().__init__()
        self.setWindowTitle("Bolo Bhai Dashboard")
        self.setMinimumSize(620, 530)
        self.resize(725, 590)
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 17, 22, 16)
        root.setSpacing(12)
        header = QHBoxLayout()
        header.addWidget(QLabel("Bolo Bhai", objectName="dashboardTitle"))
        header.addStretch()
        header.addWidget(QLabel(status, objectName="dashboardStatus"))
        root.addLayout(header)
        self.tabs = QTabWidget()
        root.addWidget(self.tabs, 1)

        overview = self.form_page("Overview")
        overview.addRow("Speech model", QLabel(settings.model))
        cleanup = settings.ollama_model if settings.writing_mode != "Raw" else ""
        if settings.writing_mode != "Raw" and settings.cleanup_provider == "OpenAI":
            cleanup = f"OpenAI · {MODEL}"
        elif settings.cleanup_provider != "Ollama":
            cleanup = ""
        overview.addRow("Writing cleanup", QLabel(cleanup or "Built-in formatter"))
        overview.addRow("Default writing mode", QLabel(settings.writing_mode))
        overview.addRow("Shortcut", QLabel(settings.shortcut))
        try:
            count, words = activity.totals()
            saved = f"{count:,} dictations  ·  {words:,} words"
        except (OSError, sqlite3.Error):
            saved = "Unavailable"
        usage = QHBoxLayout()
        usage.setSpacing(12)
        for label, value in (
            (
                "This session",
                f"{activity.session_count:,} dictations  ·  {activity.session_words:,} words",
            ),
            ("Saved totals", saved),
        ):
            card = QFrame(objectName="usageCard")
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(13, 10, 13, 10)
            card_layout.addWidget(QLabel(label, objectName="usageCaption"))
            card_layout.addWidget(QLabel(value, objectName="usageValue"))
            usage.addWidget(card, 1)
        overview.addRow(usage)
        self.save_totals = QCheckBox("Keep usage counts on this PC")
        self.save_totals.setChecked(settings.save_totals)
        overview.addRow("", self.save_totals)
        self.startup = QCheckBox("Start Bolo Bhai when I sign in to Windows")
        self.startup.setChecked(startup_enabled)
        overview.addRow("", self.startup)

        dictation = self.form_page("Dictation")
        self.microphone = QComboBox()
        self.microphone.addItem("Windows default input", "")
        try:
            for label, _ in inputs():
                self.microphone.addItem(label, label)
        except (sd.PortAudioError, OSError):
            pass
        chosen = self.microphone.findData(settings.microphone)
        if chosen < 0:
            self.microphone.addItem(settings.microphone + " (unavailable)", settings.microphone)
            chosen = self.microphone.count() - 1
        self.microphone.setCurrentIndex(chosen)
        self.model = QLineEdit(settings.model)
        self.model.setPlaceholderText("Cached model name or local folder")
        self.device = self.combo(DEVICES, settings.device)
        self.cuda_runtime = QLineEdit(settings.cuda_runtime)
        self.cuda_runtime.setPlaceholderText("Optional NVIDIA runtime folder")
        self.language = self.combo(LANGUAGES, settings.language)
        self.shortcut = self.combo(SHORTCUTS, settings.shortcut)
        self.mode = self.combo(("Push to talk", "Toggle"), settings.mode)
        self.timeout = QSpinBox()
        self.timeout.setRange(10, 600)
        self.timeout.setValue(settings.timeout)
        self.timeout.setSuffix(" s")
        for name, widget in (
            ("Microphone", self.microphone),
            ("Speech model", self.model),
            ("Compute device", self.device),
            ("CUDA runtime", self.cuda_runtime),
            ("Language", self.language),
            ("Shortcut", self.shortcut),
            ("Activation", self.mode),
            ("Processing timeout", self.timeout),
        ):
            dictation.addRow(name, widget)

        writing = self.form_page("Writing")
        self.dictionary = settings.dictionary
        self.writing_mode = self.combo(MODES, settings.writing_mode)
        self.ollama_model = QLineEdit(settings.ollama_model)
        self.ollama_model.setPlaceholderText("Optional installed local Ollama model")
        self.custom_instructions = QLineEdit(settings.custom_instructions)
        self.custom_instructions.setPlaceholderText("Used with Custom mode and Ollama")
        dictionary_button = QPushButton("Edit corrections…")
        dictionary_button.clicked.connect(self.edit_dictionary)
        writing.addRow("Default writing mode", self.writing_mode)
        self.cleanup_provider = self.combo(CLEANUP_PROVIDERS, settings.cleanup_provider)
        writing.addRow("Polishing provider", self.cleanup_provider)
        writing.addRow("Ollama model", self.ollama_model)
        key_row = QHBoxLayout()
        self.key_status = QLabel()
        key_row.addWidget(self.key_status, 1)
        add_key = QPushButton("Set key…")
        add_key.clicked.connect(self.edit_openai_key)
        key_row.addWidget(add_key)
        self.remove_key_button = QPushButton("Remove")
        self.remove_key_button.clicked.connect(self.remove_openai_key)
        key_row.addWidget(self.remove_key_button)
        writing.addRow("OpenAI API key", key_row)
        provider_hint = QLabel(
            "OpenAI sends transcript text for polishing. Microphone audio stays local."
        )
        provider_hint.setWordWrap(True)
        provider_hint.setProperty("muted", True)
        writing.addRow(provider_hint)
        self.refresh_key_status()
        writing.addRow("Custom instructions", self.custom_instructions)
        writing.addRow("Local dictionary", dictionary_button)

        self.app_profiles = AppProfiles(settings.app_modes, foreground_app)
        self.tabs.addTab(self.app_profiles, "App profiles")
        self.history = HistoryPane(activity, settings.save_history)
        self.tabs.addTab(self.history, "History")

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        save = buttons.button(QDialogButtonBox.StandardButton.Save)
        save.setProperty("variant", "primary")
        self.model.textChanged.connect(lambda value: save.setEnabled(bool(value.strip())))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    def form_page(self, name):
        page = QWidget()
        layout = QFormLayout(page)
        layout.setContentsMargins(19, 19, 19, 19)
        layout.setVerticalSpacing(11)
        layout.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.tabs.addTab(page, name)
        return layout

    def refresh_key_status(self):
        try:
            saved = bool(credentials.get_key())
        except (OSError, UnicodeError):
            saved = False
        self.key_status.setText("Saved in Windows" if saved else "No key saved")
        self.remove_key_button.setEnabled(saved)

    def edit_openai_key(self):
        key, accepted = QInputDialog.getText(
            self,
            "OpenAI API key",
            "Paste your OpenAI API key.",
            QLineEdit.EchoMode.Password,
        )
        if accepted:
            try:
                credentials.save_key(key)
            except (OSError, ValueError) as error:
                QMessageBox.warning(self, "Bolo Bhai", str(error))
            self.refresh_key_status()

    def remove_openai_key(self):
        if (
            QMessageBox.question(
                self, "Remove OpenAI API key", "Remove the saved key from this Windows account?"
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        try:
            credentials.remove_key()
        except OSError:
            QMessageBox.warning(self, "Bolo Bhai", "The saved key could not be removed.")
        self.refresh_key_status()

    def edit_dictionary(self):
        dialog = DictionaryDialog(self.dictionary, self)
        if dialog.exec():
            self.dictionary = dialog.editor.toPlainText()
        dialog.deleteLater()

    def accept(self):
        try:
            self.app_profiles.profiles()
        except ValueError as error:
            self.tabs.setCurrentWidget(self.app_profiles)
            QMessageBox.warning(self, "Check app profiles", str(error))
        else:
            super().accept()

    @staticmethod
    def combo(values, selected):
        box = QComboBox()
        box.addItems(list(values))
        box.setCurrentText(selected)
        return box

    def result_settings(self):
        return Settings(
            model=self.model.text().strip(),
            language=self.language.currentText(),
            shortcut=self.shortcut.currentText(),
            mode=self.mode.currentText(),
            timeout=self.timeout.value(),
            device=self.device.currentText(),
            cuda_runtime=self.cuda_runtime.text().strip(),
            writing_mode=self.writing_mode.currentText(),
            ollama_model=self.ollama_model.text().strip(),
            cleanup_provider=self.cleanup_provider.currentText(),
            custom_instructions=self.custom_instructions.text().strip(),
            dictionary=self.dictionary,
            microphone=self.microphone.currentData(),
            app_modes=self.app_profiles.profiles(),
            save_history=self.history.enabled.isChecked(),
            save_totals=self.save_totals.isChecked(),
        )


def copy_dialog(text):
    dialog = QDialog()
    dialog.setWindowTitle("Bolo Bhai Transcript")
    dialog.resize(490, 310)
    layout = QVBoxLayout(dialog)
    layout.addWidget(QLabel("Automatic insertion was unavailable."))
    editor = QPlainTextEdit(text)
    editor.setReadOnly(True)
    layout.addWidget(editor)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
    copy = buttons.addButton("Copy transcript", QDialogButtonBox.ButtonRole.ActionRole)
    copy.setProperty("variant", "primary")

    def copy_text():
        editor.selectAll()
        editor.copy()
        copy.setText("Copied")

    copy.clicked.connect(copy_text)
    buttons.rejected.connect(dialog.reject)
    return dialog
