import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from wt_sight_skin_tool.app import App
from wt_sight_skin_tool.models import Primitive


class HotkeyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt_app = QApplication.instance() or QApplication([])

    def test_tool_hotkeys_work_when_child_widget_has_focus(self):
        app = App()
        app.show()
        self.qt_app.processEvents()
        focus_widget = app.tool_buttons["ref_move"]
        hotkeys = (
            (Qt.Key.Key_R, "ref_move"),
            (Qt.Key.Key_L, "line"),
            (Qt.Key.Key_C, "freehand"),
            (Qt.Key.Key_Q, "quad"),
            (Qt.Key.Key_H, "hatch"),
            (Qt.Key.Key_S, "select"),
        )

        for key, expected_tool in hotkeys:
            focus_widget.setFocus()
            QTest.keyClick(focus_widget, key)
            self.assertEqual(app.tool, expected_tool)

        app.close()

    def test_ctrl_d_duplicates_and_ctrl_a_clears_selection(self):
        app = App()
        app.doc.primitives.append(Primitive("line", [(0, 0), (10, 5)]))
        app.selection = 0
        app.show()
        self.qt_app.processEvents()
        focus_widget = app.tool_buttons["select"]
        focus_widget.setFocus()

        QTest.keyClick(focus_widget, Qt.Key.Key_D, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(len(app.doc.primitives), 2)
        self.assertEqual(app.selection, 1)

        QTest.keyClick(focus_widget, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
        self.assertIsNone(app.selection)
        app.close()

    def test_russian_layout_tool_and_control_hotkeys(self):
        app = App()
        app.doc.primitives.append(Primitive("line", [(0, 0), (10, 5)]))
        app.selection = 0
        app.show()
        self.qt_app.processEvents()
        focus_widget = app.tool_buttons["ref_move"]
        russian_hotkeys = (
            ("к", "ref_move"),
            ("д", "line"),
            ("с", "freehand"),
            ("й", "quad"),
            ("р", "hatch"),
            ("ы", "select"),
        )

        for character, expected_tool in russian_hotkeys:
            event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_unknown, Qt.KeyboardModifier.NoModifier, character)
            QApplication.sendEvent(focus_widget, event)
            self.assertEqual(app.tool, expected_tool)

        event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_unknown, Qt.KeyboardModifier.ControlModifier, "в")
        QApplication.sendEvent(focus_widget, event)
        self.assertEqual(len(app.doc.primitives), 2)

        event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_unknown, Qt.KeyboardModifier.ControlModifier, "ф")
        QApplication.sendEvent(focus_widget, event)
        self.assertIsNone(app.selection)
        app.close()

    def test_russian_layout_file_and_history_shortcuts(self):
        app = App()
        app.show()
        self.qt_app.processEvents()
        focus_widget = app.tool_buttons["ref_move"]
        shortcuts = (
            ("т", "new_sight"),
            ("щ", "open_project"),
            ("ы", "save_project"),
            ("я", "undo"),
            ("н", "redo"),
        )

        for character, callback_name in shortcuts:
            event = QKeyEvent(
                QEvent.Type.KeyPress,
                Qt.Key.Key_unknown,
                Qt.KeyboardModifier.ControlModifier,
                character,
            )
            with patch.object(app, callback_name) as callback:
                QApplication.sendEvent(focus_widget, event)
                callback.assert_called_once()

        app.close()


if __name__ == "__main__":
    unittest.main()
