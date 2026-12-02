from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Literal

try:
    from .dagor import Block, blocks_to_text, parse_blk, parse_floats
except ImportError:
    from dagor import Block, blocks_to_text, parse_blk, parse_floats


Point = tuple[float, float]
MIN_FREEHAND_TOLERANCE = 0.05
WT_SIGHT_WIDTH = 128.0
WT_SIGHT_HEIGHT = 72.0
GEOMETRY_EPSILON = 1e-9

DEFAULT_WT_HEADER = """\
crosshairHorVertSize:p2 = 3, 2
rangefinderProgressBarColor1:c = 0, 255, 0, 64
rangefinderProgressBarColor2:c = 255, 255, 255, 64
rangefinderTextScale:r = 0.7
rangefinderUseThousandth:b = no
rangefinderVerticalOffset:r = 0.1
rangefinderHorizontalOffset:r = 5
detectAllyTextScale:r = 0.7
detectAllyOffset:p2 = 4, 0.05
fontSizeMult:r = 1
lineSizeMult:r = 1
drawCentralLineVert:b = no
drawCentralLineHorz:b = no
drawSightMask:b = no
useSmoothEdge:b = no
crosshairColor:c = 0, 0, 0, 0
crosshairLightColor:c = 0, 0, 0, 0
crosshairDistHorSizeMain:p2 = 0.03, 0.02
crosshairDistHorSizeAdditional:p2 = 0.005, 0.003
distanceCorrectionPos:p2 = -0.26, -0.05
drawDistanceCorrection:b = no

crosshair_distances{
}

crosshair_hor_ranges{
}

matchExpClass{
  exp_tank:b = yes
  exp_heavy_tank:b = yes
  exp_tank_destroyer:b = yes
  exp_SPAA:b = yes
}"""


@dataclass
class Primitive:
    kind: Literal["line", "freehand", "quad", "hatch"]
    points: list[Point]
    width: float = 1.0
    color: str = "#00ff88"
    visible: bool = True
    filled: bool = False
    hatch_angle: float = 45.0
    hatch_spacing: float = 2.0
    smooth_tolerance: float = 0.25


@dataclass
class Reference:
    path: str = ""
    x: float = 0.0
    y: float = 0.0
    scale: float = 1.0
    rotation: float = 0.0
    alpha: float = 0.5
    visible: bool = True
    locked: bool = False


@dataclass
class SightDocument:
    name: str = "Untitled"
    primitives: list[Primitive] = field(default_factory=list)
    reference: Reference | None = None
    canvas_background: str = "#20242b"
    preserved_blocks: str = ""


def _orientation(a: Point, b: Point, c: Point) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _point_on_segment(point: Point, start: Point, end: Point) -> bool:
    return (
        min(start[0], end[0]) - GEOMETRY_EPSILON <= point[0] <= max(start[0], end[0]) + GEOMETRY_EPSILON
        and min(start[1], end[1]) - GEOMETRY_EPSILON <= point[1] <= max(start[1], end[1]) + GEOMETRY_EPSILON
    )


def _segments_intersect(a: Point, b: Point, c: Point, d: Point) -> bool:
    orientations = (_orientation(a, b, c), _orientation(a, b, d), _orientation(c, d, a), _orientation(c, d, b))
    o1, o2, o3, o4 = orientations
    if (
        ((o1 > GEOMETRY_EPSILON and o2 < -GEOMETRY_EPSILON) or (o1 < -GEOMETRY_EPSILON and o2 > GEOMETRY_EPSILON))
        and ((o3 > GEOMETRY_EPSILON and o4 < -GEOMETRY_EPSILON) or (o3 < -GEOMETRY_EPSILON and o4 > GEOMETRY_EPSILON))
    ):
        return True
    return (
        (abs(o1) <= GEOMETRY_EPSILON and _point_on_segment(c, a, b))
        or (abs(o2) <= GEOMETRY_EPSILON and _point_on_segment(d, a, b))
        or (abs(o3) <= GEOMETRY_EPSILON and _point_on_segment(a, c, d))
        or (abs(o4) <= GEOMETRY_EPSILON and _point_on_segment(b, c, d))
    )


def _adjacent_edges_overlap(first: tuple[Point, Point], second: tuple[Point, Point]) -> bool:
    shared = next(
        (point for point in first if point == second[0] or point == second[1]),
        None,
    )
    if shared is None:
        return False
    first_other = first[1] if first[0] == shared else first[0]
    second_other = second[1] if second[0] == shared else second[0]
    first_vector = (first_other[0] - shared[0], first_other[1] - shared[1])
    second_vector = (second_other[0] - shared[0], second_other[1] - shared[1])
    cross = first_vector[0] * second_vector[1] - first_vector[1] * second_vector[0]
    dot = first_vector[0] * second_vector[0] + first_vector[1] * second_vector[1]
    return abs(cross) <= GEOMETRY_EPSILON and dot > GEOMETRY_EPSILON


def polygon_has_self_intersections(points: list[Point], closed: bool = True) -> bool:
    if len(points) < 2:
        return False
    edge_count = len(points) if closed else len(points) - 1
    if edge_count == 0:
        return False
    edges = [(points[index], points[(index + 1) % len(points)]) for index in range(edge_count)]
    if any(math.hypot(end[0] - start[0], end[1] - start[1]) <= GEOMETRY_EPSILON for start, end in edges):
        return True
    for first_index, first_edge in enumerate(edges):
        for second_index in range(first_index + 1, edge_count):
            second_edge = edges[second_index]
            adjacent = (
                second_index == first_index + 1
                or (closed and first_index == 0 and second_index == edge_count - 1)
            )
            if adjacent:
                if _adjacent_edges_overlap(first_edge, second_edge):
                    return True
            elif _segments_intersect(*first_edge, *second_edge):
                return True
    return False


def _perp_distance(pt: Point, start: Point, end: Point) -> float:
    dx = end[0] - start[0]
    dy = end[1] - start[1]
    if dx == 0 and dy == 0:
        return math.hypot(pt[0] - start[0], pt[1] - start[1])
    return abs(dy * pt[0] - dx * pt[1] + end[0] * start[1] - end[1] * start[0]) / math.hypot(dx, dy)


def simplify_points(points: list[Point], tolerance: float) -> list[Point]:
    """Ramer-Douglas-Peucker polyline simplification."""
    if len(points) <= 2 or tolerance <= 0:
        return list(points)
    max_dist = 0.0
    index = 0
    for i in range(1, len(points) - 1):
        dist = _perp_distance(points[i], points[0], points[-1])
        if dist > max_dist:
            max_dist = dist
            index = i
    if max_dist > tolerance:
        left = simplify_points(points[: index + 1], tolerance)
        right = simplify_points(points[index:], tolerance)
        return left[:-1] + right
    return [points[0], points[-1]]


def split_freehand_to_lines(primitive: Primitive) -> list[Primitive]:
    """Split one continuous freehand stroke into independent line objects."""
    if len(primitive.points) < 2:
        return []
    points = primitive.points
    return [
        Primitive(
            kind="line",
            points=[points[index], points[index + 1]],
            width=primitive.width,
            color=primitive.color,
            visible=primitive.visible,
            smooth_tolerance=primitive.smooth_tolerance,
        )
        for index in range(len(points) - 1)
    ]


def generate_hatch_segments(points: list[Point], angle_deg: float, spacing: float) -> list[tuple[Point, Point]]:
    """Generate scanline hatch segments inside a closed polygon."""
    if len(points) < 3 or spacing <= 0:
        return []
    rad = math.radians(angle_deg)
    cos_a = math.cos(rad)
    sin_a = math.sin(rad)

    def rot(p: Point) -> Point:
        return (p[0] * cos_a + p[1] * sin_a, -p[0] * sin_a + p[1] * cos_a)

    def unrot(p: Point) -> Point:
        return (p[0] * cos_a - p[1] * sin_a, p[0] * sin_a + p[1] * cos_a)

    r_pts = [rot(p) for p in points]
    ys = [p[1] for p in r_pts]
    min_y, max_y = min(ys), max(ys)

    segments: list[tuple[Point, Point]] = []
    y = min_y + spacing * 0.5
    n = len(r_pts)
    while y < max_y:
        intersections: list[float] = []
        for i in range(n):
            p1 = r_pts[i]
            p2 = r_pts[(i + 1) % n]
            if (p1[1] <= y < p2[1]) or (p2[1] <= y < p1[1]):
                t = (y - p1[1]) / (p2[1] - p1[1])
                intersections.append(p1[0] + t * (p2[0] - p1[0]))
        intersections.sort()
        for i in range(0, len(intersections) - 1, 2):
            x1, x2 = intersections[i], intersections[i + 1]
            if abs(x2 - x1) > 1e-4:
                segments.append((unrot((x1, y)), unrot((x2, y))))
        y += spacing
    return segments


def _to_wt_point(point: Point) -> Point:
    return (point[0] / WT_SIGHT_WIDTH, point[1] / WT_SIGHT_HEIGHT)


def export_primitive_lines(doc: SightDocument) -> list[str]:
    """Export SightDocument to valid War Thunder Dagor Engine .blk lines."""
    out: list[str] = []
    if doc.preserved_blocks.strip():
        out.append(doc.preserved_blocks.rstrip())
    else:
        out.append(DEFAULT_WT_HEADER)

    draw_lines: list[str] = []
    draw_quads: list[str] = []

    for item in doc.primitives:
        if not item.visible or len(item.points) < 2:
            continue
        if item.kind == "line":
            x1, y1 = _to_wt_point(item.points[0])
            x2, y2 = _to_wt_point(item.points[-1])
            draw_lines.append(
                f"  line {{line:p4={x1:.6f},{y1:.6f},{x2:.6f},{y2:.6f};"
                "move:b=false;}"
            )
        elif item.kind == "freehand":
            pts = simplify_points(item.points, item.smooth_tolerance)
            for i in range(len(pts) - 1):
                x1, y1 = _to_wt_point(pts[i])
                x2, y2 = _to_wt_point(pts[i + 1])
                draw_lines.append(
                    f"  line {{line:p4={x1:.6f},{y1:.6f},{x2:.6f},{y2:.6f};"
                    "move:b=false;}"
                )
        elif item.kind == "quad":
            pts = item.points
            if len(pts) >= 4:
                tl, tr, br, bl = pts[0], pts[1], pts[2], pts[3]
            else:
                x1, y1 = pts[0]
                x2, y2 = pts[-1]
                tl, tr, br, bl = (x1, y1), (x2, y1), (x2, y2), (x1, y2)
            tl, tr, br, bl = (_to_wt_point(point) for point in (tl, tr, br, bl))
            draw_quads.append(
                "  quad {"
                f"tl:p2={tl[0]:.6f},{tl[1]:.6f};"
                f"tr:p2={tr[0]:.6f},{tr[1]:.6f};"
                f"br:p2={br[0]:.6f},{br[1]:.6f};"
                f"bl:p2={bl[0]:.6f},{bl[1]:.6f};"
                "}"
            )
        elif item.kind == "hatch" and len(item.points) >= 3:
            for p1, p2 in generate_hatch_segments(item.points, item.hatch_angle, item.hatch_spacing):
                x1, y1 = _to_wt_point(p1)
                x2, y2 = _to_wt_point(p2)
                draw_lines.append(
                    f"  line {{line:p4={x1:.6f},{y1:.6f},{x2:.6f},{y2:.6f};"
                    "move:b=false;}"
                )

    out.append("drawLines{")
    out.extend(draw_lines)
    out.append("}")
    out.append("drawQuads{")
    out.extend(draw_quads)
    out.append("}")

    return out


def import_sight_from_blk(text: str, name: str = "Imported") -> tuple[SightDocument, list[str]]:
    """Parse a War Thunder sight .blk into SightDocument, preserving non-graphic blocks."""
    blocks = parse_blk(text)
    primitives: list[Primitive] = []
    preserved: list[Block] = []
    warnings: list[str] = []

    for block in blocks:
        if block.name == "drawLines":
            for child in block.children:
                if child.name == "line":
                    coords = parse_floats(child.get("line:p4") or child.get("line"))
                    if len(coords) >= 4:
                        scale = 0.001 if child.get("thousandth:b").casefold() in {"yes", "true"} else 1.0
                        primitives.append(
                            Primitive(
                                kind="line",
                                points=[
                                    (coords[0] * scale * WT_SIGHT_WIDTH, coords[1] * scale * WT_SIGHT_HEIGHT),
                                    (coords[2] * scale * WT_SIGHT_WIDTH, coords[3] * scale * WT_SIGHT_HEIGHT),
                                ],
                            )
                        )
                    else:
                        warnings.append("Пропущен некорректный блок line в drawLines.")
                else:
                    warnings.append(f"Нераспознанный элемент '{child.name}' в drawLines.")
        elif block.name == "drawQuads":
            for child in block.children:
                if child.name == "quad":
                    tl = parse_floats(child.get("tl:p2") or child.get("tl"))
                    tr = parse_floats(child.get("tr:p2") or child.get("tr"))
                    br = parse_floats(child.get("br:p2") or child.get("br"))
                    bl = parse_floats(child.get("bl:p2") or child.get("bl"))
                    if all(len(p) >= 2 for p in (tl, tr, br, bl)):
                        scale = 0.001 if child.get("thousandth:b").casefold() in {"yes", "true"} else 1.0
                        primitives.append(
                            Primitive(
                                kind="quad",
                                points=[
                                    (tl[0] * scale * WT_SIGHT_WIDTH, tl[1] * scale * WT_SIGHT_HEIGHT),
                                    (tr[0] * scale * WT_SIGHT_WIDTH, tr[1] * scale * WT_SIGHT_HEIGHT),
                                    (br[0] * scale * WT_SIGHT_WIDTH, br[1] * scale * WT_SIGHT_HEIGHT),
                                    (bl[0] * scale * WT_SIGHT_WIDTH, bl[1] * scale * WT_SIGHT_HEIGHT),
                                ],
                            )
                        )
                    else:
                        warnings.append("Пропущен некорректный блок quad в drawQuads.")
                else:
                    warnings.append(f"Нераспознанный элемент '{child.name}' в drawQuads.")
        else:
            preserved.append(block)

    doc = SightDocument(
        name=name,
        primitives=primitives,
        preserved_blocks=blocks_to_text(preserved),
    )
    return doc, warnings
