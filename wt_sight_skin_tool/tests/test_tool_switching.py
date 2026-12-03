import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QAction
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDoubleSpinBox, QMessageBox, QPushButton

from wt_sight_skin_tool.app import App
from wt_sight_skin_tool.models import Primitive, Reference, split_freehand_to_lines
from wt_sight_skin_tool.sight_ui import InvertedDoubleSpinBox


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

    def test_sight_blk_import_controls_are_removed(self):
        app = App()
        action_labels = [action.text() for action in app.findChildren(QAction)]
        button_labels = [button.text() for button in app.findChildren(QPushButton)]

        self.assertNotIn("Импорт .blk...", action_labels)
        self.assertNotIn("Импорт .blk...", button_labels)
        self.assertIn("Экспорт .blk...", action_labels)
        self.assertIn("Экспорт .blk...", button_labels)
        app.close()

    def test_reference_spin_buttons_are_inverted(self):
        app = App()
        reference_controls = app.options.findChildren(QDoubleSpinBox)
        self.assertEqual(len(reference_controls), 5)
        self.assertTrue(all(isinstance(control, InvertedDoubleSpinBox) for control in reference_controls))
        scale_control = reference_controls[0]
        scale_control.stepBy(1)
        self.assertEqual(scale_control.value(), 0.9)
        scale_control.stepBy(-1)
        self.assertEqual(scale_control.value(), 1.0)
        app.close()

    def test_reflection_buttons_transform_all_objects_across_crosshair(self):
        app = App()
        line = Primitive("line", [(-10, 8), (-6, 4)])
        curve = Primitive("freehand", [(3, -2), (7, -5)])
        app.doc.primitives = [line, curve]
        app._snapshot()
        app.set_tool("select")
        buttons = {button.text(): button for button in app.options.findChildren(QPushButton)}
        self.assertIn("Инверсия ↔", buttons)
        self.assertIn("Инверсия ↕", buttons)

        buttons["Инверсия ↔"].click()
        self.assertEqual(line.points, [(10, 8), (6, 4)])
        self.assertEqual(curve.points, [(-3, -2), (-7, -5)])

        buttons["Инверсия ↕"].click()
        self.assertEqual(line.points, [(10, -8), (6, -4)])
        self.assertEqual(curve.points, [(-3, 2), (-7, 5)])
        app.undo()
        self.assertEqual(app.doc.primitives[0].points, [(10, 8), (6, 4)])
        app.close()

    def test_zone_moves_are_bidirectional_and_preserve_shape(self):
        app = App()
        zone_a = Primitive("line", [(-12, 10), (-8, 8)])
        zone_b = Primitive("line", [(8, 10), (12, 8)])
        zone_c = Primitive("line", [(-12, -10), (-8, -8)])
        zone_d = Primitive("line", [(8, -10), (12, -8)])
        app.doc.primitives = [zone_a, zone_b, zone_c, zone_d]
        original_points = [list(primitive.points) for primitive in app.doc.primitives]
        app.set_tool("select")
        buttons = {button.text(): button for button in app.options.findChildren(QPushButton)}
        self.assertTrue({"A ↔ B", "C ↔ D", "A ↔ C", "B ↔ D"}.issubset(buttons))

        buttons["A ↔ B"].click()
        self.assertEqual(zone_a.points, [(8, 10), (12, 8)])
        self.assertEqual(zone_b.points, [(-12, 10), (-8, 8)])
        self.assertEqual(zone_c.points, [(-12, -10), (-8, -8)])
        self.assertEqual(zone_d.points, [(8, -10), (12, -8)])
        buttons["A ↔ B"].click()
        self.assertEqual([item.points for item in app.doc.primitives], original_points)

        buttons["C ↔ D"].click()
        self.assertEqual(zone_c.points, [(8, -10), (12, -8)])
        self.assertEqual(zone_d.points, [(-12, -10), (-8, -8)])
        buttons["C ↔ D"].click()
        self.assertEqual([item.points for item in app.doc.primitives], original_points)

        buttons["A ↔ C"].click()
        self.assertEqual(zone_a.points, [(-12, -8), (-8, -10)])
        self.assertEqual(zone_c.points, [(-12, 8), (-8, 10)])
        buttons["A ↔ C"].click()
        self.assertEqual([item.points for item in app.doc.primitives], original_points)

        buttons["B ↔ D"].click()
        self.assertEqual(zone_b.points, [(8, -8), (12, -10)])
        self.assertEqual(zone_d.points, [(8, 8), (12, 10)])
        buttons["B ↔ D"].click()
        self.assertEqual([item.points for item in app.doc.primitives], original_points)
        app.close()

    def test_zone_move_mirrors_group_centers_without_changing_line_slope(self):
        app = App()
        first = Primitive("line", [(-20, -10), (-18, -8)])
        second = Primitive("line", [(-5, -10), (-3, -8)])
        app.doc.primitives = [first, second]
        app.set_tool("select")
        buttons = {button.text(): button for button in app.options.findChildren(QPushButton)}

        buttons["C ↔ D"].click()

        self.assertEqual(first.points, [(3, -10), (5, -8)])
        self.assertEqual(second.points, [(18, -10), (20, -8)])
        self.assertEqual(
            (first.points[1][0] - first.points[0][0], first.points[1][1] - first.points[0][1]),
            (2, 2),
        )
        app.close()

    def test_zone_move_keeps_freehand_stroke_together(self):
        app = App()
        app.set_tool("freehand")
        for point in [(-12, 10), (-11, 9), (-10, 8)]:
            event = PointerEvent(app, point)
            if app.drawing is None:
                app.canvas_left_down(event)
            else:
                app.canvas_motion(event)
        app.canvas_left_up(PointerEvent(app, (-10, 8)))

        self.assertEqual(len(app.doc.primitives), 1)
        stroke = app.doc.primitives[0]
        self.assertEqual(stroke.kind, "freehand")
        self.assertEqual(stroke.points, [(-12, 10), (-11, 9), (-10, 8)])

        app._move_objects_between_zones((-1, 1), (1, 1))

        self.assertEqual(len(app.doc.primitives), 1)
        self.assertEqual(stroke.points, [(10, 10), (11, 9), (12, 8)])
        app.close()

    def test_zone_move_keeps_legacy_connected_line_segments_together(self):
        app = App()
        stroke_points = [(-12, 10), (-1, 1), (1, 1), (10, 10)]
        app.doc.primitives = split_freehand_to_lines(Primitive("freehand", stroke_points))
        app.set_tool("select")
        buttons = {button.text(): button for button in app.options.findChildren(QPushButton)}

        buttons["A ↔ B"].click()

        moved_points = [(x + 2, y) for x, y in stroke_points]
        self.assertEqual(
            [segment.points for segment in app.doc.primitives],
            [[moved_points[index], moved_points[index + 1]] for index in range(len(moved_points) - 1)],
        )
        self.assertEqual(
            [first.points[-1] for first in app.doc.primitives[:-1]],
            [second.points[0] for second in app.doc.primitives[1:]],
        )
        app.close()

    def test_zone_move_keeps_t_junction_line_shapes_together(self):
        app = App()
        glyph_a = [
            Primitive("line", [(-20, -30), (-10, -10)]),
            Primitive("line", [(-10, -10), (0, -30)]),
            Primitive("line", [(-15, -20), (-5, -20)]),
        ]
        glyph_b = [
            Primitive("line", [(20, -30), (20, -10)]),
            Primitive("line", [(20, -30), (30, -30)]),
            Primitive("line", [(20, -20), (30, -20)]),
            Primitive("line", [(20, -10), (30, -10)]),
        ]
        app.doc.primitives = [*glyph_a, *glyph_b]
        self.assertEqual(sorted(len(group) for group in app._connected_line_groups()), [3, 4])
        app.set_tool("select")
        buttons = {button.text(): button for button in app.options.findChildren(QPushButton)}

        buttons["C ↔ D"].click()

        self.assertEqual(
            [primitive.points for primitive in glyph_a],
            [[(0, -30), (10, -10)], [(10, -10), (20, -30)], [(5, -20), (15, -20)]],
        )
        self.assertEqual(
            [primitive.points for primitive in glyph_b],
            [[(-30, -30), (-30, -10)], [(-30, -30), (-20, -30)], [(-30, -20), (-20, -20)], [(-30, -10), (-20, -10)]],
        )
        app.close()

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
