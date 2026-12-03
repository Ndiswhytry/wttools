import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication

from wt_sight_skin_tool.app import App
from wt_sight_skin_tool.models import Primitive
from wt_sight_skin_tool.sight_canvas import grid_step_for_scale


class SightCanvasTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt_app = QApplication.instance() or QApplication([])

    def test_grid_is_centered_on_canvas_crosshair(self):
        app = App()
        app.canvas.resize(400, 300)
        app.canvas_scale = 4.0
        app.offset_x = 25.0
        app.offset_y = -15.0
        app.show_canvas_grid = True
        app.show_canvas_crosshair = False
        app.doc.primitives = []
        image = QImage(400, 300, QImage.Format.Format_ARGB32_Premultiplied)
        painter = QPainter(image)
        app.paint_canvas(painter)
        painter.end()

        cx = 400 / 2 + app.offset_x
        cy = 300 / 2 + app.offset_y
        self.assertEqual(image.pixelColor(round(cx), round(cy)), QColor("#adb4be"))
        app.close()

    def test_grid_subdivides_as_canvas_zooms_in(self):
        self.assertEqual(grid_step_for_scale(7.0), 8.0)
        self.assertEqual(grid_step_for_scale(14.0), 4.0)
        self.assertEqual(grid_step_for_scale(28.0), 2.0)

    def test_hatch_renders_lines_without_polygon_outline(self):
        app = App()
        app.canvas.resize(400, 300)
        app.canvas_scale = 4.0
        app.show_canvas_grid = False
        app.show_canvas_crosshair = False
        app.doc.primitives = [
            Primitive("hatch", [(-20, -10), (20, -10), (20, 10), (-20, 10)], hatch_spacing=4.0)
        ]
        image = QImage(400, 300, QImage.Format.Format_ARGB32_Premultiplied)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        app.paint_canvas(painter)
        painter.end()

        outline_x, outline_y = app._screen((18, 10))
        hatch_x, hatch_y = app._screen((18, 8))
        self.assertEqual(image.pixelColor(round(outline_x), round(outline_y)), QColor(app.doc.canvas_background))
        self.assertNotEqual(image.pixelColor(round(hatch_x), round(hatch_y)), QColor(app.doc.canvas_background))
        app.close()

    def test_self_intersecting_pending_hatch_does_not_preview_fill(self):
        app = App()
        app.canvas.resize(400, 300)
        app.canvas_scale = 4.0
        app.show_canvas_grid = False
        app.show_canvas_crosshair = False
        app.tool = "hatch"
        app.pending_points = [(-10, -10), (10, -10), (-10, 10), (10, 10)]
        image = QImage(400, 300, QImage.Format.Format_ARGB32_Premultiplied)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        app.paint_canvas(painter)
        painter.end()

        x, y = app._screen((0, 4.75))
        self.assertEqual(image.pixelColor(round(x), round(y)), QColor(app.doc.canvas_background))
        app.close()

    def test_hatch_preview_draws_segment_to_cursor(self):
        app = App()
        app.canvas.resize(400, 300)
        app.canvas_scale = 4.0
        app.show_canvas_grid = False
        app.show_canvas_crosshair = False
        app.tool = "hatch"
        app.pending_points = [(-10, 0)]
        app._hatch_cursor_point = (10, 0)
        image = QImage(400, 300, QImage.Format.Format_ARGB32_Premultiplied)
        painter = QPainter(image)
        app.paint_canvas(painter)
        painter.end()

        x, y = app._screen((0, 0))
        self.assertEqual(image.pixelColor(round(x), round(y)), QColor("#16a34a"))
        app.close()


if __name__ == "__main__":
    unittest.main()
