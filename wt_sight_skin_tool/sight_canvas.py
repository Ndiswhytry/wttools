from __future__ import annotations

import math

from PIL import Image
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

try:
    from .models import (
        WT_SIGHT_HEIGHT,
        WT_SIGHT_WIDTH,
        Point,
        Primitive,
        generate_hatch_segments,
        polygon_has_self_intersections,
    )
except ImportError:
    from models import (
        WT_SIGHT_HEIGHT,
        WT_SIGHT_WIDTH,
        Point,
        Primitive,
        generate_hatch_segments,
        polygon_has_self_intersections,
    )


CANVAS_BOUND_X = WT_SIGHT_WIDTH / 2
CANVAS_BOUND_Y = WT_SIGHT_HEIGHT / 2
GRID_STEP_MILS = 8.0


def grid_step_for_scale(scale: float) -> float:
    step = GRID_STEP_MILS
    spacing = step * scale
    while spacing > 80.0:
        step /= 2
        spacing /= 2
    while spacing < 40.0:
        step *= 2
        spacing *= 2
    return step


def point_to_segment_projection(p: Point, a: Point, b: Point) -> tuple[Point, float]:
    dx = b[0] - a[0]
    dy = b[1] - a[1]
    len_sq = dx * dx + dy * dy
    if len_sq < 1e-9:
        return a, math.hypot(p[0] - a[0], p[1] - a[1])
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / len_sq))
    proj = (a[0] + t * dx, a[1] + t * dy)
    return proj, math.hypot(p[0] - proj[0], p[1] - proj[1])


def _image_to_qimage(image: Image.Image) -> QImage:
    rgba = image.convert("RGBA")
    return QImage(rgba.tobytes(), rgba.width, rgba.height, rgba.width * 4, QImage.Format.Format_RGBA8888).copy()


class SightCanvas(QWidget):
    def __init__(self, owner: SightCanvasMixin) -> None:
        super().__init__()
        self.owner = owner
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumSize(320, 240)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.owner.paint_canvas(painter)

    def mouseMoveEvent(self, event) -> None:
        if event.buttons() & Qt.MouseButton.RightButton:
            self.owner.canvas_pan(event)
        elif event.buttons() & Qt.MouseButton.LeftButton:
            self.owner.canvas_motion(event)
        else:
            self.owner.canvas_hover(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.owner.canvas_left_down(event)
        elif event.button() == Qt.MouseButton.MiddleButton:
            self.owner.select_nearest_object(event)
        elif event.button() == Qt.MouseButton.RightButton:
            self.owner.canvas_pan_start(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.owner.canvas_left_up(event)

    def wheelEvent(self, event) -> None:
        self.owner.canvas_zoom(event)


class SightCanvasMixin:
    def _screen(self, point: Point) -> tuple[float, float]:
        cx = self.canvas.width() / 2 + self.offset_x
        cy = self.canvas.height() / 2 + self.offset_y
        return cx + point[0] * self.canvas_scale, cy - point[1] * self.canvas_scale

    def _raw_world(self, event) -> Point:
        cx = self.canvas.width() / 2 + self.offset_x
        cy = self.canvas.height() / 2 + self.offset_y
        x = (event.position().x() - cx) / self.canvas_scale
        y = -(event.position().y() - cy) / self.canvas_scale
        return (x, y)

    def _world(self, event, allow_snap: bool = True, force_vertex_snap: bool = False) -> Point:
        x, y = self._raw_world(event)
        ctrl_held = bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)
        self._snap_marker = None
        if allow_snap and (ctrl_held or force_vertex_snap):
            x, y = self.snap(x, y, vertices_only=force_vertex_snap)
        return (round(x, 3), round(y, 3))

    def snap(self, x: float, y: float, vertices_only: bool = False) -> Point:
        threshold = 28.0 / self.canvas_scale
        best_pt: Point | None = None
        best_kind = "vertex"
        best_dist = threshold
        for primitive in self.doc.primitives:
            if not primitive.visible or primitive is self.drawing:
                continue
            for px, py in primitive.points:
                distance = math.hypot(x - px, y - py)
                if distance < best_dist:
                    best_dist, best_pt, best_kind = distance, (px, py), "vertex"
        if best_pt is None and not vertices_only:
            for primitive in self.doc.primitives:
                if not primitive.visible or primitive is self.drawing or len(primitive.points) < 2:
                    continue
                points = primitive.points
                count = len(points) if primitive.kind in {"quad", "hatch"} else len(points) - 1
                for index in range(count):
                    projected, distance = point_to_segment_projection(
                        (x, y), points[index], points[(index + 1) % len(points)]
                    )
                    if distance < best_dist:
                        best_dist, best_pt, best_kind = distance, projected, "segment"
        if best_pt is not None:
            self._snap_marker = (best_pt, best_kind)
            return best_pt
        return (x, y)

    def canvas_hover(self, event) -> None:
        if self.tool == "hatch":
            point = self._world(event, force_vertex_snap=True)
            self._hatch_cursor_point = point
            self.draw_canvas()
            self.update_status(cursor=point)
            return
        if self.drawing is not None:
            return
        point = self._world(event, allow_snap=self.tool not in {"select", "ref_move"})
        self.draw_canvas()
        self.update_status(cursor=point)

    def canvas_left_down(self, event) -> None:
        if self.tool == "ref_move":
            if self.doc.reference and self.ref_free_move_var:
                self._snapshot()
                self._drag_last = self._raw_world(event)
                self._dragging_ref = True
            return
        if self.tool == "select":
            raw_point = self._raw_world(event)
            self.selection = self._hit_test(raw_point)
            self._drag_last = raw_point
            self._dragging_ref = (
                self.selection is None
                and self.doc.reference is not None
                and self.doc.reference.visible
                and self.ref_free_move_var
            )
            if self._dragging_ref:
                self._snapshot()
            self.draw_canvas()
            return
        point = self._world(event, force_vertex_snap=self.tool == "hatch")
        if self.tool == "hatch":
            self._hatch_cursor_point = None
            candidate = [*self.pending_points, point]
            if polygon_has_self_intersections(candidate, closed=False):
                self.statusBar().showMessage("Точка пересекает контур штриховки и не добавлена.", 5000)
                self.draw_canvas()
                return
            self.pending_points.append(point)
            self.draw_canvas()
            return
        if self.tool == "quad":
            candidate = [*self.pending_points, point]
            if polygon_has_self_intersections(candidate, closed=len(candidate) == 4):
                self.statusBar().showMessage("Точка пересекает контур четырёхугольника и не добавлена.", 5000)
                return
            self.pending_points.append(point)
            if len(self.pending_points) == 4:
                self.doc.primitives.append(Primitive(kind="quad", points=list(self.pending_points)))
                self._snapshot()
                self.pending_points.clear()
                self.update_status()
            self.draw_canvas()
            return
        self._snapshot()
        self.drawing = Primitive(
            kind=self.tool,
            points=[point],
            smooth_tolerance=max(0.05, self.smooth_tolerance),
        )
        self.doc.primitives.append(self.drawing)
        self.draw_canvas()

    def canvas_motion(self, event) -> None:
        if self._dragging_ref and self.doc.reference and self._drag_last is not None:
            point = self._raw_world(event)
            self.doc.reference.x = round(self.doc.reference.x + point[0] - self._drag_last[0], 3)
            self.doc.reference.y = round(self.doc.reference.y + point[1] - self._drag_last[1], 3)
            self.ref_x_var.set(self.doc.reference.x)
            self.ref_y_var.set(self.doc.reference.y)
            self._drag_last = point
            self.draw_canvas()
            return
        if self.tool == "select" and self.selection is not None and self._drag_last is not None:
            point = self._raw_world(event)
            dx, dy = point[0] - self._drag_last[0], point[1] - self._drag_last[1]
            primitive = self.doc.primitives[self.selection]
            primitive.points = [(round(x + dx, 3), round(y + dy, 3)) for x, y in primitive.points]
            self._drag_last = point
            self.draw_canvas()
            return
        if self.tool == "hatch":
            point = self._world(event, force_vertex_snap=True)
            self._hatch_cursor_point = point
            self.draw_canvas()
            return
        if self.drawing is None:
            return
        point = self._world(event)
        if self.tool == "freehand":
            last = self.drawing.points[-1]
            if math.hypot(point[0] - last[0], point[1] - last[1]) >= 0.3:
                self.drawing.points.append(point)
        elif len(self.drawing.points) == 1:
            self.drawing.points.append(point)
        else:
            self.drawing.points[-1] = point
        self.draw_canvas()

    def canvas_left_up(self, _event) -> None:
        if self._dragging_ref:
            self._dragging_ref = False
            self._drag_last = None
            self._snapshot()
            return
        if self.tool == "select":
            if self.selection is not None and self._drag_last is not None:
                self._snapshot()
            self._drag_last = None
            return
        if self.tool in {"hatch", "quad"}:
            return
        if self.drawing is not None:
            if len(self.drawing.points) < 2 or (
                len(self.drawing.points) == 2 and self.drawing.points[0] == self.drawing.points[1]
            ):
                if self.drawing in self.doc.primitives:
                    self.doc.primitives.remove(self.drawing)
            else:
                self._snapshot()
            self.drawing = None
            self.update_status()
            self.draw_canvas()

    def select_nearest_object(self, event) -> None:
        if not self.doc.primitives:
            return
        point = self._raw_world(event)
        best_idx: int | None = None
        best_dist = float("inf")
        for index, primitive in enumerate(self.doc.primitives):
            if not primitive.visible or len(primitive.points) < 2:
                continue
            points = primitive.points
            count = len(points) if primitive.kind in {"quad", "hatch"} else len(points) - 1
            for i in range(count):
                _, distance = point_to_segment_projection(point, points[i], points[(i + 1) % len(points)])
                if distance < best_dist:
                    best_dist, best_idx = distance, index
        if best_idx is not None:
            self.selection = best_idx
            self.draw_canvas()
            self.update_status()

    def _hit_test(self, point: Point) -> int | None:
        threshold = 10.0 / self.canvas_scale
        for index in range(len(self.doc.primitives) - 1, -1, -1):
            primitive = self.doc.primitives[index]
            if not primitive.visible or len(primitive.points) < 2:
                continue
            points = primitive.points
            count = len(points) if primitive.kind in {"quad", "hatch"} else len(points) - 1
            for i in range(count):
                _, distance = point_to_segment_projection(point, points[i], points[(i + 1) % len(points)])
                if distance <= threshold:
                    return index
        return None

    def draw_canvas(self) -> None:
        self.canvas.update()

    def paint_canvas(self, painter: QPainter) -> None:
        width, height = self.canvas.width(), self.canvas.height()
        cx, cy = width / 2 + self.offset_x, height / 2 + self.offset_y
        painter.fillRect(self.canvas.rect(), QColor(self.doc.canvas_background))
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        if self.doc.reference and self.doc.reference.visible and self._ref_image is not None:
            reference = self.doc.reference
            source = self._ref_image
            if abs(reference.rotation) > 0.01:
                source = source.rotate(-reference.rotation, expand=True, resample=Image.Resampling.BICUBIC)
            total_scale = reference.scale * self.canvas_scale / 8.0
            image = _image_to_qimage(source)
            painter.save()
            painter.setOpacity(reference.alpha)
            rx, ry = self._screen((reference.x, reference.y))
            painter.translate(rx, ry)
            painter.scale(total_scale, total_scale)
            painter.drawImage(QPointF(-source.width / 2, -source.height / 2), image)
            painter.restore()

        bx, by = CANVAS_BOUND_X, CANVAS_BOUND_Y
        x_min, y_max = self._screen((-bx, by))
        x_max, y_min = self._screen((bx, -by))
        if self.show_canvas_grid:
            painter.setPen(QPen(QColor("#adb4be"), 1))
            grid_spacing = grid_step_for_scale(self.canvas_scale) * self.canvas_scale
            grid_x_step = grid_spacing
            grid_y_step = grid_spacing
            gx = cx
            while gx <= x_max + 1e-6:
                if gx >= x_min - 1e-6:
                    painter.drawLine(QPointF(gx, y_max), QPointF(gx, y_min))
                gx += grid_x_step
            gx = cx - grid_x_step
            while gx >= x_min - 1e-6:
                painter.drawLine(QPointF(gx, y_max), QPointF(gx, y_min))
                gx -= grid_x_step
            gy = cy
            while gy <= y_min + 1e-6:
                if gy >= y_max - 1e-6:
                    painter.drawLine(QPointF(x_min, gy), QPointF(x_max, gy))
                gy += grid_y_step
            gy = cy - grid_y_step
            while gy >= y_max - 1e-6:
                painter.drawLine(QPointF(x_min, gy), QPointF(x_max, gy))
                gy -= grid_y_step
        painter.setPen(QPen(QColor("#777f8b"), 2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(QRectF(x_min, y_max, x_max - x_min, y_min - y_max))

        if self.show_canvas_crosshair:
            painter.setPen(QPen(QColor("#8b949f"), 1))
            painter.drawLine(QPointF(cx, 0), QPointF(cx, height))
            painter.drawLine(QPointF(0, cy), QPointF(width, cy))

        for index, primitive in enumerate(self.doc.primitives):
            if not primitive.visible or len(primitive.points) < 2:
                continue
            points = [QPointF(*self._screen(point)) for point in primitive.points]
            color = QColor("#e63946" if index == self.selection else "#111827")
            pen = QPen(color, max(1, round(primitive.width / 3.0)))
            painter.setPen(pen)
            if primitive.kind == "quad":
                color.setAlpha(70)
                painter.setBrush(color)
                painter.drawPolygon(QPolygonF(points))
                painter.setBrush(Qt.BrushStyle.NoBrush)
            elif primitive.kind == "hatch":
                if not polygon_has_self_intersections(primitive.points):
                    for p1, p2 in generate_hatch_segments(
                        primitive.points, primitive.hatch_angle, primitive.hatch_spacing
                    ):
                        painter.drawLine(QPointF(*self._screen(p1)), QPointF(*self._screen(p2)))
            else:
                if primitive.kind == "freehand":
                    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
                    painter.setPen(pen)
                for first, second in zip(points, points[1:]):
                    painter.drawLine(first, second)
        if self.pending_points:
            preview_points = list(self.pending_points)
            if self.tool == "hatch" and self._hatch_cursor_point is not None:
                preview_points.append(self._hatch_cursor_point)
            points = [QPointF(*self._screen(point)) for point in preview_points]
            pen = QPen(QColor("#16a34a"), 2, Qt.PenStyle.DashLine)
            painter.setPen(pen)
            committed_count = len(self.pending_points)
            for first, second in zip(points[:committed_count], points[1:committed_count]):
                painter.drawLine(first, second)
            if len(points) > committed_count:
                painter.setPen(QPen(QColor("#16a34a"), 2))
                painter.drawLine(points[committed_count - 1], points[committed_count])
            if (
                self.tool == "hatch"
                and len(preview_points) >= 3
                and not polygon_has_self_intersections(preview_points)
            ):
                for p1, p2 in generate_hatch_segments(
                    preview_points, self.hatch_angle, max(0.025, self.hatch_spacing / 4.0)
                ):
                    painter.drawLine(QPointF(*self._screen(p1)), QPointF(*self._screen(p2)))
            painter.setBrush(QColor("#16a34a"))
            painter.setPen(QPen(QColor("#ffffff"), 1))
            for point in points[:len(self.pending_points)]:
                painter.drawEllipse(point, 4, 4)
            if len(points) > len(self.pending_points):
                painter.drawEllipse(points[-1], 3, 3)
        if self._snap_marker is not None:
            point, kind = self._snap_marker
            x, y = self._screen(point)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            if kind == "vertex":
                painter.setPen(QPen(QColor("#ef4444"), 2))
                painter.drawEllipse(QPointF(x, y), 5, 5)
            else:
                painter.setPen(QPen(QColor("#0284c7"), 2))
                painter.drawPolygon(QPolygonF([QPointF(x, y - 6), QPointF(x + 6, y), QPointF(x, y + 6), QPointF(x - 6, y)]))

    def canvas_zoom(self, event) -> None:
        old = self.canvas_scale
        self.canvas_scale *= 1.15 if event.angleDelta().y() > 0 else 0.87
        self.canvas_scale = max(0.5, min(300.0, self.canvas_scale))
        x, y = event.position().x(), event.position().y()
        cx = x - self.canvas.width() / 2 - self.offset_x
        cy = y - self.canvas.height() / 2 - self.offset_y
        self.offset_x -= cx * (self.canvas_scale / old - 1)
        self.offset_y -= cy * (self.canvas_scale / old - 1)
        self.draw_canvas()

    def canvas_pan_start(self, event) -> None:
        self.pan_x, self.pan_y = event.position().x(), event.position().y()

    def canvas_pan(self, event) -> None:
        x, y = event.position().x(), event.position().y()
        self.offset_x += x - self.pan_x
        self.offset_y += y - self.pan_y
        self.pan_x, self.pan_y = x, y
        self.draw_canvas()
