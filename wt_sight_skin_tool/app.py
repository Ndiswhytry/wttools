from __future__ import annotations

import json
import shutil
import tkinter as tk
from tkinter import colorchooser, filedialog, messagebox, ttk
import os
from pathlib import Path
from PIL import Image, ImageTk

try:
    from .ui_theme import (
        ACCENT,
        BG_CARD,
        BG_PANEL,
        BG_TOP,
        BORDER,
        FG_MUTED,
        FG_TEXT,
        configure_theme,
    )
except ImportError:
    from ui_theme import (
        ACCENT,
        BG_CARD,
        BG_PANEL,
        BG_TOP,
        BORDER,
        FG_MUTED,
        FG_TEXT,
        configure_theme,
    )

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

        self.doc = SightDocument(canvas_background="#d4d8df")
        self.project_path: Path | None = None
        self.history: list[str] = []
        self.future: list[str] = []

        self.settings_path = Path(os.getenv("APPDATA", str(Path.home()))) / "WT Sight & Skin Tool" / "settings.json"
        self.settings_language = "RU"
        self.show_canvas_grid = tk.BooleanVar(value=True)
        self.show_canvas_crosshair = tk.BooleanVar(value=True)
        self.show_canvas_hints = tk.BooleanVar(value=True)
        self.save_reference_in_project = tk.BooleanVar(value=True)
        self.wt_game_path = tk.StringVar(value="")
        self.wt_user_sights_path = tk.StringVar(value="")
        self.wt_user_skins_path = tk.StringVar(value="")
        self._load_settings()
        self.doc.canvas_background = self.doc.canvas_background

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
        configure_theme(self)
        self.configure(bg=BG_TOP)

        topbar = tk.Frame(self, bg=BG_TOP, height=42, highlightbackground=BORDER, highlightthickness=1)
        topbar.pack(fill="x")
        topbar.pack_propagate(False)

        brand = tk.Label(topbar, text="WT  SIGHT TOOL", bg=BG_TOP, fg=FG_TEXT, font=("Segoe UI", 9, "bold"))
        brand.pack(side="left", padx=(12, 10), pady=8)

        file_menu = tk.Menu(self, tearoff=False, bg=BG_PANEL, fg=FG_TEXT,
                            activebackground=ACCENT, activeforeground="#ffffff",
                            relief="flat", bd=0)
        file_menu.add_command(label="Новый прицел", command=self.new_sight)
        file_menu.add_command(label="Открыть проект...", command=self.open_project)
        file_menu.add_command(label="Сохранить проект", command=self.save_project)
        file_menu.add_separator()
        file_menu.add_command(label="Импорт .blk...", command=self.import_blk)
        file_menu.add_command(label="Экспорт .blk...", command=self.export_blk)
        file_menu.add_separator()
        file_menu.add_command(label="Выход", command=self.destroy)

        file_button = tk.Menubutton(
            topbar, text="Файл", bg=BG_TOP, fg=FG_MUTED, activebackground=BG_CARD,
            activeforeground=FG_TEXT, relief="flat", bd=0, padx=10, pady=8,
            font=("Segoe UI", 9), menu=file_menu,
        )
        file_button.pack(side="left")

        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True)
        self.sight_frame = ttk.Frame(self.notebook)
        self.skin_frame = SkinEditorFrame(self.notebook)
        self.notebook.add(self.sight_frame, text="Прицел")
        self.notebook.add(self.skin_frame, text="Скины")
        style = ttk.Style(self)
        style.configure("TNotebook", tabmargins=(8, 4, 8, 0), background=BG_TOP)
        style.configure(
            "TNotebook.Tab",
            background=BG_TOP,
            foreground=FG_MUTED,
            padding=(18, 9),
            borderwidth=0,
            font=("Segoe UI", 9, "bold"),
        )
        style.map(
            "TNotebook.Tab",
            background=[("selected", BG_PANEL), ("active", BG_CARD)],
            foreground=[("selected", FG_TEXT), ("active", FG_TEXT)],
        )

        self._build_sight_ui()

        self.bind_all("<Control-KeyPress>", self._on_ctrl_keypress)
        self.bind_all("<Delete>", self._on_delete_hotkey)
        self.bind_all("<KeyPress>", self._on_tool_hotkey)

    def _on_ctrl_keypress(self, event: tk.Event) -> str | None:
        if isinstance(event.widget, (tk.Entry, ttk.Entry, tk.Spinbox, ttk.Spinbox)):
            return None
        settings_window = getattr(self, "_settings_window", None)
        if settings_window is not None:
            try:
                if event.widget.winfo_toplevel() is settings_window:
                    return None
            except tk.TclError:
                pass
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
        if code == 65:
            self._clear_selection(event)
            return "break"
        return None

    def _on_delete_hotkey(self, event: tk.Event) -> str | None:
        if isinstance(event.widget, (tk.Entry, ttk.Entry, tk.Spinbox, ttk.Spinbox)):
            return None
        settings_window = getattr(self, "_settings_window", None)
        if settings_window is not None:
            try:
                if event.widget.winfo_toplevel() is settings_window:
                    return None
            except tk.TclError:
                pass
        if self.notebook.index(self.notebook.select()) == 1:
            return None
        self.delete_selected()
        return "break"

    def _on_tool_hotkey(self, event: tk.Event) -> str | None:
        if isinstance(event.widget, (tk.Entry, ttk.Entry, tk.Spinbox, ttk.Spinbox)):
            return None
        settings_window = getattr(self, "_settings_window", None)
        if settings_window is not None:
            try:
                if event.widget.winfo_toplevel() is settings_window:
                    return None
            except tk.TclError:
                pass
        if event.state & 0x0004:
            return None
        if self.notebook.index(self.notebook.select()) == 1:
            return None
        tools = {
            "r": "ref_move",
            "l": "line",
            "c": "freehand",
            "q": "quad",
            "h": "hatch",
            "s": "select",
        }
        tool = tools.get(event.char.lower())
        if tool is None:
            return None
        self.set_tool(tool)
        return "break"

    def _clear_selection(self, _event: tk.Event | None = None) -> str:
        self.selection = None
        self.draw_canvas()
        self.update_status()
        return "break"

    def _load_settings(self) -> None:
        defaults = {
            "language": "RU",
            "canvas_background": "#d4d8df",
            "show_grid": True,
            "show_crosshair": True,
            "show_hints": True,
            "save_reference": True,
            "game_path": "",
            "user_sights_path": "",
            "user_skins_path": "",
        }
        data = defaults
        try:
            loaded = json.loads(self.settings_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = {**defaults, **loaded}
        except (OSError, json.JSONDecodeError):
            pass

        self.settings_language = str(data["language"])
        self.doc.canvas_background = str(data["canvas_background"])
        self.show_canvas_grid = tk.BooleanVar(value=bool(data["show_grid"]))
        self.show_canvas_crosshair = tk.BooleanVar(value=bool(data["show_crosshair"]))
        self.show_canvas_hints = tk.BooleanVar(value=bool(data["show_hints"]))
        self.save_reference_in_project = tk.BooleanVar(value=bool(data["save_reference"]))
        self.wt_game_path = tk.StringVar(value=str(data["game_path"]))
        self.wt_user_sights_path = tk.StringVar(value=str(data["user_sights_path"]))
        self.wt_user_skins_path = tk.StringVar(value=str(data["user_skins_path"]))

    def _save_settings(self) -> None:
        data = {
            "language": self.settings_language,
            "canvas_background": self.doc.canvas_background,
            "show_grid": self.show_canvas_grid.get(),
            "show_crosshair": self.show_canvas_crosshair.get(),
            "show_hints": self.show_canvas_hints.get(),
            "save_reference": self.save_reference_in_project.get(),
            "game_path": self.wt_game_path.get(),
            "user_sights_path": self.wt_user_sights_path.get(),
            "user_skins_path": self.wt_user_skins_path.get(),
        }
        try:
            self.settings_path.parent.mkdir(parents=True, exist_ok=True)
            self.settings_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError as exc:
            messagebox.showerror("Настройки", f"Не удалось сохранить настройки:\n{exc}")
        self._apply_settings()

    def _reset_settings(self) -> None:
        self.settings_language = "RU"
        self.doc.canvas_background = "#d4d8df"
        self.show_canvas_grid.set(True)
        self.show_canvas_crosshair.set(True)
        self.show_canvas_hints.set(True)
        self.save_reference_in_project.set(True)
        self.wt_game_path.set("")
        self.wt_user_sights_path.set("")
        self.wt_user_skins_path.set("")
        self._apply_settings()

    def _apply_settings(self) -> None:
        if hasattr(self, "canvas"):
            try:
                self.canvas.configure(bg=self.doc.canvas_background)
            except tk.TclError:
                self.doc.canvas_background = "#d4d8df"
                self.canvas.configure(bg=self.doc.canvas_background)
        if hasattr(self, "bottom_bar"):
            if self.show_canvas_hints.get():
                self.bottom_bar.pack(side="bottom", fill="x")
            else:
                self.bottom_bar.pack_forget()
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
        self.pending_points.clear()
        self._render_tool_panel()
        self.draw_canvas()

    def commit_hatch(self) -> None:
        if len(self.pending_points) < 3:
            messagebox.showwarning("Штриховка", "Поставьте минимум 3 точки контура на холсте.")
            return
        self.doc.primitives.append(
            Primitive(
                kind="hatch",
                points=list(self.pending_points),
                hatch_angle=float(self.hatch_angle_var.get()),
                hatch_spacing=max(0.025, float(self.hatch_spacing_var.get()) / 4.0),
            )
        )
        self._snapshot()
        self.pending_points.clear()
        self.update_status()
        self.draw_canvas()

    def cancel_pending_points(self) -> None:
        self.pending_points.clear()
        self.draw_canvas()

    def _on_object_list_select(self, _event: tk.Event) -> None:
        sel = self.objects_list.selection()
        if not sel:
            return
        try:
            self.selection = int(sel[0])
        except (TypeError, ValueError):
            return
        self.draw_canvas()

    def delete_selected(self) -> None:
        if self.selection is None or not (0 <= self.selection < len(self.doc.primitives)):
            return
        self.doc.primitives.pop(self.selection)
        self._snapshot()
        self.selection = None
        self.draw_canvas()
        self.update_status()

    def duplicate_selected(self) -> None:
        if self.selection is None or not (0 <= self.selection < len(self.doc.primitives)):
            return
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
            smooth_tolerance=src.smooth_tolerance,
        )
        self.doc.primitives.append(dup)
        self._snapshot()
        self.selection = len(self.doc.primitives) - 1
        self.draw_canvas()
        self.update_status()

    def move_layer(self, delta: int) -> None:
        if self.selection is None:
            return
        new_idx = self.selection + delta
        if not (0 <= new_idx < len(self.doc.primitives)):
            return
        prims = self.doc.primitives
        prims[self.selection], prims[new_idx] = prims[new_idx], prims[self.selection]
        self._snapshot()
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
                    "filled": p.filled,
                    "hatch_angle": p.hatch_angle,
                    "hatch_spacing": p.hatch_spacing,
                    "smooth_tolerance": p.smooth_tolerance,
                }
                for p in self.doc.primitives
            ],
            "reference": (
                {
                    "path": self.doc.reference.path,
                    "x": self.doc.reference.x,
                    "y": self.doc.reference.y,
                    "scale": self.doc.reference.scale,
                    "rotation": self.doc.reference.rotation,
                    "alpha": self.doc.reference.alpha,
                    "visible": self.doc.reference.visible,
                    "locked": self.doc.reference.locked,
                }
                if self.doc.reference is not None and self.save_reference_in_project.get()
                else None
            ),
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
                filled=p.get("filled", False),
                hatch_angle=p.get("hatch_angle", 45.0),
                hatch_spacing=p.get("hatch_spacing", 2.0),
                smooth_tolerance=p.get("smooth_tolerance", 0.25),
            )
            for p in data["primitives"]
        ]
        ref_data = data.get("reference")
        if ref_data is None:
            self.doc.reference = None
            self._ref_image = None
            self._ref_photo = None
        else:
            self.doc.reference = Reference(
                path=ref_data.get("path", ""),
                x=ref_data.get("x", 0.0),
                y=ref_data.get("y", 0.0),
                scale=ref_data.get("scale", 1.0),
                rotation=ref_data.get("rotation", 0.0),
                alpha=ref_data.get("alpha", 0.5),
                visible=ref_data.get("visible", True),
                locked=ref_data.get("locked", False),
            )
            self.ref_visible_var.set(self.doc.reference.visible)
            self.ref_free_move_var.set(not self.doc.reference.locked)
            self.ref_scale_var.set(self.doc.reference.scale)
            self.ref_rotation_var.set(self.doc.reference.rotation)
            self.ref_x_var.set(self.doc.reference.x)
            self.ref_y_var.set(self.doc.reference.y)
            self.ref_alpha_var.set(self.doc.reference.alpha)
            self._ref_image = None
            self._ref_photo = None
            if self.doc.reference.path:
                try:
                    self._ref_image = Image.open(self.doc.reference.path).convert("RGBA")
                except (OSError, ValueError):
                    self.doc.reference = None
                    self._ref_image = None
                    self._ref_photo = None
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
        self._snapshot()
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
        self._snapshot()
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
        self._snapshot()
        self.draw_canvas()

    def update_status(self, cursor: Point | None = None) -> None:
        count = len(self.doc.primitives)
        text = "\n".join(export_primitive_lines(self.doc)).encode("utf-8")
        pos = f" | ({cursor[0]:.1f}, {cursor[1]:.1f})" if cursor else ""
        self.status_var.set(f"Объектов: {count} | BLK: {len(text)} байт{pos}")
        self.objects_title_var.set(f"Объекты ({count})")

        for item in self.objects_list.get_children():
            self.objects_list.delete(item)
        for idx, p in enumerate(self.doc.primitives):
            kind_names = {
                "line": "Линия",
                "freehand": "Кривая",
                "quad": "Четырёхугольник",
                "hatch": "Штриховка",
            }
            self.objects_list.insert("", tk.END, iid=str(idx), values=(kind_names.get(p.kind, p.kind),))
        if self.selection is not None and 0 <= self.selection < count:
            self.objects_list.selection_set(str(self.selection))


def main() -> None:
    App().mainloop()


if __name__ == "__main__":
    main()
