import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from wt_sight_skin_tool.app import App
from wt_sight_skin_tool.models import Primitive, Reference


class PointerEvent:
    def __init__(self, app: App, point: tuple[float, float]):
        self._position = QPointF(*app._screen(point))

    def position(self) -> QPointF:
        return self._position

    def modifiers(self) -> Qt.KeyboardModifier:
        return Qt.KeyboardModifier.NoModifier


class ToolSwitchingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt_app = QApplication.instance() or QApplication([])

    def test_switching_from_line_or_freehand_discards_preview(self):
        for drawing_tool in ("line", "freehand"):
            with self.subTest(drawing_tool=drawing_tool):
                app = App()
                app.set_tool(drawing_tool)
                app.canvas_left_down(PointerEvent(app, (-5, 0)))
                app.canvas_motion(PointerEvent(app, (5, 5)))
                self.assertIsNotNone(app.drawing)
                self.assertEqual(len(app.doc.primitives), 1)

                app.set_tool("hatch")
                app.canvas_motion(PointerEvent(app, (10, 10)))
                app.canvas_left_up(PointerEvent(app, (10, 10)))

                self.assertIsNone(app.drawing)
                self.assertEqual(app.doc.primitives, [])
                self.assertEqual(app.pending_points, [])
                app.close()

    def test_switching_from_quad_or_hatch_clears_partial_points(self):
        for drawing_tool in ("quad", "hatch"):
            with self.subTest(drawing_tool=drawing_tool):
                app = App()
                app.set_tool(drawing_tool)
                app.canvas_left_down(PointerEvent(app, (-5, 0)))
                app.canvas_left_down(PointerEvent(app, (5, 5)))
                self.assertEqual(len(app.pending_points), 2)

                app.set_tool("line")
                app.canvas_left_up(PointerEvent(app, (10, 10)))
                self.assertEqual(app.pending_points, [])
                self.assertIsNone(app.drawing)
                self.assertEqual(app.doc.primitives, [])
                app.close()

    def test_switching_from_reference_drag_stops_further_movement(self):
        app = App()
        app.doc.reference = Reference()
        app.canvas_left_down(PointerEvent(app, (0, 0)))
        app.canvas_motion(PointerEvent(app, (5, 0)))
        moved_x = app.doc.reference.x
        self.assertTrue(app._dragging_ref)

        app.set_tool("line")
        app.canvas_motion(PointerEvent(app, (10, 0)))
        app.canvas_left_up(PointerEvent(app, (10, 0)))

        self.assertFalse(app._dragging_ref)
        self.assertIsNone(app._drag_last)
        self.assertEqual(app.doc.reference.x, moved_x)
        app.close()

    def test_switching_from_selection_drag_finishes_move_without_continuing(self):
        app = App()
        primitive = Primitive("line", [(-5, 0), (5, 0)])
        app.doc.primitives.append(primitive)
        app.set_tool("select")
        app.canvas_left_down(PointerEvent(app, (0, 0)))
        app.canvas_motion(PointerEvent(app, (2, 2)))
        moved_points = list(primitive.points)

        app.set_tool("freehand")
        app.canvas_motion(PointerEvent(app, (10, 10)))
        app.canvas_left_up(PointerEvent(app, (10, 10)))

        self.assertEqual(primitive.points, moved_points)
        self.assertIsNone(app._drag_last)
        self.assertIsNone(app.drawing)
        self.assertEqual(len(app.history), 2)
        app.close()

    def test_reselecting_active_tool_preserves_partial_shape(self):
        app = App()
        app.set_tool("quad")
        app.canvas_left_down(PointerEvent(app, (0, 0)))
        partial_points = list(app.pending_points)

        app.set_tool("quad")

        self.assertEqual(app.pending_points, partial_points)
        self.assertTrue(app.tool_buttons["quad"].isChecked())
        app.close()

    def test_enter_finishes_hatch_contour(self):
        points = [(-5, 0), (5, 0), (0, 5)]
        for key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            with self.subTest(key=key):
                app = App()
                app.set_tool("hatch")
                app.pending_points = list(points)
                app.show()
                app.canvas.setFocus()
                self.qt_app.processEvents()

                QTest.keyClick(app.canvas, key)

                self.assertEqual(len(app.doc.primitives), 1)
                self.assertEqual(app.doc.primitives[0].kind, "hatch")
                self.assertEqual(app.doc.primitives[0].points, points)
                self.assertEqual(app.pending_points, [])
                app.close()

    def test_enter_keeps_incomplete_hatch_contour(self):
        app = App()
        app.set_tool("hatch")
        app.pending_points = [(-5, 0), (5, 0)]
        app.show()
        app.canvas.setFocus()
        self.qt_app.processEvents()

        with patch.object(QMessageBox, "warning") as warning:
            QTest.keyClick(app.canvas, Qt.Key.Key_Return)

        warning.assert_called_once()
        self.assertEqual(len(app.doc.primitives), 0)
        self.assertEqual(len(app.pending_points), 2)
        app.close()

    def test_quad_rejects_a_vertex_that_would_make_edges_cross(self):
        app = App()
        app.set_tool("quad")
        for point in ((-10, -10), (10, -10), (-10, 10)):
            app.canvas_left_down(PointerEvent(app, point))

        app.canvas_left_down(PointerEvent(app, (10, 10)))

        self.assertEqual(len(app.pending_points), 3)
        self.assertEqual(app.doc.primitives, [])
        self.assertIn("не добавлена", app.statusBar().currentMessage())

        app.canvas_left_down(PointerEvent(app, (-5, 0)))
        self.assertEqual(len(app.pending_points), 0)
        self.assertEqual(len(app.doc.primitives), 1)
        self.assertEqual(app.doc.primitives[0].kind, "quad")
        app.close()

    def test_hatch_rejects_crossing_edges_and_prevents_crossing_closure(self):
        app = App()
        app.set_tool("hatch")
        for point in ((-10, -10), (10, 10), (-10, 10)):
            app.canvas_left_down(PointerEvent(app, point))

        app.canvas_left_down(PointerEvent(app, (10, -10)))
        self.assertEqual(len(app.pending_points), 3)

        app.pending_points = [(-10, -10), (10, -10), (-10, 10), (10, 10)]
        app.commit_hatch()
        self.assertEqual(app.doc.primitives, [])
        self.assertEqual(len(app.pending_points), 4)
        self.assertIn("пересекается", app.statusBar().currentMessage())
        app.close()

    def test_hatch_cursor_previews_and_snaps_to_existing_vertices(self):
        app = App()
        app.doc.primitives = [Primitive("line", [(0, 0), (10, 0)])]
        app.set_tool("hatch")
        app.pending_points = [(-5, -5)]

        app.canvas_hover(PointerEvent(app, (0.2, 0.2)))
        self.assertEqual(app._hatch_cursor_point, (0, 0))
        self.assertEqual(app._snap_marker, ((0, 0), "vertex"))

        app.canvas_hover(PointerEvent(app, (5, 0)))
        self.assertEqual(app._hatch_cursor_point, (5, 0))
        self.assertIsNone(app._snap_marker)

        app.canvas_left_down(PointerEvent(app, (0.2, 0.2)))
        self.assertEqual(app.pending_points[-1], (0, 0))
        self.assertIsNone(app._hatch_cursor_point)
        app.close()


if __name__ == "__main__":
    unittest.main()
