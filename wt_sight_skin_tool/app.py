from __future__ import annotations

import json
import math
import shutil
import tkinter as tk
from tkinter import colorchooser, filedialog, messagebox, ttk
from pathlib import Path
from PIL import Image, ImageTk

try:
    from .models import (
        Point,
        Primitive,
        Reference,
        SightDocument,
        export_primitive_lines,
        generate_hatch_segments,
        import_sight_from_blk,
    )
    from .skin_editor import SkinEditorFrame
except ImportError:
    from models import (
        Point,
        Primitive,
        Reference,
        SightDocument,
        export_primitive_lines,
        generate_hatch_segments,
        import_sight_from_blk,
    )
    from skin_editor import SkinEditorFrame


def _point_to_segment_projection(p: Point, a: Point, b: Point) -> tuple[Point, float]:
    dx = b[0] - a[0]
    dy = b[1] - a[1]
    len_sq = dx * dx + dy * dy
    if len_sq < 1e-9:
        return a, math.hypot(p[0] - a[0], p[1] - a[1])
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / len_sq))
    proj = (a[0] + t * dx, a[1] + t * dy)
    return proj, math.hypot(p[0] - proj[0], p[1] - proj[1])


class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("WT Sight & Skin Tool")
        self.geometry("1200x760")
        self.configure(bg="#171a1f")

        self.doc = SightDocument()
        self.project_path: Path | None = None
        self.history: list[str] = []
        self.future: list[str] = []

        self.tool = "line"
        self.drawing: Primitive | None = None
        self.selection: int | None = None
        self._drag_last: Point | None = None
        self._snap_marker: tuple[Point, str] | None = None

        self.snap_enabled_var = tk.BooleanVar(value=True)
        self.auto_backup = tk.BooleanVar(value=True)

        self.canvas_scale = 8.0  # 1 thousandth (mil) = 8 px
        self.offset_x = 0.0
        self.offset_y = 0.0
        self.pan_x = 0
        self.pan_y = 0

        self._ref_image: Image.Image | None = None
        self._ref_photo: ImageTk.PhotoImage | None = None

        self._build_ui()
        self.history.append(self._serialize_doc())

    def _build_ui(self) -> None:
        menubar = tk.Menu(self)
        file_menu = tk.Menu(menubar, tearoff=False)
        file_menu.add_command(label="Новый прицел", command=self.new_sight)
        file_menu.add_command(label="Открыть проект...", command=self.open_project)
        file_menu.add_command(label="Сохранить проект", command=self.save_project)
        file_menu.add_command(label="Импорт .blk...", command=self.import_blk)
        file_menu.add_command(label="Экспорт .blk...", command=self.export_blk)
        file_menu.add_separator()
        file_menu.add_command(label="Выход", command=self.destroy)
        menubar.add_cascade(label="Файл", menu=file_menu)
        self.config(menu=menubar)

        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True)
        self.sight_frame = ttk.Frame(self.notebook)
        self.skin_frame = SkinEditorFrame(self.notebook)
        self.notebook.add(self.sight_frame, text="Прицел")
        self.notebook.add(self.skin_frame, text="Скины")

        self._build_sight_ui()

        self.bind("<Control-z>", self._on_undo_shortcut)
        self.bind("<Control-y>", self._on_redo_shortcut)
        self.bind("<Control-s>", lambda _e: self.save_project())
        self.bind("<Control-d>", lambda _e: self.duplicate_selected())
        self.bind("<Delete>", lambda _e: self.delete_selected())

    def _build_sight_ui(self) -> None:
        toolbar = ttk.Frame(self.sight_frame)
        toolbar.pack(side="top", fill="x", padx=4, pady=3)

        self.tool_var = tk.StringVar(value="line")
        for name, label in [
            ("select", "Выбор"),
            ("line", "Линия"),
            ("freehand", "Кривая"),
            ("quad", "Quad"),
            ("hatch", "Штриховка"),
        ]:
            ttk.Radiobutton(
                toolbar,
                text=label,
                value=name,
                variable=self.tool_var,
                command=lambda n=name: self.set_tool(n),
            ).pack(side="left", padx=3)

        ttk.Separator(toolbar, orient="vertical").pack(side="left", fill="y", padx=6)
        ttk.Checkbutton(toolbar, text="Магнит (или Ctrl)", variable=self.snap_enabled_var).pack(side="left", padx=4)
        ttk.Button(toolbar, text="Фон", command=self.change_background).pack(side="left", padx=2)
        ttk.Button(toolbar, text="Референс...", command=self.import_reference).pack(side="left", padx=2)
        ttk.Button(toolbar, text="Скрыть/показать реф.", command=self.toggle_reference).pack(side="left", padx=2)

        ttk.Separator(toolbar, orient="vertical").pack(side="left", fill="y", padx=6)
        ttk.Button(toolbar, text="Вперёд", command=lambda: self.move_layer(1)).pack(side="left", padx=2)
        ttk.Button(toolbar, text="Назад", command=lambda: self.move_layer(-1)).pack(side="left", padx=2)
        ttk.Button(toolbar, text="Удалить", command=self.delete_selected).pack(side="left", padx=2)

        ttk.Button(toolbar, text="Повторить", command=self.redo).pack(side="right", padx=2)
        ttk.Button(toolbar, text="Отменить", command=self.undo).pack(side="right", padx=2)

        self.canvas = tk.Canvas(self.sight_frame, bg=self.doc.canvas_background, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda _e: self.draw_canvas())
        self.canvas.bind("<Motion>", self.canvas_hover)
        self.canvas.bind("<ButtonPress-1>", self.canvas_left_down)
        self.canvas.bind("<B1-Motion>", self.canvas_motion)
        self.canvas.bind("<ButtonRelease-1>", self.canvas_left_up)
        self.canvas.bind("<MouseWheel>", self.canvas_zoom)
        self.canvas.bind("<ButtonPress-2>", self.canvas_pan_start)
        self.canvas.bind("<B2-Motion>", self.canvas_pan)
        self.canvas.bind("<ButtonPress-3>", self.canvas_pan_start)
        self.canvas.bind("<B3-Motion>", self.canvas_pan)

        self.status_var = tk.StringVar(value="Элементов: 0 | Размер BLK: 0 байт")
        ttk.Label(self.sight_frame, textvariable=self.status_var).pack(side="bottom", fill="x", padx=6, pady=2)
        self.draw_canvas()

    def _on_undo_shortcut(self, _e: tk.Event) -> None:
        if self.notebook.index(self.notebook.select()) == 1:
            self.skin_frame.undo()
        else:
            self.undo()

    def _on_redo_shortcut(self, _e: tk.Event) -> None:
        if self.notebook.index(self.notebook.select()) == 1:
            self.skin_frame.redo()
        else:
            self.redo()

    def set_tool(self, tool: str) -> None:
        self.tool = tool
        self.tool_var.set(tool)

    def change_background(self) -> None:
        chosen = colorchooser.askcolor(color=self.doc.canvas_background, title="Цвет фона холста")
        if chosen and chosen[1]:
            self.doc.canvas_background = chosen[1]
            self.canvas.configure(bg=chosen[1])
            self.draw_canvas()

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
        if allow_snap and (self.snap_enabled_var.get() or ctrl_held):
            x, y = self.snap(x, y)
        return (round(x, 3), round(y, 3))

    def snap(self, x: float, y: float) -> Point:
        threshold = 12.0 / self.canvas_scale
        best_pt: Point | None = None
        best_kind = "vertex"
        best_dist = threshold

        # 1. Snap to vertices (higher priority)
        for idx, primitive in enumerate(self.doc.primitives):
            if not primitive.visible or primitive is self.drawing:
                continue
            for px, py in primitive.points:
                d = math.hypot(x - px, y - py)
                if d < best_dist:
                    best_dist = d
                    best_pt = (px, py)
                    best_kind = "vertex"

        # 2. Snap to segments if no vertex is closer
        if best_pt is None:
            for primitive in self.doc.primitives:
                if not primitive.visible or primitive is self.drawing or len(primitive.points) < 2:
                    continue
                pts = primitive.points
                seg_count = len(pts) if primitive.kind in {"quad", "hatch"} else len(pts) - 1
                for i in range(seg_count):
                    a = pts[i]
                    b = pts[(i + 1) % len(pts)]
                    proj, d = _point_to_segment_projection((x, y), a, b)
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
        pt = self._world(event, allow_snap=self.tool != "select")
        self.draw_canvas()
        self.update_status(cursor=pt)

    def canvas_left_down(self, event: tk.Event) -> None:
        if self.tool == "select":
            raw_pt = self._raw_world(event)
            self.selection = self._hit_test(raw_pt)
            self._drag_last = raw_pt
            self.draw_canvas()
            return

        point = self._world(event)
        self._snapshot()
        self.drawing = Primitive(kind=self.tool, points=[point])
        self.doc.primitives.append(self.drawing)
        self.draw_canvas()

    def canvas_motion(self, event: tk.Event) -> None:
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
        if self.tool in {"freehand", "hatch"}:
            last = self.drawing.points[-1]
            if math.hypot(point[0] - last[0], point[1] - last[1]) >= 0.3:
                self.drawing.points.append(point)
        elif len(self.drawing.points) == 1:
            self.drawing.points.append(point)
        else:
            self.drawing.points[-1] = point
        self.draw_canvas()

    def canvas_left_up(self, _event: tk.Event) -> None:
        if self.tool == "select":
            if self.selection is not None and self._drag_last is not None:
                self._snapshot()
            self._drag_last = None
            return

        if self.drawing:
            if self.tool == "quad" and len(self.drawing.points) >= 2:
                x1, y1 = self.drawing.points[0]
                x2, y2 = self.drawing.points[-1]
                self.drawing.points = [(x1, y1), (x2, y1), (x2, y2), (x1, y2)]
            if len(self.drawing.points) < 2 or (
                len(self.drawing.points) == 2 and self.drawing.points[0] == self.drawing.points[1]
            ):
                if self.drawing in self.doc.primitives:
                    self.doc.primitives.remove(self.drawing)
            self.drawing = None
            self.update_status()
            self.draw_canvas()

    def _hit_test(self, point: Point) -> int | None:
        threshold = 10.0 / self.canvas_scale
        for index in range(len(self.doc.primitives) - 1, -1, -1):
            primitive = self.doc.primitives[index]
            if not primitive.visible or len(primitive.points) < 2:
                continue
            pts = primitive.points
            seg_count = len(pts) if primitive.kind in {"quad", "hatch"} else len(pts) - 1
            for i in range(seg_count):
                _proj, dist = _point_to_segment_projection(point, pts[i], pts[(i + 1) % len(pts)])
                if dist <= threshold:
                    return index
        return None

    def delete_selected(self) -> None:
        if self.selection is None or not (0 <= self.selection < len(self.doc.primitives)):
            return
        self._snapshot()
        self.doc.primitives.pop(self.selection)
        self.selection = None
        self.draw_canvas()
        self.update_status()

    def duplicate_selected(self) -> None:
        if self.selection is None or not (0 <= self.selection < len(self.doc.primitives)):
            return
        self._snapshot()
        src = self.doc.primitives[self.selection]
        dup = Primitive(
            kind=src.kind,
            points=[(round(p[0] + 2.0, 3), round(p[1] - 2.0, 3)) for p in src.points],
            width=src.width,
            color=src.color,
            visible=src.visible,
            filled=src.filled,
            hatch_angle=src.hatch_angle,
            hatch_spacing=src.hatch_spacing,
        )
        self.doc.primitives.append(dup)
        self.selection = len(self.doc.primitives) - 1
        self.draw_canvas()
        self.update_status()

    def move_layer(self, delta: int) -> None:
        if self.selection is None:
            return
        new_idx = self.selection + delta
        if not (0 <= new_idx < len(self.doc.primitives)):
            return
        self._snapshot()
        prims = self.doc.primitives
        prims[self.selection], prims[new_idx] = prims[new_idx], prims[self.selection]
        self.selection = new_idx
        self.draw_canvas()

    def draw_canvas(self) -> None:
        self.canvas.delete("all")
        width = max(1, self.canvas.winfo_width())
        height = max(1, self.canvas.winfo_height())
        cx = width / 2 + self.offset_x
        cy = height / 2 + self.offset_y

        # Reference image under primitives
        if self.doc.reference and self.doc.reference.visible and self._ref_image is not None:
            ref = self.doc.reference
            rw = max(1, int(self._ref_image.width * ref.scale * self.canvas_scale / 8.0))
            rh = max(1, int(self._ref_image.height * ref.scale * self.canvas_scale / 8.0))
            img = self._ref_image.resize((rw, rh), Image.Resampling.BILINEAR)
            if ref.alpha < 1.0:
                alpha_band = img.getchannel("A").point(lambda p: int(p * ref.alpha))
                img.putalpha(alpha_band)
            self._ref_photo = ImageTk.PhotoImage(img)
            rx, ry = self._screen((ref.x, ref.y))
            self.canvas.create_image(rx, ry, anchor="center", image=self._ref_photo)

        # Crosshair axes
        self.canvas.create_line(cx, 0, cx, height, fill="#59616c", dash=(4, 4))
        self.canvas.create_line(0, cy, width, cy, fill="#59616c", dash=(4, 4))

        for index, primitive in enumerate(self.doc.primitives):
            if not primitive.visible or len(primitive.points) < 2:
                continue
            screen_points = [coord for point in primitive.points for coord in self._screen(point)]
            outline = "#ffd166" if index == self.selection else primitive.color
            w = max(1, int(primitive.width))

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

        if self._snap_marker is not None:
            pt, kind = self._snap_marker
            sx, sy = self._screen(pt)
            if kind == "vertex":
                self.canvas.create_oval(sx - 5, sy - 5, sx + 5, sy + 5, outline="#ffffff", width=2)
            else:
                self.canvas.create_polygon(sx, sy - 6, sx + 6, sy, sx, sy + 6, sx - 6, sy, outline="#38bdf8", fill="", width=2)

    def canvas_zoom(self, event: tk.Event) -> None:
        old = self.canvas_scale
        self.canvas_scale *= 1.15 if event.delta > 0 else 0.87
        self.canvas_scale = max(0.5, min(60.0, self.canvas_scale))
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

    def _snapshot(self) -> None:
        state = self._serialize_doc()
        if not self.history or self.history[-1] != state:
            self.history.append(state)
            self.future.clear()

    def undo(self) -> None:
        if len(self.history) < 2:
            return
        self.future.append(self.history.pop())
        self._load_doc(self.history[-1])

    def redo(self) -> None:
        if not self.future:
            return
        state = self.future.pop()
        self.history.append(state)
        self._load_doc(state)

    def _serialize_doc(self) -> str:
        data = {
            "name": self.doc.name,
            "background": self.doc.canvas_background,
            "primitives": [
                {
                    "kind": p.kind,
                    "points": p.points,
                    "width": p.width,
                    "color": p.color,
                    "visible": p.visible,
                    "hatch_angle": p.hatch_angle,
                    "hatch_spacing": p.hatch_spacing,
                }
                for p in self.doc.primitives
            ],
            "preserved_blocks": self.doc.preserved_blocks,
        }
        return json.dumps(data, ensure_ascii=False)

    def _load_doc(self, state: str) -> None:
        data = json.loads(state)
        self.doc.name = data["name"]
        self.doc.canvas_background = data["background"]
        self.canvas.configure(bg=self.doc.canvas_background)
        self.doc.primitives = [
            Primitive(
                kind=p["kind"],
                points=[tuple(point) for point in p["points"]],
                width=p["width"],
                color=p["color"],
                visible=p["visible"],
                hatch_angle=p.get("hatch_angle", 45.0),
                hatch_spacing=p.get("hatch_spacing", 2.0),
            )
            for p in data["primitives"]
        ]
        self.doc.preserved_blocks = data.get("preserved_blocks", "")
        self.selection = None
        self.draw_canvas()
        self.update_status()

    def new_sight(self) -> None:
        self.doc = SightDocument()
        self.project_path = None
        self.selection = None
        self.history.clear()
        self.future.clear()
        self.history.append(self._serialize_doc())
        self.draw_canvas()
        self.update_status()

    def save_project(self, _event=None) -> str | None:
        path = self.project_path
        if path is None:
            chosen = filedialog.asksaveasfilename(defaultextension=".wttool", filetypes=[("WT Tool project", "*.wttool")])
            if not chosen:
                return None
            path = Path(chosen)
        path.write_text(self._serialize_doc(), encoding="utf-8")
        self.project_path = path
        self.update_status()
        return str(path)

    def open_project(self) -> None:
        filename = filedialog.askopenfilename(filetypes=[("WT Tool project", "*.wttool")])
        if not filename:
            return
        state = Path(filename).read_text(encoding="utf-8")
        self.project_path = Path(filename)
        self._load_doc(state)
        self.history = [state]
        self.future.clear()

    def import_blk(self) -> None:
        filename = filedialog.askopenfilename(filetypes=[("Dagor BLK", "*.blk")])
        if not filename:
            return
        text = Path(filename).read_text(encoding="utf-8-sig", errors="replace")
        doc, warnings = import_sight_from_blk(text, name=Path(filename).stem)
        doc.canvas_background = self.doc.canvas_background
        self.doc = doc
        self.selection = None
        self.history = [self._serialize_doc()]
        self.future.clear()
        self.draw_canvas()
        self.update_status()
        msg = f"Импортировано элементов: {len(doc.primitives)}.\nНеграфические блоки сохранены."
        if warnings:
            msg += "\n\nПредупреждения:\n" + "\n".join(warnings[:5])
        messagebox.showinfo("Импорт .blk", msg)

    def export_blk(self) -> str | None:
        if not self.doc.primitives and not self.doc.preserved_blocks.strip():
            messagebox.showwarning("Экспорт .blk", "Холст пуст. Добавьте хотя бы один элемент.")
            return None
        filename = filedialog.asksaveasfilename(defaultextension=".blk", filetypes=[("Dagor BLK", "*.blk")])
        if not filename:
            return None
        path = Path(filename)
        if path.exists() and self.auto_backup.get():
            shutil.copy2(path, path.with_suffix(path.suffix + ".bak"))
        path.write_text("\n".join(export_primitive_lines(self.doc)), encoding="utf-8")
        self.update_status()
        messagebox.showinfo("Экспорт .blk", f"Прицел сохранён:\n{path}")
        return str(path)

    def import_reference(self) -> None:
        filename = filedialog.askopenfilename(filetypes=[("Images", "*.png *.jpg *.jpeg *.bmp")])
        if not filename:
            return
        try:
            self._ref_image = Image.open(filename).convert("RGBA")
        except Exception as exc:
            messagebox.showerror("Референс", f"Не удалось открыть изображение:\n{exc}")
            return
        self.doc.reference = Reference(path=filename)
        self.draw_canvas()

    def toggle_reference(self) -> None:
        if self.doc.reference is None:
            return
        self.doc.reference.visible = not self.doc.reference.visible
        self.draw_canvas()

    def update_status(self, cursor: Point | None = None) -> None:
        text = "\n".join(export_primitive_lines(self.doc)).encode("utf-8")
        pos = f" | Курсор: ({cursor[0]:.2f}, {cursor[1]:.2f}) тыс." if cursor else ""
        self.status_var.set(f"Элементов: {len(self.doc.primitives)} | Размер BLK: {len(text)} байт{pos}")


def main() -> None:
    App().mainloop()


if __name__ == "__main__":
    main()
