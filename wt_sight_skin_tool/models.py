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

DEFAULT_WT_HEADER = """\
crosshairHorSize:p2 = 0, 0
crosshairDistHorSize:p2 = 0, 0
drawCentralLineVert:b = no
drawCentralLineHorz:b = no
drawSightMask:b = no
fontSizeMult:r = 1.0
lineSizeMult:r = 1.0"""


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
            x1, y1 = item.points[0]
            x2, y2 = item.points[-1]
            draw_lines.append(
                f"  line {{ line:p4 = {x1:.3f}, {y1:.3f}, {x2:.3f}, {y2:.3f}; thousandth:b = yes; }}"
            )
        elif item.kind == "freehand":
            pts = simplify_points(item.points, item.smooth_tolerance)
            for i in range(len(pts) - 1):
                x1, y1 = pts[i]
                x2, y2 = pts[i + 1]
                draw_lines.append(
                    f"  line {{ line:p4 = {x1:.3f}, {y1:.3f}, {x2:.3f}, {y2:.3f}; thousandth:b = yes; }}"
                )
        elif item.kind == "quad":
            pts = item.points
            if len(pts) >= 4:
                tl, tr, br, bl = pts[0], pts[1], pts[2], pts[3]
            else:
                x1, y1 = pts[0]
                x2, y2 = pts[-1]
                tl, tr, br, bl = (x1, y1), (x2, y1), (x2, y2), (x1, y2)
            draw_quads.append(
                "  quad { "
                f"tl:p2 = {tl[0]:.3f}, {tl[1]:.3f}; "
                f"tr:p2 = {tr[0]:.3f}, {tr[1]:.3f}; "
                f"br:p2 = {br[0]:.3f}, {br[1]:.3f}; "
                f"bl:p2 = {bl[0]:.3f}, {bl[1]:.3f}; "
                "thousandth:b = yes; }"
            )
        elif item.kind == "hatch" and len(item.points) >= 3:
            for p1, p2 in generate_hatch_segments(item.points, item.hatch_angle, item.hatch_spacing):
                draw_lines.append(
                    f"  line {{ line:p4 = {p1[0]:.3f}, {p1[1]:.3f}, {p2[0]:.3f}, {p2[1]:.3f}; thousandth:b = yes; }}"
                )

    if draw_lines:
        out.append("drawLines {")
        out.extend(draw_lines)
        out.append("}")

    if draw_quads:
        out.append("drawQuads {")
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
                        primitives.append(
                            Primitive(kind="line", points=[(coords[0], coords[1]), (coords[2], coords[3])])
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
                        primitives.append(
                            Primitive(
                                kind="quad",
                                points=[(tl[0], tl[1]), (tr[0], tr[1]), (br[0], br[1]), (bl[0], bl[1])],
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
