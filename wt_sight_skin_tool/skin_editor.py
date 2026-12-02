from __future__ import annotations

from collections import deque
from pathlib import Path
import shutil
import tkinter as tk
from tkinter import colorchooser, filedialog, messagebox, simpledialog, ttk
from PIL import Image, ImageDraw, ImageTk

try:
    from .dagor import update_replace_tex_in_blk
    from .ui_theme import BG_CARD, BG_INPUT, BG_PANEL, BG_RAIL, BORDER, FG_MUTED, FG_TEXT
except ImportError:
    from dagor import update_replace_tex_in_blk
    from ui_theme import BG_CARD, BG_INPUT, BG_PANEL, BG_RAIL, BORDER, FG_MUTED, FG_TEXT


SUPPORTED_TEX_EXTS = {".dds", ".tga", ".png", ".jpg", ".jpeg", ".bmp"}


def _hex_to_rgba(hex_color: str, alpha: int) -> tuple[int, int, int, int]:
    h = hex_color.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    if len(h) != 6:
        return (216, 75, 75, alpha)
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), alpha)


def flood_fill(image: Image.Image, start_x: int, start_y: int, fill_rgba: tuple[int, int, int, int], tolerance: int = 24) -> None:
    """In-place 4-connected flood fill on an RGBA Pillow image."""
    w, h = image.size
    if not (0 <= start_x < w and 0 <= start_y < h):
        return
    pixels = image.load()
    target = pixels[start_x, start_y]
    if target == fill_rgba:
        return

    def _match(c: tuple[int, int, int, int]) -> bool:
        return (
            abs(c[0] - target[0]) <= tolerance
            and abs(c[1] - target[1]) <= tolerance
            and abs(c[2] - target[2]) <= tolerance
            and abs(c[3] - target[3]) <= tolerance
        )

    queue = deque([(start_x, start_y)])
    visited = {(start_x, start_y)}
    while queue:
        x, y = queue.popleft()
        pixels[x, y] = fill_rgba
        for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if 0 <= nx < w and 0 <= ny < h and (nx, ny) not in visited:
                if _match(pixels[nx, ny]):
                    visited.add((nx, ny))
                    queue.append((nx, ny))


class SkinEditorFrame(ttk.Frame):
    """2D skin texture editor with layers/textures list, drawing tools, zoom/pan, undo/redo, and UserSkins export."""

    def __init__(self, master: tk.Misc) -> None:
        super().__init__(master)
        self.skin_dir: Path | None = None
        self.blk_path: Path | None = None
        self.blk_text: str = ""
        self.textures: dict[str, Image.Image] = {}
        self.modified_textures: set[str] = set()
        self.active_tex_name: str | None = None

        self.undo_stack: list[Image.Image] = []
        self.redo_stack: list[Image.Image] = []

        self.skin_tool = tk.StringVar(value="brush")
        self.brush_size = tk.IntVar(value=14)
        self.brush_alpha = tk.IntVar(value=255)
        self.brush_color = tk.StringVar(value="#d84b4b")

        self.zoom = 1.0
        self.offset_x = 20.0
        self.offset_y = 20.0
        self._pan_start: tuple[int, int] | None = None
        self._shape_start: tuple[int, int] | None = None
        self._last_pt: tuple[int, int] | None = None
        self._preview_id: int | None = None
        self._photo: ImageTk.PhotoImage | None = None

        self._build_ui()

    def _build_ui(self) -> None:
        left = tk.Frame(self, width=244, bg=BG_PANEL, highlightbackground=BORDER, highlightthickness=1)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)

        ttk.Button(left, text="Открыть папку скина...", command=self.import_skin_folder).pack(fill="x", padx=10, pady=(10, 2))
        ttk.Button(left, text="Импорт текстуры...", command=self.import_single_texture).pack(fill="x", padx=10, pady=2)
        ttk.Button(left, text="Экспорт скина...", command=self.export_skin).pack(fill="x", padx=10, pady=(2, 8))

        ttk.Label(left, text="ТЕКСТУРЫ СКИНА", font=("Segoe UI", 8, "bold"), foreground=FG_MUTED).pack(anchor="w", padx=10)
        self.tex_list = tk.Listbox(
            left,
            height=6,
            bg=BG_INPUT,
            fg=FG_TEXT,
            selectbackground="#5b8def",
            selectforeground="#ffffff",
            relief="flat",
            highlightbackground=BORDER,
            highlightthickness=1,
            font=("Segoe UI", 9),
        )
        self.tex_list.pack(fill="x", padx=10, pady=(4, 8))
        self.tex_list.bind("<<ListboxSelect>>", self._on_select_texture)

        ttk.Label(left, text="ИНСТРУМЕНТЫ", font=("Segoe UI", 8, "bold"), foreground=FG_MUTED).pack(anchor="w", padx=10)
        tools = [
            ("brush", "Кисть"),
            ("eraser", "Ластик"),
            ("line", "Линия"),
            ("rect", "Прямоугольник"),
            ("ellipse", "Эллипс"),
            ("fill", "Заливка"),
            ("eyedropper", "Пипетка"),
        ]
        for key, label in tools:
            ttk.Radiobutton(left, text=label, value=key, variable=self.skin_tool).pack(anchor="w", padx=10)

        ttk.Label(left, text="Размер:", foreground=FG_MUTED).pack(anchor="w", padx=10, pady=(8, 0))
        ttk.Scale(left, from_=1, to=100, variable=self.brush_size, orient="horizontal").pack(fill="x", padx=10)

        ttk.Label(left, text="Непрозрачность (Alpha):", foreground=FG_MUTED).pack(anchor="w", padx=10, pady=(6, 0))
        ttk.Scale(left, from_=1, to=255, variable=self.brush_alpha, orient="horizontal").pack(fill="x", padx=10)

        color_row = ttk.Frame(left)
        color_row.pack(fill="x", padx=10, pady=(8, 4))
        ttk.Entry(color_row, textvariable=self.brush_color, width=10).pack(side="left", fill="x", expand=True)
        ttk.Button(color_row, text="Цвет...", command=self._pick_color).pack(side="left", padx=(4, 0))

        hist_row = ttk.Frame(left)
        hist_row.pack(fill="x", padx=10, pady=(6, 2))
        ttk.Button(hist_row, text="Отменить", command=self.undo).pack(side="left", fill="x", expand=True, padx=(0, 2))
        ttk.Button(hist_row, text="Повторить", command=self.redo).pack(side="left", fill="x", expand=True, padx=(2, 0))

        self.info_var = tk.StringVar(value="Текстура не загружена")
        ttk.Label(left, textvariable=self.info_var, wraplength=210, foreground=FG_MUTED).pack(anchor="w", padx=10, pady=(8, 0))

        self.canvas = tk.Canvas(self, bg="#15181d", highlightthickness=0)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.canvas.bind("<ButtonPress-1>", self._on_left_down)
        self.canvas.bind("<B1-Motion>", self._on_left_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_left_up)
        self.canvas.bind("<MouseWheel>", self._on_zoom)
        self.canvas.bind("<ButtonPress-2>", self._on_pan_start)
        self.canvas.bind("<B2-Motion>", self._on_pan_move)
        self.canvas.bind("<ButtonPress-3>", self._on_pan_start)
        self.canvas.bind("<B3-Motion>", self._on_pan_move)

    @property
    def active_image(self) -> Image.Image | None:
        if self.active_tex_name is None:
            return None
        return self.textures.get(self.active_tex_name)

    def _pick_color(self) -> None:
        chosen = colorchooser.askcolor(color=self.brush_color.get(), title="Выбор цвета")
        if chosen and chosen[1]:
            self.brush_color.set(chosen[1])

    def import_skin_folder(self, initial_dir: str | None = None) -> None:
        folder = filedialog.askdirectory(initialdir=initial_dir, title="Выберите папку скина (UserSkins/...)")
        if not folder:
            return
        path = Path(folder)
        self.skin_dir = path
        self.textures.clear()
        self.modified_textures.clear()
        self.tex_list.delete(0, tk.END)
        self.blk_path = None
        self.blk_text = ""

        blk_files = list(path.glob("*.blk"))
        if blk_files:
            self.blk_path = blk_files[0]
            self.blk_text = self.blk_path.read_text(encoding="utf-8-sig", errors="replace")

        for item in sorted(path.iterdir()):
            if item.is_file() and item.suffix.lower() in SUPPORTED_TEX_EXTS:
                try:
                    img = Image.open(item).convert("RGBA")
                    self.textures[item.name] = img
                    self.tex_list.insert(tk.END, item.name)
                except Exception:
                    continue

        if not self.textures:
            messagebox.showwarning("Скины", "В выбранной папке не удалось загрузить текстуры (.dds/.tga/.png).")
            return

        self.tex_list.selection_set(0)
        self._select_texture_by_name(self.tex_list.get(0))

    def import_single_texture(self) -> None:
        filename = filedialog.askopenfilename(
            filetypes=[("Textures", "*.dds *.tga *.png *.jpg *.jpeg *.bmp")]
        )
        if not filename:
            return
        path = Path(filename)
        try:
            img = Image.open(path).convert("RGBA")
        except Exception as exc:
            messagebox.showerror("Ошибка текстуры", f"Не удалось открыть {path.name}:\n{exc}")
            return
        self.textures[path.name] = img
        if path.name not in self.tex_list.get(0, tk.END):
            self.tex_list.insert(tk.END, path.name)
        idx = list(self.tex_list.get(0, tk.END)).index(path.name)
        self.tex_list.selection_clear(0, tk.END)
        self.tex_list.selection_set(idx)
        self._select_texture_by_name(path.name)

    def _on_select_texture(self, _event: tk.Event) -> None:
        sel = self.tex_list.curselection()
        if not sel:
            return
        self._select_texture_by_name(self.tex_list.get(sel[0]))

    def _select_texture_by_name(self, name: str) -> None:
        self.active_tex_name = name
        self.undo_stack.clear()
        self.redo_stack.clear()
        img = self.active_image
        if img is not None:
            self.zoom = min(1.0, 720 / max(img.width, img.height))
            self.offset_x = 20.0
            self.offset_y = 20.0
            self.info_var.set(f"{name}\n{img.width}x{img.height} px")
        self.redraw()

    def _push_undo(self) -> None:
        img = self.active_image
        if img is None:
            return
        self.undo_stack.append(img.copy())
        if len(self.undo_stack) > 25:
            self.undo_stack.pop(0)
        self.redo_stack.clear()

    def undo(self) -> None:
        if not self.undo_stack or self.active_tex_name is None:
            return
        current = self.textures[self.active_tex_name]
        self.redo_stack.append(current.copy())
        self.textures[self.active_tex_name] = self.undo_stack.pop()
        self.redraw()

    def redo(self) -> None:
        if not self.redo_stack or self.active_tex_name is None:
            return
        current = self.textures[self.active_tex_name]
        self.undo_stack.append(current.copy())
        self.textures[self.active_tex_name] = self.redo_stack.pop()
        self.redraw()

    def _to_image_coords(self, event: tk.Event) -> tuple[int, int]:
        ix = int((event.x - self.offset_x) / self.zoom)
        iy = int((event.y - self.offset_y) / self.zoom)
        return ix, iy

    def _on_left_down(self, event: tk.Event) -> None:
        img = self.active_image
        if img is None or self.active_tex_name is None:
            return
        ix, iy = self._to_image_coords(event)
        tool = self.skin_tool.get()

        if tool == "eyedropper":
            if 0 <= ix < img.width and 0 <= iy < img.height:
                r, g, b, _a = img.getpixel((ix, iy))
                self.brush_color.set(f"#{r:02x}{g:02x}{b:02x}")
            return

        if tool == "fill":
            self._push_undo()
            rgba = _hex_to_rgba(self.brush_color.get(), self.brush_alpha.get())
            flood_fill(img, ix, iy, rgba)
            self.modified_textures.add(self.active_tex_name)
            self.redraw()
            return

        self._push_undo()
        if tool in {"line", "rect", "ellipse"}:
            self._shape_start = (ix, iy)
            return

        self._last_pt = (ix, iy)
        self._draw_stroke_segment(img, (ix, iy), (ix, iy), tool)
        self.modified_textures.add(self.active_tex_name)
        self.redraw()

    def _on_left_drag(self, event: tk.Event) -> None:
        img = self.active_image
        if img is None or self.active_tex_name is None:
            return
        ix, iy = self._to_image_coords(event)
        tool = self.skin_tool.get()

        if tool in {"line", "rect", "ellipse"} and self._shape_start is not None:
            self.redraw()
            sx1 = self.offset_x + self._shape_start[0] * self.zoom
            sy1 = self.offset_y + self._shape_start[1] * self.zoom
            sx2 = self.offset_x + ix * self.zoom
            sy2 = self.offset_y + iy * self.zoom
            color = self.brush_color.get()
            if tool == "line":
                self.canvas.create_line(sx1, sy1, sx2, sy2, fill=color, width=max(1, int(self.brush_size.get() * self.zoom)))
            elif tool == "rect":
                self.canvas.create_rectangle(sx1, sy1, sx2, sy2, outline=color, width=2)
            elif tool == "ellipse":
                self.canvas.create_oval(sx1, sy1, sx2, sy2, outline=color, width=2)
            return

        if tool in {"brush", "eraser"} and self._last_pt is not None:
            self._draw_stroke_segment(img, self._last_pt, (ix, iy), tool)
            self._last_pt = (ix, iy)
            self.modified_textures.add(self.active_tex_name)
            self.redraw()

    def _on_left_up(self, event: tk.Event) -> None:
        img = self.active_image
        if img is None or self.active_tex_name is None:
            return
        tool = self.skin_tool.get()
        if tool in {"line", "rect", "ellipse"} and self._shape_start is not None:
            ix, iy = self._to_image_coords(event)
            x1, y1 = self._shape_start
            x2, y2 = ix, iy
            overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
            draw = ImageDraw.Draw(overlay)
            rgba = _hex_to_rgba(self.brush_color.get(), self.brush_alpha.get())
            w = max(1, self.brush_size.get())
            if tool == "line":
                draw.line([(x1, y1), (x2, y2)], fill=rgba, width=w)
            elif tool == "rect":
                box = (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))
                draw.rectangle(box, outline=rgba, width=w)
            elif tool == "ellipse":
                box = (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))
                draw.ellipse(box, outline=rgba, width=w)
            img.alpha_composite(overlay)
            self.modified_textures.add(self.active_tex_name)
            self._shape_start = None
            self.redraw()
        self._last_pt = None

    def _draw_stroke_segment(self, img: Image.Image, p1: tuple[int, int], p2: tuple[int, int], tool: str) -> None:
        size = max(1, self.brush_size.get())
        r = size / 2
        if tool == "eraser":
            draw = ImageDraw.Draw(img)
            draw.line([p1, p2], fill=(0, 0, 0, 0), width=size)
            draw.ellipse((p2[0] - r, p2[1] - r, p2[0] + r, p2[1] + r), fill=(0, 0, 0, 0))
        else:
            overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
            draw = ImageDraw.Draw(overlay)
            rgba = _hex_to_rgba(self.brush_color.get(), self.brush_alpha.get())
            draw.line([p1, p2], fill=rgba, width=size)
            draw.ellipse((p2[0] - r, p2[1] - r, p2[0] + r, p2[1] + r), fill=rgba)
            img.alpha_composite(overlay)

    def _on_zoom(self, event: tk.Event) -> None:
        if self.active_image is None:
            return
        old = self.zoom
        self.zoom *= 1.15 if event.delta > 0 else 0.87
        self.zoom = max(0.05, min(16.0, self.zoom))
        self.offset_x = event.x - (event.x - self.offset_x) * (self.zoom / old)
        self.offset_y = event.y - (event.y - self.offset_y) * (self.zoom / old)
        self.redraw()

    def _on_pan_start(self, event: tk.Event) -> None:
        self._pan_start = (event.x, event.y)

    def _on_pan_move(self, event: tk.Event) -> None:
        if self._pan_start is None:
            return
        self.offset_x += event.x - self._pan_start[0]
        self.offset_y += event.y - self._pan_start[1]
        self._pan_start = (event.x, event.y)
        self.redraw()

    def redraw(self) -> None:
        self.canvas.delete("all")
        img = self.active_image
        if img is None:
            return
        disp_w = max(1, int(img.width * self.zoom))
        disp_h = max(1, int(img.height * self.zoom))
        resized = img.resize((disp_w, disp_h), Image.Resampling.NEAREST if self.zoom >= 2 else Image.Resampling.BILINEAR)
        self._photo = ImageTk.PhotoImage(resized)
        self.canvas.create_image(self.offset_x, self.offset_y, anchor="nw", image=self._photo)

    def export_skin(self) -> str | None:
        if not self.textures:
            messagebox.showwarning("Экспорт скина", "Сначала импортируйте скин или текстуру.")
            return None

        target_dir_str = filedialog.askdirectory(
            initialdir=str(self.skin_dir.parent) if self.skin_dir else None,
            title="Выберите папку для экспорта скина (например UserSkins/my_skin)",
        )
        if not target_dir_str:
            return None
        target_dir = Path(target_dir_str)
        if target_dir.name.lower().startswith("template_"):
            if not messagebox.askyesno(
                "Предупреждение",
                "Вы пытаетесь экспортировать прямо в папку шаблона template_*.\n"
                "Рекомендуется создать новую папку скина. Продолжить?",
            ):
                return None

        target_dir.mkdir(parents=True, exist_ok=True)
        blk_content = self.blk_text

        for name, img in self.textures.items():
            src_path = (self.skin_dir / name) if self.skin_dir else None
            if name in self.modified_textures or src_path is None or not src_path.exists():
                out_name = Path(name).with_suffix(".tga").name
                out_path = target_dir / out_name
                if out_path.exists():
                    shutil.copy2(out_path, out_path.with_suffix(out_path.suffix + ".bak"))
                img.save(out_path, format="TGA")
                if blk_content and out_name.lower() != name.lower():
                    blk_content = update_replace_tex_in_blk(blk_content, name, out_name)
            else:
                out_path = target_dir / name
                if src_path.resolve() != out_path.resolve():
                    if out_path.exists():
                        shutil.copy2(out_path, out_path.with_suffix(out_path.suffix + ".bak"))
                    shutil.copy2(src_path, out_path)

        if self.blk_path is not None and blk_content:
            out_blk = target_dir / self.blk_path.name
            if out_blk.exists():
                shutil.copy2(out_blk, out_blk.with_suffix(out_blk.suffix + ".bak"))
            out_blk.write_text(blk_content, encoding="utf-8")

        messagebox.showinfo("Экспорт скина", f"Скин успешно экспортирован в:\n{target_dir}")
        return str(target_dir)
