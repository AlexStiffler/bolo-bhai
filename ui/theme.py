from pathlib import Path

from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette

THEME = """
QDialog, QMenu { background: #f7f9fc; color: #202124; }
QLabel, QCheckBox { color: #202124; }
QLabel[muted="true"] { color: #526176; }
QToolTip { background: #26354a; color: white; border: 0; padding: 5px; }

QPushButton {
    background: #ffffff; color: #1454b5; border: 1px solid #c6d1e0;
    border-radius: 17px; padding: 7px 15px; min-height: 18px; font-weight: 600;
}
QPushButton:hover { background: #edf4ff; border-color: #a7c6f9; }
QPushButton:pressed { background: #dceafd; }
QPushButton[variant="primary"] { color: #ffffff; background: #1a61cc; border-color: #1a61cc; }
QPushButton[variant="primary"]:hover { background: #154eaa; border-color: #154eaa; }
QPushButton:focus { border-color: #0d479f; }
QPushButton:disabled { color: #697687; background: #ecf0f5; border-color: #dce2e9; }

QComboBox, QLineEdit, QPlainTextEdit, QSpinBox {
    color: #202124; background: #ffffff; border: 1px solid #c6d1e0;
    border-radius: 8px; padding: 7px 10px; selection-background-color: #c2dcff;
    selection-color: #122b50;
}
QComboBox, QSpinBox { padding-right: 24px; }
QComboBox::drop-down { border: none; width: 24px; background: transparent; }
QSpinBox::up-button, QSpinBox::down-button { border: none; width: 20px; background: transparent; }
QComboBox::down-arrow, QSpinBox::down-arrow { image: url("$ICONS/chevron-down.png"); width: 12px; height: 8px; }
QSpinBox::up-arrow { image: url("$ICONS/chevron-up.png"); width: 12px; height: 8px; }
QComboBox:hover, QLineEdit:hover, QPlainTextEdit:hover, QSpinBox:hover { border-color: #94a9c6; }
QComboBox:focus, QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus { border-color: #1a61cc; }
QComboBox QAbstractItemView {
    background: #ffffff; color: #202124; border: 1px solid #c6d1e0;
    selection-background-color: #d7e8ff; selection-color: #173763; outline: none;
}

QMenu { border: 1px solid #d6e0ed; padding: 5px; }
QMenu::item { padding: 8px 23px 8px 12px; border-radius: 7px; }
QMenu::item:selected { background: #dceafd; color: #173763; }
QMenu::item:disabled { color: #737f90; }
QMenu::separator { height: 1px; background: #e0e6ef; margin: 3px 8px; }

#dashboardTitle { font-size: 31px; font-weight: 600; color: #162844; }
#dashboardStatus {
    background: #dff4ec; color: #14634d; padding: 6px 12px;
    border: 1px solid #b8e5d4; border-radius: 14px; font-weight: 600;
}
QTabWidget::pane { border: 1px solid #d9e3ef; border-radius: 15px; background: #ffffff; top: -1px; }
QTabBar::tab {
    color: #43536a; background: #f7f9fc; padding: 10px 15px;
    margin-right: 4px; border-radius: 17px; font-weight: 600;
}
QTabBar::tab:hover { background: #edf3fc; }
QTabBar::tab:selected { color: #12488f; background: #d7e8ff; }
QCheckBox { spacing: 8px; }
QFrame#usageCard { background: #eef5ff; border: 1px solid #d7e6fb; border-radius: 13px; }
#usageCaption { color: #405a7c; font-size: 12px; font-weight: 600; }
#usageValue { color: #153358; font-size: 17px; font-weight: 600; }
QListWidget, QTableWidget {
    color: #202124; background: #ffffff; border: 1px solid #d9e3ef;
    border-radius: 8px; gridline-color: #e5ebf4; selection-background-color: #d7e8ff;
    selection-color: #173763;
}
QHeaderView::section { color: #385373; background: #ecf3fd; border: 0; padding: 8px; font-weight: 600; }
"""


def apply_theme(app):
    app.setStyle("Fusion")
    assets = Path(__file__).resolve().parents[1] / "assets"
    font_path = assets / "fonts" / "Roboto.ttf"
    font_id = QFontDatabase.addApplicationFont(str(font_path))
    families = QFontDatabase.applicationFontFamilies(font_id) if font_id >= 0 else []
    app.setFont(QFont(families[0] if families else "Segoe UI", 10))
    palette = QPalette()
    for role, color in (
        (QPalette.ColorRole.Window, "#f7f9fc"),
        (QPalette.ColorRole.Base, "#ffffff"),
        (QPalette.ColorRole.Text, "#202124"),
        (QPalette.ColorRole.WindowText, "#202124"),
        (QPalette.ColorRole.ButtonText, "#202124"),
        (QPalette.ColorRole.Button, "#f2f6fc"),
        (QPalette.ColorRole.Highlight, "#1a61cc"),
        (QPalette.ColorRole.HighlightedText, "#ffffff"),
        (QPalette.ColorRole.Link, "#1454b5"),
    ):
        palette.setColor(role, QColor(color))
    app.setPalette(palette)
    app.setStyleSheet(THEME.replace("$ICONS", (assets / "icons").as_posix()))
