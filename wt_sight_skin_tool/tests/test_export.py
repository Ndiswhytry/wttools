import unittest

from PIL import Image

from wt_sight_skin_tool.models import (
    Primitive,
    SightDocument,
    export_primitive_lines,
    generate_hatch_segments,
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
