from PySide6.QtCore import QMimeData, QTimer
from PySide6.QtWidgets import QApplication

from windows import native


class Inserter:
    def __init__(self):
        self.backup = None
        self.owned = None

    def restore(self):
        if self.backup is None:
            return
        if native.sequence() == self.owned:
            clipboard = QApplication.clipboard()
            if self.backup.formats():
                clipboard.setMimeData(self.backup)
            else:
                clipboard.clear()
        self.backup = None
        self.owned = None

    def insert(self, target, text, original_sequence):
        if not native.can_insert(target):
            return False
        if target.native_editor:
            return native.insert_native(target, text)
        self.restore()
        if native.sequence() != original_sequence or native.modifiers_down():
            return False
        clipboard = QApplication.clipboard()
        current = clipboard.mimeData()
        backup = QMimeData()
        if current is not None:
            for kind in current.formats():
                backup.setData(kind, current.data(kind))
        if native.sequence() != original_sequence or not native.can_insert(target):
            return False
        self.backup = backup
        clipboard.setText(text)
        self.owned = native.sequence()
        if not native.paste(target):
            self.restore()
            return False
        QTimer.singleShot(550, lambda: self.restore_if_current(backup))
        return True

    def restore_if_current(self, token):
        if self.backup is token:
            self.restore()
