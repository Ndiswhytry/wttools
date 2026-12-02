import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QCheckBox, QDialog, QFileDialog, QLineEdit, QMessageBox, QPushButton

from wt_sight_skin_tool.app import App


class SettingsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt_app = QApplication.instance() or QApplication([])

    def test_settings_are_saved_and_loaded(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            settings_path = Path(temp_dir) / "settings.json"
            app = App()
            app.settings_path = settings_path
            app.doc.canvas_background = "#123456"
            app.show_canvas_grid = False
            app.show_canvas_crosshair = False
            app.show_canvas_hints = False
            app.save_reference_in_project = False
            app.wt_game_path = str(Path(temp_dir))
            app.wt_user_sights_path = str(Path(temp_dir) / "sights")
            app.wt_user_skins_path = str(Path(temp_dir) / "skins")
            app._save_settings()

            restored = App()
            restored.settings_path = settings_path
            restored._load_settings()

            self.assertEqual(restored.doc.canvas_background, "#123456")
            self.assertFalse(restored.show_canvas_grid)
            self.assertFalse(restored.show_canvas_crosshair)
            self.assertFalse(restored.show_canvas_hints)
            self.assertFalse(restored.save_reference_in_project)
            self.assertEqual(restored.wt_game_path, app.wt_game_path)
            self.assertEqual(restored.wt_user_sights_path, app.wt_user_sights_path)
            self.assertEqual(restored.wt_user_skins_path, app.wt_user_skins_path)
            app.close()
            restored.close()

    def test_user_skins_path_is_used_for_texture_dialogs(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            app = App()
            app.wt_user_skins_path = temp_dir
            frame = app.skin_frame

            with patch.object(QFileDialog, "getExistingDirectory", return_value="") as choose_folder:
                frame.import_skin_folder()
            self.assertEqual(choose_folder.call_args.args[2], temp_dir)

            with patch.object(QFileDialog, "getOpenFileName", return_value=("", "")) as choose_texture:
                frame.import_single_texture()
            self.assertEqual(choose_texture.call_args.args[2], temp_dir)

            frame.textures["texture.png"] = Image.new("RGBA", (1, 1))
            with patch.object(QFileDialog, "getExistingDirectory", return_value="") as export_folder:
                self.assertIsNone(frame.export_skin())
            self.assertEqual(export_folder.call_args.args[2], temp_dir)
            app.close()

    def test_tool_panel_scrollbar_appears_only_when_panel_overflows(self):
        app = App()
        app.resize(980, 600)
        app.show()
        self.qt_app.processEvents()
        self.assertGreater(app.tool_scroll_area.verticalScrollBar().maximum(), 0)

        app.resize(1280, 800)
        self.qt_app.processEvents()
        self.assertEqual(app.tool_scroll_area.verticalScrollBar().maximum(), 0)
        app.close()

    def test_settings_dialog_applies_and_persists_values(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            app = App()
            app.settings_path = Path(temp_dir) / "settings.json"
            sight_dir = Path(temp_dir) / "UserSights"
            skin_dir = Path(temp_dir) / "UserSkins"
            sight_dir.mkdir()
            skin_dir.mkdir()

            def apply_dialog_values():
                dialog = app.findChild(QDialog)
                checkboxes = dialog.findChildren(QCheckBox)
                for checkbox in checkboxes:
                    checkbox.setChecked(False)
                edits = dialog.findChildren(QLineEdit)
                edits[0].setText("#abcdef")
                edits[1].setText(temp_dir)
                edits[2].setText(temp_dir)
                edits[3].setText(str(skin_dir))
                apply = next(button for button in dialog.findChildren(QPushButton) if button.text() == "Применить")
                with patch.object(QMessageBox, "warning") as warning:
                    apply.click()
                    warning.assert_called_once()
                    self.assertTrue(dialog.isVisible())
                edits[2].setText(str(sight_dir))
                apply.click()

            QTimer.singleShot(0, apply_dialog_values)
            app._show_settings_info()

            self.assertEqual(app.doc.canvas_background, "#abcdef")
            self.assertFalse(app.show_canvas_grid)
            self.assertFalse(app.show_canvas_crosshair)
            self.assertFalse(app.show_canvas_hints)
            self.assertFalse(app.save_reference_in_project)
            self.assertEqual(app.wt_game_path, temp_dir)
            self.assertEqual(app.wt_user_sights_path, str(sight_dir))
            self.assertEqual(app.wt_user_skins_path, str(skin_dir))
            self.assertTrue(app.bottom_bar.isHidden())
            self.assertTrue(app.settings_path.is_file())
            app.close()


if __name__ == "__main__":
    unittest.main()
