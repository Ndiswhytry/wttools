from __future__ import annotations

import math
import tkinter as tk
from PIL import Image, ImageTk

try:
    from .models import Point, Primitive, generate_hatch_segments, split_freehand_to_lines
except ImportError:
    from models import Point, Primitive, generate_hatch_segments, split_freehand_to_lines


CANVAS_BOUND_X = 64.0
CANVAS_BOUND_Y = 36.0
GRID_STEP_MILS = 8.0


def point_to_segment_projection(p: Point, a: Point, b: Point) -> tuple[Point, float]:
    dx = b[0] - a[0]
    dy = b[1] - a[1]
    len_sq = dx * dx + dy * dy
    if len_sq < 1e-9:
        return a, math.hypot(p[0] - a[0], p[1] - a[1])
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / len_sq))
    proj = (a[0] + t * dx, a[1] + t * dy)
    return proj, math.hypot(p[0] - proj[0], p[1] - proj[1])


class SightCanvasMixin:
    """Mixin providing the 2D sight workspace: coordinate transforms, snapping, zoom/pan, mouse tools, and rendering."""

    def _screen(self, point: Point) -> tuple[float, float]:
        cx = self.canvas.winfo_width() / 2 + self.offset_x
        cy = self.canvas.winfo_height() / 2 + self.offset_y
        return cx + point[0] * self.canvas_scale, cy - point[1] * self.canvas_scale

    def _raw_world(self, event: tk.Event) -> Point:
        cx = self.canvas.winfo_width() / 2 + self.offset_x
        cy = self.canvas.winfo_height() / 2 + self.offset_y
        x = (event.x - cx) / self.canvas_scale
        y = -(event.y - cy) / self.canvas_scale
        return (x, y)

    def _world(self, event: tk.Event, allow_snap: bool = True) -> Point:
        x, y = self._raw_world(event)
        ctrl_held = bool(event.state & 0x0004)
        self._snap_marker = None
        if allow_snap and ctrl_held:
            x, y = self.snap(x, y)
        return (round(x, 3), round(y, 3))

    def snap(self, x: float, y: float) -> Point:
        threshold = 28.0 / self.canvas_scale
        best_pt: Point | None = None
        best_kind = "vertex"
        best_dist = threshold

        for primitive in self.doc.primitives:
            if not primitive.visible or primitive is self.drawing:
                continue
            for px, py in primitive.points:
                d = math.hypot(x - px, y - py)
                if d < best_dist:
                    best_dist = d
                    best_pt = (px, py)
                    best_kind = "vertex"

        if best_pt is None:
            for primitive in self.doc.primitives:
                if not primitive.visible or primitive is self.drawing or len(primitive.points) < 2:
                    continue
                pts = primitive.points
                seg_count = len(pts) if primitive.kind in {"quad", "hatch"} else len(pts) - 1
                for i in range(seg_count):
                    a = pts[i]
                    b = pts[(i + 1) % len(pts)]
                    proj, d = point_to_segment_projection((x, y), a, b)
                    if d < best_dist:
                        best_dist = d
                        best_pt = proj
                        best_kind = "segment"

        if best_pt is not None:
            self._snap_marker = (best_pt, best_kind)
            return best_pt
        return (x, y)

    def canvas_hover(self, event: tk.Event) -> None:
        if self.drawing is not None:
            return
        pt = self._world(event, allow_snap=self.tool not in {"select", "ref_move"})
        self.draw_canvas()
        self.update_status(cursor=pt)

    def canvas_left_down(self, event: tk.Event) -> None:
        if self.tool == "ref_move":
            if self.doc.reference and self.ref_free_move_var.get():
                self._snapshot()
                self._drag_last = self._raw_world(event)
                self._dragging_ref = True
            return

        if self.tool == "select":
            raw_pt = self._raw_world(event)
            self.selection = self._hit_test(raw_pt)
            self._drag_last = raw_pt
            self._dragging_ref = (
                self.selection is None
                and self.doc.reference is not None
                and self.doc.reference.visible
                and self.ref_free_move_var.get()
            )
            if self._dragging_ref:
                self._snapshot()
            self.draw_canvas()
            return

        point = self._world(event)
        if self.tool == "hatch":
            self.pending_points.append(point)
            self.draw_canvas()
            return

        if self.tool == "quad":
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
            smooth_tolerance=max(0.05, float(self.smooth_tolerance_var.get())),
        )
        self.doc.primitives.append(self.drawing)
        self.draw_canvas()

    def canvas_motion(self, event: tk.Event) -> None:
        if self._dragging_ref and self.doc.reference and self._drag_last is not None:
            raw_pt = self._raw_world(event)
            self.doc.reference.x = round(self.doc.reference.x + raw_pt[0] - self._drag_last[0], 3)
            self.doc.reference.y = round(self.doc.reference.y + raw_pt[1] - self._drag_last[1], 3)
            self.ref_x_var.set(self.doc.reference.x)
            self.ref_y_var.set(self.doc.reference.y)
            self._drag_last = raw_pt
            self.draw_canvas()
            return

        if self.tool == "select" and self.selection is not None and self._drag_last is not None:
            raw_pt = self._raw_world(event)
            dx = raw_pt[0] - self._drag_last[0]
            dy = raw_pt[1] - self._drag_last[1]
            prim = self.doc.primitives[self.selection]
            prim.points = [(round(p[0] + dx, 3), round(p[1] + dy, 3)) for p in prim.points]
            self._drag_last = raw_pt
            self.draw_canvas()
            return

        if not self.drawing:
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

    def canvas_left_up(self, _event: tk.Event) -> None:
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

        if self.drawing:
            if len(self.drawing.points) < 2 or (
                len(self.drawing.points) == 2 and self.drawing.points[0] == self.drawing.points[1]
            ):
                if self.drawing in self.doc.primitives:
                    self.doc.primitives.remove(self.drawing)
            else:
                if self.drawing.kind == "freehand":
                    index = self.doc.primitives.index(self.drawing)
                    line_objects = split_freehand_to_lines(self.drawing)
                    self.doc.primitives[index:index + 1] = line_objects
                self._snapshot()
            self.drawing = None
            self.update_status()
            self.draw_canvas()

    def select_nearest_object(self, event: tk.Event) -> None:
        if not self.doc.primitives:
            return
        pt = self._raw_world(event)
        best_idx: int | None = None
        best_dist = float("inf")
        for index, primitive in enumerate(self.doc.primitives):
            if not primitive.visible or len(primitive.points) < 2:
                continue
            pts = primitive.points
            seg_count = len(pts) if primitive.kind in {"quad", "hatch"} else len(pts) - 1
            for i in range(seg_count):
                _proj, dist = point_to_segment_projection(pt, pts[i], pts[(i + 1) % len(pts)])
                if dist < best_dist:
                    best_dist = dist
                    best_idx = index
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
            pts = primitive.points
            seg_count = len(pts) if primitive.kind in {"quad", "hatch"} else len(pts) - 1
            for i in range(seg_count):
                _proj, dist = point_to_segment_projection(point, pts[i], pts[(i + 1) % len(pts)])
                if dist <= threshold:
                    return index
        return None

    def draw_canvas(self) -> None:
        self.canvas.delete("all")
        width = max(1, self.canvas.winfo_width())
        height = max(1, self.canvas.winfo_height())
        cx = width / 2 + self.offset_x
        cy = height / 2 + self.offset_y

        if self.doc.reference and self.doc.reference.visible and self._ref_image is not None:
            ref = self.doc.reference
            src = self._ref_image
            if abs(ref.rotation) > 0.01:
                src = src.rotate(-ref.rotation, expand=True, resample=Image.Resampling.BICUBIC)
            total_scale = ref.scale * self.canvas_scale / 8.0
            full_w = src.width * total_scale
            full_h = src.height * total_scale
            rx, ry = self._screen((ref.x, ref.y))
            left = rx - full_w / 2.0
            top = ry - full_h / 2.0
            right = rx + full_w / 2.0
            bottom = ry + full_h / 2.0

            vis_l = max(0.0, left)
            vis_t = max(0.0, top)
            vis_r = min(float(width), right)
            vis_b = min(float(height), bottom)

            if vis_r > vis_l and vis_b > vis_t and total_scale > 0:
                crop_l = max(0, int((vis_l - left) / total_scale))
                crop_t = max(0, int((vis_t - top) / total_scale))
                crop_r = min(src.width, int(math.ceil((vis_r - left) / total_scale)))
                crop_b = min(src.height, int(math.ceil((vis_b - top) / total_scale)))
                if crop_r > crop_l and crop_b > crop_t:
                    cropped = src.crop((crop_l, crop_t, crop_r, crop_b))
                    disp_w = max(1, int((crop_r - crop_l) * total_scale))
                    disp_h = max(1, int((crop_b - crop_t) * total_scale))
                    img = cropped.resize((disp_w, disp_h), Image.Resampling.BILINEAR)
                    if ref.alpha < 1.0:
                        alpha_band = img.getchannel("A").point(lambda p: int(p * ref.alpha))
                        img.putalpha(alpha_band)
                    self._ref_photo = ImageTk.PhotoImage(img)
                    draw_x = left + crop_l * total_scale
                    draw_y = top + crop_t * total_scale
                    self.canvas.create_image(draw_x, draw_y, anchor="nw", image=self._ref_photo)

        bx, by = CANVAS_BOUND_X, CANVAS_BOUND_Y
        x_min, y_max = self._screen((-bx, by))
        x_max, y_min = self._screen((bx, -by))
        if self.show_canvas_grid.get():
            step = GRID_STEP_MILS
            vx = -bx
            while vx <= bx + 1e-6:
                gx, _ = self._screen((vx, 0))
                self.canvas.create_line(gx, y_max, gx, y_min, fill="#adb4be")
                vx += step
            vy = -by
            while vy <= by + 1e-6:
                _, gy = self._screen((0, vy))
                self.canvas.create_line(x_min, gy, x_max, gy, fill="#adb4be")
                vy += step
        self.canvas.create_rectangle(x_min, y_max, x_max, y_min, outline="#777f8b", width=2)

        if self.show_canvas_crosshair.get():
            self.canvas.create_line(cx, 0, cx, height, fill="#8b949f", width=1)
            self.canvas.create_line(0, cy, width, cy, fill="#8b949f", width=1)

        for index, primitive in enumerate(self.doc.primitives):
            if not primitive.visible or len(primitive.points) < 2:
                continue
            screen_points = [coord for point in primitive.points for coord in self._screen(point)]
            outline = "#e63946" if index == self.selection else "#111827"
            w = max(1, int(round(primitive.width / 3.0)))

            if primitive.kind == "quad":
                self.canvas.create_polygon(screen_points, outline=outline, fill=outline, stipple="gray25", width=w)
            elif primitive.kind == "hatch":
                self.canvas.create_polygon(screen_points, outline=outline, fill="", width=1, dash=(2, 2))
                for p1, p2 in generate_hatch_segments(primitive.points, primitive.hatch_angle, primitive.hatch_spacing):
                    sx1, sy1 = self._screen(p1)
                    sx2, sy2 = self._screen(p2)
                    self.canvas.create_line(sx1, sy1, sx2, sy2, fill=outline, width=w)
            elif primitive.kind == "freehand":
                self.canvas.create_line(screen_points, fill=outline, width=w, smooth=True)
            else:
                self.canvas.create_line(screen_points, fill=outline, width=w)

        if self.pending_points:
            pts_screen = [coord for pt in self.pending_points for coord in self._screen(pt)]
            if len(self.pending_points) >= 2:
                self.canvas.create_line(pts_screen, fill="#16a34a", width=2, dash=(4, 2))
            if self.tool == "hatch" and len(self.pending_points) >= 3:
                for p1, p2 in generate_hatch_segments(
                    self.pending_points,
                    float(self.hatch_angle_var.get()),
                    max(0.025, float(self.hatch_spacing_var.get()) / 4.0),
                ):
                    sx1, sy1 = self._screen(p1)
                    sx2, sy2 = self._screen(p2)
                    self.canvas.create_line(sx1, sy1, sx2, sy2, fill="#16a34a", width=1)
            for pt in self.pending_points:
                sx, sy = self._screen(pt)
                self.canvas.create_oval(sx - 4, sy - 4, sx + 4, sy + 4, fill="#16a34a", outline="#ffffff")

        if self._snap_marker is not None:
            pt, kind = self._snap_marker
            sx, sy = self._screen(pt)
            if kind == "vertex":
                self.canvas.create_oval(sx - 5, sy - 5, sx + 5, sy + 5, outline="#ef4444", width=2)
            else:
                self.canvas.create_polygon(sx, sy - 6, sx + 6, sy, sx, sy + 6, sx - 6, sy, outline="#0284c7", fill="", width=2)

    def canvas_zoom(self, event: tk.Event) -> None:
        old = self.canvas_scale
        self.canvas_scale *= 1.15 if event.delta > 0 else 0.87
        self.canvas_scale = max(0.5, min(300.0, self.canvas_scale))
        cx = event.x - self.canvas.winfo_width() / 2 - self.offset_x
        cy = event.y - self.canvas.winfo_height() / 2 - self.offset_y
        self.offset_x -= cx * (self.canvas_scale / old - 1)
        self.offset_y -= cy * (self.canvas_scale / old - 1)
        self.draw_canvas()

    def canvas_pan_start(self, event: tk.Event) -> None:
        self.pan_x = event.x
        self.pan_y = event.y

    def canvas_pan(self, event: tk.Event) -> None:
        self.offset_x += event.x - self.pan_x
        self.offset_y += event.y - self.pan_y
        self.pan_x = event.x
        self.pan_y = event.y
        self.draw_canvas()
