from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk

try:
    from .sight_canvas import CANVAS_BOUND_X, CANVAS_BOUND_Y
except ImportError:
    from sight_canvas import CANVAS_BOUND_X, CANVAS_BOUND_Y


BG_RAIL = "#202225"
BG_PANEL = "#2b2d31"
BG_CARD = "#32353a"
BG_INPUT = "#25272b"
BORDER_CARD = "#3f4248"
FG_TEXT = "#e6edf3"
FG_MUTED = "#9aa1ac"
ACCENT = "#4b6eaf"
FONT_UI = ("Segoe UI", 9)
FONT_TITLE = ("Segoe UI", 10, "bold")
FONT_MONO = ("Consolas", 9)


class SightUIMixin:
    """Mixin providing the dark modular UI: tool rail, card-based property panels, floating overlays, and status."""

    def _card(self, parent: tk.Misc) -> tk.Frame:
        card = tk.Frame(parent, bg=BG_CARD, highlightbackground=BORDER_CARD, highlightthickness=1)
        card.pack(fill="x", padx=10, pady=5)
        return card

    def _build_sight_ui(self) -> None:
        main_area = tk.Frame(self.sight_frame, bg=BG_RAIL)
        main_area.pack(fill="both", expand=True)

        # 1. Leftmost vertical tool rail
        rail = tk.Frame(main_area, bg=BG_RAIL, width=50)
        rail.pack(side="left", fill="y")
        rail.pack_propagate(False)

        self.tool_var = tk.StringVar(value="ref_move")
        rail_tools = [
            ("ref_move", "🖼"),
            ("line", "╱"),
            ("freehand", "〰"),
            ("quad", "▢"),
            ("hatch", "▤"),
            ("select", "⬈"),
        ]
        for key, icon in rail_tools:
            tk.Radiobutton(
                rail,
                text=icon,
                value=key,
                variable=self.tool_var,
                indicatoron=False,
                bg=BG_RAIL,
                fg="#c9ced6",
                selectcolor=ACCENT,
                activebackground="#2f3237",
                activeforeground="#ffffff",
                relief="flat",
                font=("Segoe UI", 13),
                command=lambda n=key: self.set_tool(n),
            ).pack(fill="x", padx=5, pady=3, ipady=4)

        tk.Frame(rail, bg=BORDER_CARD, height=1).pack(fill="x", padx=8, pady=6)
        tk.Button(
            rail, text="↶", bg=BG_RAIL, fg="#c9ced6", activebackground="#2f3237", relief="flat", font=("Segoe UI", 12), command=self.undo
        ).pack(fill="x", padx=5, pady=2)
        tk.Button(
            rail, text="↷", bg=BG_RAIL, fg="#c9ced6", activebackground="#2f3237", relief="flat", font=("Segoe UI", 12), command=self.redo
        ).pack(fill="x", padx=5, pady=2)

        tk.Button(
            rail,
            text="⚙",
            bg=BG_RAIL,
            fg=FG_MUTED,
            activebackground="#2f3237",
            relief="flat",
            font=("Segoe UI", 12),
            command=self._show_settings_info,
        ).pack(side="bottom", fill="x", padx=5, pady=8)

        # 2. Left properties panel with cards
        self.left_panel = tk.Frame(main_area, bg=BG_PANEL, width=250, highlightbackground=BORDER_CARD, highlightthickness=1)
        self.left_panel.pack(side="left", fill="y")
        self.left_panel.pack_propagate(False)

        self.tool_panel = tk.Frame(self.left_panel, bg=BG_PANEL)
        self.tool_panel.pack(fill="both", expand=True)

        bottom_card = self._card(self.left_panel)
        bottom_card.pack_configure(side="bottom", pady=8)
        tk.Checkbutton(
            bottom_card,
            text="Магнит (только по Ctrl)",
            variable=self.snap_enabled_var,
            bg=BG_CARD,
            fg=FG_MUTED,
            selectcolor=BG_INPUT,
            activebackground=BG_CARD,
            activeforeground=FG_TEXT,
            font=FONT_UI,
            state="disabled",
        ).pack(anchor="w", padx=8, pady=(6, 4))
        ttk.Button(bottom_card, text="Экспорт .blk...", command=self.export_blk).pack(fill="x", padx=8, pady=(2, 8))

        self._render_tool_panel()

        # 3. Center canvas + floating overlays
        center_wrap = tk.Frame(main_area, bg="#232528")
        center_wrap.pack(side="left", fill="both", expand=True)

        self.canvas = tk.Canvas(center_wrap, bg=self.doc.canvas_background, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda _e: self.draw_canvas())
        self.canvas.bind("<Motion>", self.canvas_hover)
        self.canvas.bind("<ButtonPress-1>", self.canvas_left_down)
        self.canvas.bind("<B1-Motion>", self.canvas_motion)
        self.canvas.bind("<ButtonRelease-1>", self.canvas_left_up)
        self.canvas.bind("<MouseWheel>", self.canvas_zoom)
        self.canvas.bind("<ButtonPress-2>", self.select_nearest_object)
        self.canvas.bind("<ButtonPress-3>", self.canvas_pan_start)
        self.canvas.bind("<B3-Motion>", self.canvas_pan)

        # Floating top-left quick buttons on canvas
        tl_box = tk.Frame(center_wrap, bg=BG_CARD, highlightbackground=BORDER_CARD, highlightthickness=1)
        tl_box.place(x=12, y=12, anchor="nw")
        tk.Button(
            tl_box, text="⌖", bg=BG_CARD, fg=FG_TEXT, activebackground="#3f434a", relief="flat", width=3, command=self._reset_view
        ).pack(side="left", padx=2, pady=2)
        tk.Button(
            tl_box, text="👁", bg=BG_CARD, fg=FG_TEXT, activebackground="#3f434a", relief="flat", width=3, command=self._toggle_ref_visibility
        ).pack(side="left", padx=2, pady=2)

        # Floating top-right Objects panel
        obj_card = tk.Frame(center_wrap, bg=BG_PANEL, width=210, highlightbackground=BORDER_CARD, highlightthickness=1)
        obj_card.place(relx=1.0, rely=0.0, x=-12, y=12, anchor="ne")

        self.objects_title_var = tk.StringVar(value="Объекты (0)")
        tk.Label(obj_card, textvariable=self.objects_title_var, bg=BG_PANEL, fg=FG_TEXT, font=FONT_TITLE).pack(
            anchor="w", padx=10, pady=(8, 4)
        )

        self.objects_list = tk.Listbox(
            obj_card,
            height=9,
            bg=BG_INPUT,
            fg=FG_TEXT,
            selectbackground=ACCENT,
            relief="flat",
            highlightthickness=0,
            font=FONT_MONO,
        )
        self.objects_list.pack(fill="both", expand=True, padx=8, pady=4)
        self.objects_list.bind("<<ListboxSelect>>", self._on_object_list_select)

        obj_btns = tk.Frame(obj_card, bg=BG_PANEL)
        obj_btns.pack(fill="x", padx=8, pady=(2, 4))
        ttk.Button(obj_btns, text="↑", width=3, command=lambda: self.move_layer(-1)).pack(side="left", padx=1)
        ttk.Button(obj_btns, text="↓", width=3, command=lambda: self.move_layer(1)).pack(side="left", padx=1)
        ttk.Button(obj_btns, text="Удалить", command=self.delete_selected).pack(side="right", fill="x", expand=True, padx=(4, 0))
        ttk.Button(obj_card, text="Очистить", command=self.new_sight).pack(fill="x", padx=8, pady=(0, 8))

        # Floating bottom-center hints pill
        hint_pill = tk.Frame(center_wrap, bg=BG_CARD, highlightbackground=BORDER_CARD, highlightthickness=1)
        hint_pill.place(relx=0.5, rely=1.0, y=-10, anchor="s")
        tk.Label(
            hint_pill,
            text="[ПКМ] Холст  |  [СКМ] Ближайший  |  [ЛКМ] Рисовать  |  [Ctrl] Магнит  |  [Колёсико] Зум  |  [Ctrl+Z/Y] Отмена/Повтор",
            bg=BG_CARD,
            fg=FG_MUTED,
            font=("Segoe UI", 8),
        ).pack(padx=10, pady=4)

        # Floating bottom-right object count & BLK size
        stat_pill = tk.Frame(center_wrap, bg=BG_CARD, highlightbackground=BORDER_CARD, highlightthickness=1)
        stat_pill.place(relx=1.0, rely=1.0, x=-12, y=-10, anchor="se")
        self.status_var = tk.StringVar(value="Объектов: 0 | BLK: 0 Б")
        tk.Label(
            stat_pill,
            textvariable=self.status_var,
            bg=BG_CARD,
            fg=FG_TEXT,
            font=FONT_MONO,
        ).pack(padx=8, pady=4)

        self.draw_canvas()

    def _render_tool_panel(self) -> None:
        for child in self.tool_panel.winfo_children():
            child.destroy()

        titles = {
            "line": ("ЛИНИИ", "Зажмите и тяните, чтобы создать линию."),
            "freehand": ("КРИВАЯ", "Зажмите и рисуйте произвольную линию."),
            "quad": ("ЧЕТЫРЁХУГОЛЬНИКИ", "Поставьте 4 точки кликами ЛКМ."),
            "hatch": ("ШТРИХОВКА", "Поставьте мин. 3 точки и нажмите «Создать»."),
            "select": ("ВЫБОР", "Кликните по объекту для выбора/перетаскивания."),
            "ref_move": ("РЕФЕРЕНС", "Настройте и перетаскивайте картинку по холсту."),
        }
        title, hint = titles.get(self.tool, ("ИНСТРУМЕНТ", ""))
        tk.Label(self.tool_panel, text=title, bg=BG_PANEL, fg="#ffffff", font=FONT_TITLE).pack(anchor="w", padx=12, pady=(12, 2))
        tk.Label(self.tool_panel, text=hint, bg=BG_PANEL, fg=FG_MUTED, font=FONT_UI, wraplength=220, justify="left").pack(
            anchor="w", padx=12, pady=(0, 6)
        )

        if self.tool == "ref_move":
            c1 = self._card(self.tool_panel)
            ttk.Button(c1, text="Выбрать файл", command=self.import_reference).pack(fill="x", padx=8, pady=8)

            c2 = self._card(self.tool_panel)
            row_scale = tk.Frame(c2, bg=BG_CARD)
            row_scale.pack(fill="x", padx=8, pady=(6, 2))
            tk.Label(row_scale, text="Размер:", bg=BG_CARD, fg=FG_TEXT, font=FONT_UI).pack(side="left")
            tk.Spinbox(
                row_scale, from_=0.1, to=5.0, increment=0.1, textvariable=self.ref_scale_var, width=7,
                bg=BG_INPUT, fg=FG_TEXT, buttonbackground=BG_CARD, relief="flat", font=FONT_MONO, command=self._sync_ref_controls
            ).pack(side="right")

            row_rot = tk.Frame(c2, bg=BG_CARD)
            row_rot.pack(fill="x", padx=8, pady=2)
            tk.Label(row_rot, text="Поворот:", bg=BG_CARD, fg=FG_TEXT, font=FONT_UI).pack(side="left")
            tk.Spinbox(
                row_rot, from_=-180, to=180, increment=5, textvariable=self.ref_rotation_var, width=7,
                bg=BG_INPUT, fg=FG_TEXT, buttonbackground=BG_CARD, relief="flat", font=FONT_MONO, command=self._sync_ref_controls
            ).pack(side="right")

            tk.Label(c2, text="Смещение (X / Y):", bg=BG_CARD, fg=FG_TEXT, font=FONT_UI).pack(anchor="w", padx=8, pady=(4, 2))
            row_xy = tk.Frame(c2, bg=BG_CARD)
            row_xy.pack(fill="x", padx=8, pady=(0, 6))
            tk.Spinbox(
                row_xy, from_=-100, to=100, increment=0.5, textvariable=self.ref_x_var, width=8,
                bg=BG_INPUT, fg=FG_TEXT, buttonbackground=BG_CARD, relief="flat", font=FONT_MONO, command=self._sync_ref_controls
            ).pack(side="left")
            tk.Spinbox(
                row_xy, from_=-100, to=100, increment=0.5, textvariable=self.ref_y_var, width=8,
                bg=BG_INPUT, fg=FG_TEXT, buttonbackground=BG_CARD, relief="flat", font=FONT_MONO, command=self._sync_ref_controls
            ).pack(side="right")

            tk.Checkbutton(
                c2, text="Свободное перемещение", variable=self.ref_free_move_var, bg=BG_CARD, fg=FG_TEXT,
                selectcolor=BG_INPUT, activebackground=BG_CARD, font=FONT_UI, command=self._sync_ref_controls
            ).pack(anchor="w", padx=6, pady=2)
            tk.Checkbutton(
                c2, text="Показывать референс", variable=self.ref_visible_var, bg=BG_CARD, fg=FG_TEXT,
                selectcolor=BG_INPUT, activebackground=BG_CARD, font=FONT_UI, command=self._sync_ref_controls
            ).pack(anchor="w", padx=6, pady=(0, 6))

            ref_btns = tk.Frame(c2, bg=BG_CARD)
            ref_btns.pack(fill="x", padx=8, pady=(0, 8))
            ttk.Button(ref_btns, text="В центр", command=self.reset_reference_position).pack(side="left", fill="x", expand=True, padx=(0, 2))
            ttk.Button(ref_btns, text="Убрать", command=self.clear_reference).pack(side="left", fill="x", expand=True, padx=(2, 0))

        elif self.tool == "line":
            c = self._card(self.tool_panel)
            ttk.Button(c, text="Горизонтальная линия", command=lambda: self.add_axis_line(horizontal=True)).pack(fill="x", padx=8, pady=(8, 3))
            ttk.Button(c, text="Вертикальная линия", command=lambda: self.add_axis_line(horizontal=False)).pack(fill="x", padx=8, pady=(3, 8))

        elif self.tool == "freehand":
            c = self._card(self.tool_panel)
            tk.Label(c, text="Упрощение линий:", bg=BG_CARD, fg=FG_TEXT, font=FONT_UI).pack(anchor="w", padx=8, pady=(6, 0))
            ttk.Scale(c, from_=0.05, to=2.0, variable=self.smooth_tolerance_var, orient="horizontal").pack(fill="x", padx=8, pady=(2, 8))

        elif self.tool == "quad":
            c = self._card(self.tool_panel)
            ttk.Button(c, text="Сбросить точки", command=self.cancel_pending_points).pack(fill="x", padx=8, pady=8)

        elif self.tool == "hatch":
            c = self._card(self.tool_panel)
            row_ha = tk.Frame(c, bg=BG_CARD)
            row_ha.pack(fill="x", padx=8, pady=(8, 2))
            tk.Label(row_ha, text="Угол:", bg=BG_CARD, fg=FG_TEXT, font=FONT_UI).pack(side="left")
            tk.Spinbox(
                row_ha, from_=-180, to=180, increment=5, textvariable=self.hatch_angle_var, width=7,
                bg=BG_INPUT, fg=FG_TEXT, buttonbackground=BG_CARD, relief="flat", font=FONT_MONO, command=self.draw_canvas
            ).pack(side="right")

            row_hs = tk.Frame(c, bg=BG_CARD)
            row_hs.pack(fill="x", padx=8, pady=2)
            tk.Label(row_hs, text="Плотность (шаг):", bg=BG_CARD, fg=FG_TEXT, font=FONT_UI).pack(side="left")
            tk.Spinbox(
                row_hs, from_=0.1, to=20.0, increment=0.1, textvariable=self.hatch_spacing_var, width=7,
                bg=BG_INPUT, fg=FG_TEXT, buttonbackground=BG_CARD, relief="flat", font=FONT_MONO, command=self.draw_canvas
            ).pack(side="right")

            hatch_btns = tk.Frame(c, bg=BG_CARD)
            hatch_btns.pack(fill="x", padx=8, pady=(6, 8))
            ttk.Button(hatch_btns, text="Создать", command=self.commit_hatch).pack(side="left", fill="x", expand=True, padx=(0, 2))
            ttk.Button(hatch_btns, text="Отмена", command=self.cancel_pending_points).pack(side="left", fill="x", expand=True, padx=(2, 0))

        elif self.tool == "select":
            c = self._card(self.tool_panel)
            ttk.Button(c, text="Дублировать (Ctrl+D)", command=self.duplicate_selected).pack(fill="x", padx=8, pady=(8, 3))
            ttk.Button(c, text="Удалить (Del)", command=self.delete_selected).pack(fill="x", padx=8, pady=(3, 8))

        opacity_box = self._card(self.tool_panel)
        tk.Label(opacity_box, text="Непрозрачность картинки", bg=BG_CARD, fg=FG_TEXT, font=FONT_UI).pack(anchor="w", padx=8, pady=(6, 2))
        alpha_scale = tk.Scale(
            opacity_box,
            from_=0.0,
            to=1.0,
            resolution=0.01,
            orient="horizontal",
            variable=self.ref_alpha_var,
            showvalue=False,
            bg=BG_CARD,
            fg=FG_TEXT,
            troughcolor="#4b4e54",
            activebackground="#ef4444",
            highlightthickness=0,
            bd=0,
            command=lambda _v: self._sync_ref_controls(),
        )
        alpha_scale.pack(fill="x", padx=8, pady=(0, 8))
        alpha_scale.bind("<Button-1>", lambda e, s=alpha_scale: self._jump_scale_to_click(e, s))

    def _jump_scale_to_click(self, event: tk.Event, scale: tk.Scale) -> None:
        w = max(1, scale.winfo_width())
        ratio = max(0.0, min(1.0, event.x / w))
        self.ref_alpha_var.set(round(ratio, 2))
        self._sync_ref_controls()

    def _reset_view(self) -> None:
        self.canvas_scale = 7.0
        self.offset_x = 0.0
        self.offset_y = 0.0
        self.draw_canvas()

    def _toggle_ref_visibility(self) -> None:
        self.ref_visible_var.set(not self.ref_visible_var.get())
        self._sync_ref_controls()

    def _show_settings_info(self) -> None:
        messagebox.showinfo(
            "Настройки и управление",
            "ЛКМ — рисование / перетаскивание\n"
            "ПКМ — панорамирование холста\n"
            "СКМ — выбор ближайшего объекта\n"
            "Ctrl — магнитная привязка\n"
            "Колёсико — масштаб",
        )

    def add_axis_line(self, horizontal: bool) -> None:
        self._snapshot()
        from .models import Primitive
        pts = [(-CANVAS_BOUND_X, 0.0), (CANVAS_BOUND_X, 0.0)] if horizontal else [(0.0, -CANVAS_BOUND_Y), (0.0, CANVAS_BOUND_Y)]
        self.doc.primitives.append(Primitive(kind="line", points=pts))
        self.update_status()
        self.draw_canvas()
