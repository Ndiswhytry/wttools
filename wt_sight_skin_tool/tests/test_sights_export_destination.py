import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from wt_sight_skin_tool.app import App
from wt_sight_skin_tool.models import Primitive


class SightExportDestinationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt_app = QApplication.instance() or QApplication([])

    def test_export_uses_configured_usersights_folder(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            sights_dir = Path(temp_dir) / "UserSights"
            sights_dir.mkdir()
            app = App()
            app.wt_user_sights_path = str(sights_dir)
            app.doc.name = "My Sight"
            app.doc.primitives.append(Primitive("line", [(0, 0), (10, 5)]))
            output_path = sights_dir / "My Sight.blk"

            with (
                patch.object(QFileDialog, "getSaveFileName", return_value=(str(output_path), "")) as save_dialog,
                patch.object(QMessageBox, "information"),
            ):
                exported = app.export_blk()

            self.assertEqual(exported, str(output_path))
            self.assertTrue(output_path.is_file())
            self.assertIn("drawLines{", output_path.read_text(encoding="utf-8"))
            self.assertEqual(Path(save_dialog.call_args.args[2]), output_path)
            app.close()

    def test_export_allows_configured_usersights_subfolder(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            sights_dir = Path(temp_dir) / "UserSights"
            export_dir = sights_dir / "all_tanks"
            export_dir.mkdir(parents=True)
            app = App()
            app.wt_user_sights_path = str(export_dir)
            app.doc.name = "My Sight"
            app.doc.primitives.append(Primitive("line", [(0, 0), (10, 5)]))
            output_path = export_dir / "My Sight.blk"

            with (
                patch.object(QFileDialog, "getSaveFileName", return_value=(str(output_path), "")) as save_dialog,
                patch.object(QMessageBox, "information"),
            ):
                exported = app.export_blk()

            self.assertEqual(exported, str(output_path))
            self.assertTrue(output_path.is_file())
            self.assertEqual(Path(save_dialog.call_args.args[2]), output_path)
            app.close()

    def test_export_rejects_path_outside_usersights_tree(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            sights_dir = Path(temp_dir) / "UserSights"
            sights_dir.mkdir()
            outside_path = Path(temp_dir) / "My Sight.blk"
            app = App()
            app.wt_user_sights_path = str(sights_dir)
            app.doc.primitives.append(Primitive("line", [(0, 0), (10, 5)]))

            with (
                patch.object(QFileDialog, "getSaveFileName", return_value=(str(outside_path), "")),
                patch.object(QMessageBox, "warning") as warning,
            ):
                exported = app.export_blk()

            self.assertIsNone(exported)
            self.assertFalse(outside_path.exists())
            warning.assert_called_once()
            app.close()

    def test_first_export_asks_for_usersights_and_remembers_it(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            sights_dir = Path(temp_dir) / "UserSights"
            sights_dir.mkdir()
            app = App()
            app.wt_user_sights_path = ""
            app.wt_game_path = ""
            app.doc.primitives.append(Primitive("line", [(0, 0), (10, 5)]))
            output_path = sights_dir / "Untitled.blk"

            with (
                patch.object(QFileDialog, "getExistingDirectory", return_value=str(sights_dir)),
                patch.object(QFileDialog, "getSaveFileName", return_value=(str(output_path), "")),
                patch.object(QMessageBox, "information"),
                patch.object(app, "_save_settings") as save_settings,
            ):
                exported = app.export_blk()

            self.assertEqual(exported, str(output_path))
            self.assertEqual(app.wt_user_sights_path, str(sights_dir))
            save_settings.assert_called_once_with()
            app.close()


if __name__ == "__main__":
    unittest.main()
