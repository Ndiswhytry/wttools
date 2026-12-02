import unittest

from PIL import Image

from wt_sight_skin_tool.models import (
    Primitive,
    SightDocument,
    export_primitive_lines,
    generate_hatch_segments,
    import_sight_from_blk,
    polygon_has_self_intersections,
    split_freehand_to_lines,
)
from wt_sight_skin_tool.skin_editor import flood_fill


class ExportTests(unittest.TestCase):
    def test_export_line_wt_format(self):
        doc = SightDocument(primitives=[Primitive("line", [(0, 0), (10, -5)])])
        text = "\n".join(export_primitive_lines(doc))
        self.assertIn("drawLines{", text)
        self.assertIn("line:p4=0.000000,0.000000,0.078125,-0.069444;move:b=false;", text)
        self.assertIn("matchExpClass{", text)
        self.assertIn("exp_tank:b = yes", text)

    def test_export_quad_and_hatch(self):
        quad = Primitive("quad", [(0, 0), (10, 0), (10, 10), (0, 10)])
        hatch = Primitive("hatch", [(0, 0), (10, 0), (10, 10), (0, 10)], hatch_angle=0.0, hatch_spacing=2.0)
        doc = SightDocument(primitives=[quad, hatch])
        text = "\n".join(export_primitive_lines(doc))
        self.assertIn("drawQuads{", text)
        self.assertIn("tl:p2=0.000000,0.000000;", text)
        self.assertIn("tr:p2=0.078125,0.000000;", text)
        self.assertIn("drawLines{", text)

    def test_import_sight_preserves_ballistics(self):
        raw = """
        crosshairHorSize:p2 = 0, 0
        ballistics { range:r = 100 }
        drawLines {
          line { line:p4 = -10, 0, 10, 0; thousandth:b = yes; }
        }
        """
        doc, warnings = import_sight_from_blk(raw, name="test")
        self.assertEqual(len(warnings), 0)
        self.assertEqual(len(doc.primitives), 1)
        self.assertIn("ballistics", doc.preserved_blocks)
        exported = "\n".join(export_primitive_lines(doc))
        self.assertIn("ballistics", exported)
        self.assertIn("-0.010000,0.000000,0.010000,0.000000", exported)

    def test_import_and_export_preserves_normalized_game_coordinates(self):
        raw = """
        crosshairHorVertSize:p2 = 3, 2
        matchExpClass { exp_tank:b = yes }
        drawLines {
          line { line:p4 = -0.5, 0.25, 0.5, 0.25; move:b=false; }
          line { line:p4 = -500, 0, 500, 0; thousandth:b=yes; }
        }
        drawQuads {
          quad { tl:p2=0,0; tr:p2=0.5,0; br:p2=0.5,0.5; bl:p2=0,0.5; }
        }
        """
        doc, warnings = import_sight_from_blk(raw)
        self.assertEqual(warnings, [])
        self.assertEqual(doc.primitives[0].points, [(-64.0, 18.0), (64.0, 18.0)])
        self.assertEqual(doc.primitives[1].points, [(-64.0, 0.0), (64.0, 0.0)])
        self.assertEqual(doc.primitives[2].points, [(0.0, 0.0), (64.0, 0.0), (64.0, 36.0), (0.0, 36.0)])

        exported = "\n".join(export_primitive_lines(doc))
        self.assertIn("matchExpClass{", exported)
        self.assertIn("line:p4=-0.500000,0.250000,0.500000,0.250000;move:b=false;", exported)
        self.assertIn("tl:p2=0.000000,0.000000;tr:p2=0.500000,0.000000;", exported)
        self.assertNotIn("thousandth:b=yes", exported)

        round_trip, round_trip_warnings = import_sight_from_blk(exported)
        self.assertEqual(round_trip_warnings, [])
        self.assertEqual([item.points for item in round_trip.primitives], [item.points for item in doc.primitives])

    def test_flood_fill(self):
        img = Image.new("RGBA", (10, 10), (0, 0, 0, 255))
        flood_fill(img, 5, 5, (255, 0, 0, 255))
        self.assertEqual(img.getpixel((0, 0)), (255, 0, 0, 255))

    def test_hatch_polygon_generates_segments(self):
        segments = generate_hatch_segments(
            [(0, 0), (10, 0), (10, 10), (0, 10)],
            angle_deg=0.0,
            spacing=2.0,
        )
        self.assertGreater(len(segments), 0)

    def test_polygon_intersection_check_handles_open_and_closed_contours(self):
        simple_square = [(-10, -10), (10, -10), (10, 10), (-10, 10)]
        crossing_open = [(-10, -10), (10, 10), (-10, 10), (10, -10)]
        crossing_only_on_close = [(-10, -10), (10, -10), (-10, 10), (10, 10)]
        repeated_first_edge = [(0, 0), (0, 0)]

        self.assertFalse(polygon_has_self_intersections(simple_square))
        self.assertTrue(polygon_has_self_intersections(crossing_open, closed=False))
        self.assertTrue(polygon_has_self_intersections(repeated_first_edge, closed=False))
        self.assertFalse(polygon_has_self_intersections(crossing_only_on_close, closed=False))
        self.assertTrue(polygon_has_self_intersections(crossing_only_on_close))

    def test_freehand_split_creates_independent_lines(self):
        primitive = Primitive(
            "freehand",
            [(0, 0), (1, 1), (2, 1), (3, 0)],
            smooth_tolerance=2.0,
        )
        lines = split_freehand_to_lines(primitive)
        self.assertEqual(len(lines), 3)
        self.assertTrue(all(line.kind == "line" for line in lines))


if __name__ == "__main__":
    unittest.main()
