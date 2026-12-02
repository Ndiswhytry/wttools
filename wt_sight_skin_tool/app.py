from __future__ import annotations

import json
import shutil
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from pathlib import Path
from PIL import Image, ImageTk

try:
    from .models import (
        Point,
        Primitive,
        Reference,
        SightDocument,
        export_primitive_lines,
        import_sight_from_blk,
    )
    from .sight_canvas import SightCanvasMixin
    from .sight_ui import SightUIMixin
    from .skin_editor import SkinEditorFrame
except ImportError:
    from models import (
        Point,
        Primitive,
        Reference,
        SightDocument,
        export_primitive_lines,
        import_sight_from_blk,
    )
    from sight_canvas import SightCanvasMixin
    from sight_ui import SightUIMixin
    from skin_editor import SkinEditorFrame


class App(tk.Tk, SightUIMixin, SightCanvasMixin):
    def __init__(self) -> None:
        super().__init__()
        self.title("WT Sight & Skin Tool")
        self.geometry("1280x800")
        self.configure(bg="#2b2d30")

        self.doc = SightDocument(canvas_background="#c9c9c9")
        self.project_path: Path | None = None
        self.history: list[str] = []
        self.future: list[str] = []

        self.tool = "ref_move"
        self.drawing: Primitive | None = None
        self.pending_points: list[Point] = []
        self.selection: int | None = None
        self._drag_last: Point | None = None
        self._dragging_ref = False
        self._snap_marker: tuple[Point, str] | None = None

        self.hatch_angle_var = tk.DoubleVar(value=45.0)
        self.hatch_spacing_var = tk.DoubleVar(value=2.0)
        self.smooth_tolerance_var = tk.DoubleVar(value=0.25)

        self.snap_enabled_var = tk.BooleanVar(value=False)
        self.auto_backup = tk.BooleanVar(value=True)

        self.canvas_scale = 7.0
        self.offset_x = 0.0
        self.offset_y = 0.0
        self.pan_x = 0
        self.pan_y = 0

        self._ref_image: Image.Image | None = None
        self._ref_photo: ImageTk.PhotoImage | None = None
        self.ref_visible_var = tk.BooleanVar(value=True)
        self.ref_free_move_var = tk.BooleanVar(value=True)
        self.ref_scale_var = tk.DoubleVar(value=1.0)
        self.ref_rotation_var = tk.DoubleVar(value=0.0)
        self.ref_x_var = tk.DoubleVar(value=0.0)
        self.ref_y_var = tk.DoubleVar(value=0.0)
        self.ref_alpha_var = tk.DoubleVar(value=0.5)

        self._build_ui()
        self.history.append(self._serialize_doc())

    def _build_ui(self) -> None:
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("Dark.TFrame", background="#2b2d30")
        style.configure("Panel.TFrame", background="#383a3f")
        style.configure("Dark.TLabel", background="#383a3f", foreground="#e6edf3")
        style.configure("DarkTitle.TLabel", background="#383a3f", foreground="#ffffff", font=("Segoe UI", 10, "bold"))
        style.configure("Dark.TCheckbutton", background="#383a3f", foreground="#e6edf3")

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
        self.sight_frame = ttk.Frame(self.notebook, style="Dark.TFrame")
        self.skin_frame = SkinEditorFrame(self.notebook)
        self.notebook.add(self.sight_frame, text="Прицел")
        self.notebook.add(self.skin_frame, text="Скины")

        self._build_sight_ui()

        self.bind_all("<Control-KeyPress>", self._on_ctrl_keypress)
        self.bind_all("<Delete>", lambda _e: self.delete_selected())

    def _on_ctrl_keypress(self, event: tk.Event) -> str | None:
        if isinstance(event.widget, (tk.Entry, ttk.Entry, tk.Spinbox, ttk.Spinbox)):
            return None
        code = event.keycode
        if code == 90:
            self._on_undo_shortcut(event)
            return "break"
        if code == 89:
            self._on_redo_shortcut(event)
            return "break"
        if code == 83:
            self.save_project()
            return "break"
        if code == 68:
            self.duplicate_selected()
            return "break"
        return None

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
        self.pending_points.clear()
        self._render_tool_panel()
        self.draw_canvas()

    def commit_hatch(self) -> None:
        if len(self.pending_points) < 3:
            messagebox.showwarning("Штриховка", "Поставьте минимум 3 точки контура на холсте.")
            return
        self._snapshot()
        self.doc.primitives.append(
            Primitive(
                kind="hatch",
                points=list(self.pending_points),
                hatch_angle=float(self.hatch_angle_var.get()),
                hatch_spacing=max(0.025, float(self.hatch_spacing_var.get()) / 4.0),
            )
        )
        self.pending_points.clear()
        self.update_status()
        self.draw_canvas()

    def cancel_pending_points(self) -> None:
        self.pending_points.clear()
        self.draw_canvas()

    def _on_object_list_select(self, _event: tk.Event) -> None:
        sel = self.objects_list.curselection()
        if not sel:
            return
        self.selection = sel[0]
        self.draw_canvas()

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
        self.update_status()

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
        self.doc = SightDocument(canvas_background=self.doc.canvas_background)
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
        self.doc.reference = Reference(
            path=filename,
            x=self.ref_x_var.get(),
            y=self.ref_y_var.get(),
            scale=self.ref_scale_var.get(),
            rotation=self.ref_rotation_var.get(),
            alpha=self.ref_alpha_var.get(),
            visible=self.ref_visible_var.get(),
            locked=not self.ref_free_move_var.get(),
        )
        self.draw_canvas()

    def _sync_ref_controls(self) -> None:
        if self.doc.reference is None:
            return
        try:
            self.doc.reference.visible = self.ref_visible_var.get()
            self.doc.reference.locked = not self.ref_free_move_var.get()
            self.doc.reference.scale = round(float(self.ref_scale_var.get()), 3)
            self.doc.reference.rotation = round(float(self.ref_rotation_var.get()), 2)
            self.doc.reference.x = round(float(self.ref_x_var.get()), 3)
            self.doc.reference.y = round(float(self.ref_y_var.get()), 3)
            self.doc.reference.alpha = round(float(self.ref_alpha_var.get()), 3)
        except (tk.TclError, ValueError):
            return
        self.draw_canvas()

    def reset_reference_position(self) -> None:
        if self.doc.reference is None:
            return
        self.ref_x_var.set(0.0)
        self.ref_y_var.set(0.0)
        self.ref_scale_var.set(1.0)
        self.ref_rotation_var.set(0.0)
        self._sync_ref_controls()

    def clear_reference(self) -> None:
        self.doc.reference = None
        self._ref_image = None
        self._ref_photo = None
        self.draw_canvas()

    def update_status(self, cursor: Point | None = None) -> None:
        count = len(self.doc.primitives)
        text = "\n".join(export_primitive_lines(self.doc)).encode("utf-8")
        pos = f" | ({cursor[0]:.1f}, {cursor[1]:.1f})" if cursor else ""
        self.status_var.set(f"Объектов: {count} | BLK: {len(text)} байт{pos}")
        self.objects_title_var.set(f"Объекты ({count})")

        self.objects_list.delete(0, tk.END)
        for idx, p in enumerate(self.doc.primitives):
            self.objects_list.insert(tk.END, f"{idx + 1}. {p.kind}")
        if self.selection is not None and 0 <= self.selection < count:
            self.objects_list.selection_set(self.selection)


def main() -> None:
    App().mainloop()


if __name__ == "__main__":
    main()
