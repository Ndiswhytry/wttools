import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication

from wt_sight_skin_tool.app import App
from wt_sight_skin_tool.models import Primitive


class SightCanvasTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt_app = QApplication.instance() or QApplication([])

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
