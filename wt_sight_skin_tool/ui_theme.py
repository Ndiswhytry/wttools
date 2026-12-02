from __future__ import annotations

from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication


BG_APP = "#17191d"
BG_TOP = "#1d2025"
BG_MAIN = BG_APP
BG_RAIL = "#1a1d22"
BG_PANEL = "#23272d"
BG_CARD = "#2b3037"
BG_INPUT = "#20242a"
BG_HOVER = "#343a43"
BORDER = "#3a4048"
BORDER_LIGHT = "#464d57"
ACCENT = "#5b8def"
ACCENT_HOVER = "#6e9cf2"
FG_TEXT = "#edf2f7"
FG_MUTED = "#a0a8b5"
FG_SUBTLE = "#737b87"
SUCCESS = "#57c785"
WARNING = "#e5b567"
DANGER = "#e66a73"

FONT_UI = ("Segoe UI", 9)
FONT_UI_SMALL = ("Segoe UI", 8)
FONT_TITLE = ("Segoe UI", 10, "bold")
FONT_MONO = ("Consolas", 9)


def configure_theme(app: QApplication) -> None:
    app.setFont(QFont(*FONT_UI))
    app.setStyleSheet(
        f"""
        QWidget {{ background: {BG_APP}; color: {FG_TEXT}; }}
        QMainWindow, QDialog {{ background: {BG_TOP}; }}
        QFrame[card="true"] {{ background: {BG_CARD}; border: 1px solid {BORDER}; border-radius: 4px; }}
        QPushButton, QToolButton {{ background: {BG_CARD}; border: 1px solid {BORDER}; border-radius: 4px; padding: 6px 9px; }}
        QPushButton:hover, QToolButton:hover {{ background: {BG_HOVER}; }}
        QPushButton:pressed, QToolButton:checked {{ background: {ACCENT}; }}
        QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QListWidget, QTreeWidget, QPlainTextEdit {{
            background: {BG_INPUT}; border: 1px solid {BORDER}; border-radius: 3px; padding: 4px;
            selection-background-color: {ACCENT};
        }}
        QTabWidget::pane {{ border: 1px solid {BORDER}; }}
        QTabBar::tab {{ background: {BG_TOP}; color: {FG_MUTED}; padding: 8px 16px; }}
        QTabBar::tab:selected {{ background: {BG_PANEL}; color: {FG_TEXT}; }}
        QHeaderView::section {{ background: {BG_CARD}; color: {FG_MUTED}; border: 0; padding: 6px; }}
        QScrollBar:vertical {{ background: {BG_PANEL}; width: 10px; }}
        QScrollBar::handle:vertical {{ background: {BORDER}; min-height: 20px; }}
        QMenuBar, QMenu {{ background: {BG_TOP}; color: {FG_TEXT}; }}
        QMenu::item:selected {{ background: {ACCENT}; }}
        QCheckBox, QRadioButton {{ spacing: 6px; }}
        QToolTip {{ background: {BG_CARD}; color: {FG_TEXT}; border: 1px solid {BORDER}; }}
        """
    )
