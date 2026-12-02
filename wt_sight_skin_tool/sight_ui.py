from __future__ import annotations

import tkinter as tk
from tkinter import colorchooser, filedialog, messagebox, ttk

try:
    from .sight_canvas import CANVAS_BOUND_X, CANVAS_BOUND_Y
    from .ui_theme import (
        ACCENT,
        ACCENT_HOVER,
        BG_CARD,
        BG_INPUT,
        BG_MAIN,
        BG_PANEL,
        BG_RAIL,
        BORDER,
        DANGER,
        FG_MUTED,
        FG_TEXT,
        FONT_MONO,
        FONT_TITLE,
        FONT_UI,
        make_icon_button,
    )
except ImportError:
    from sight_canvas import CANVAS_BOUND_X, CANVAS_BOUND_Y
    from ui_theme import (
        ACCENT,
        ACCENT_HOVER,
        BG_CARD,
        BG_INPUT,
        BG_MAIN,
        BG_PANEL,
        BG_RAIL,
        BORDER,
        DANGER,
        FG_MUTED,
        FG_TEXT,
        FONT_MONO,
        FONT_TITLE,
        FONT_UI,
        make_icon_button,
    )


class SightUIMixin:
    """Dark modular UI mixin: tool rail, scrollable card-based properties, canvas overlays, objects list, and status bar."""

    def _card(self, parent: tk.Misc, title: str | None = None) -> tk.Frame:
        card = tk.Frame(parent, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
        card.pack(fill="x", padx=10, pady=5)
        if title:
            tk.Label(card, text=title, bg=BG_CARD, fg=FG_MUTED, font=("Segoe UI", 8, "bold")).pack(
                anchor="w", padx=8, pady=(6, 2)
            )
        return card

    def _build_sight_ui(self) -> None:
        main_area = tk.Frame(self.sight_frame, bg=BG_MAIN)
        main_area.pack(fill="both", expand=True)

        # 1. Leftmost vertical tool rail
        rail = tk.Frame(main_area, bg=BG_RAIL, width=52)
        rail.pack(side="left", fill="y")
        rail.pack_propagate(False)

        self.tool_var = tk.StringVar(value="ref_move")
        rail_tools = [
            ("ref_move", "\ue91b"),
            ("line", "\ue8f1"),
            ("freehand", "\ue70f"),
            ("quad", "\ue739"),
            ("hatch", "\ue80a"),
            ("select", "\ue8b2"),
        ]
        for key, icon in rail_tools:
            button = tk.Radiobutton(
                rail,
                text=icon,
                value=key,
                variable=self.tool_var,
                indicatoron=False,
                bg=BG_RAIL,
                fg=FG_MUTED,
                selectcolor=ACCENT,
                activebackground=BG_CARD,
                activeforeground=FG_TEXT,
                relief="flat",
                borderwidth=0,
                highlightthickness=0,
                cursor="hand2",
                font=("Segoe Fluent Icons", 13),
                command=lambda n=key: self.set_tool(n),
            )
            button.pack(fill="x", padx=6, pady=3, ipady=5)
            button.bind("<Enter>", lambda e, b=button: b.configure(bg=BG_CARD))
            button.bind("<Leave>", lambda e, b=button: b.configure(bg=BG_RAIL) if b.cget("value") != self.tool else None)

        tk.Frame(rail, bg=BORDER, height=1).pack(fill="x", padx=8, pady=6)
        tk.Button(
            rail, text="\ue7a7", bg=BG_RAIL, fg=FG_MUTED, activebackground=BG_CARD,
            relief="flat", borderwidth=0, cursor="hand2", font=("Segoe Fluent Icons", 12), command=self.undo
        ).pack(fill="x", padx=6, pady=2, ipady=4)
        tk.Button(
            rail, text="\ue7a6", bg=BG_RAIL, fg=FG_MUTED, activebackground=BG_CARD,
            relief="flat", borderwidth=0, cursor="hand2", font=("Segoe Fluent Icons", 12), command=self.redo
        ).pack(fill="x", padx=6, pady=2, ipady=4)

        tk.Button(
            rail,
            text="\ue713",
            bg=BG_RAIL,
            fg=FG_MUTED,
            activebackground=BG_CARD,
            relief="flat",
            borderwidth=0,
            cursor="hand2",
            font=("Segoe Fluent Icons", 12),
            command=self._show_settings_info,
        ).pack(side="bottom", fill="x", padx=6, pady=8, ipady=4)

        # 2. Left scrollable properties panel
        self.left_panel = tk.Frame(main_area, bg=BG_PANEL, width=256, highlightbackground=BORDER, highlightthickness=1)
        self.left_panel.pack(side="left", fill="y")
        self.left_panel.pack_propagate(False)

        panel_canvas = tk.Canvas(self.left_panel, bg=BG_PANEL, highlightthickness=0)
        panel_scroll = ttk.Scrollbar(self.left_panel, orient="vertical", command=panel_canvas.yview)
        panel_canvas.configure(yscrollcommand=panel_scroll.set)
        panel_scroll.pack(side="right", fill="y")
        panel_canvas.pack(side="left", fill="both", expand=True)

        self.tool_panel = tk.Frame(panel_canvas, bg=BG_PANEL)
        panel_win = panel_canvas.create_window((0, 0), window=self.tool_panel, anchor="nw")
        self.tool_panel.bind("<Configure>", lambda _e: panel_canvas.configure(scrollregion=panel_canvas.bbox("all")))
        panel_canvas.bind("<Configure>", lambda e: panel_canvas.itemconfigure(panel_win, width=e.width))

        self._render_tool_panel()

        # 3. Right docked objects panel (prevents overlap on 1366x768)
        right_panel = tk.Frame(main_area, bg=BG_PANEL, width=220, highlightbackground=BORDER, highlightthickness=1)
        right_panel.pack(side="right", fill="y")
        right_panel.pack_propagate(False)

        self.objects_title_var = tk.StringVar(value="Объекты (0)")
        tk.Label(right_panel, textvariable=self.objects_title_var, bg=BG_PANEL, fg=FG_TEXT, font=FONT_TITLE).pack(
            anchor="w", padx=10, pady=(10, 6)
        )

        list_wrap = tk.Frame(right_panel, bg=BG_INPUT, highlightbackground=BORDER, highlightthickness=1)
        list_wrap.pack(fill="both", expand=True, padx=10, pady=4)
        obj_scroll = ttk.Scrollbar(list_wrap, orient="vertical")
        self.objects_list = ttk.Treeview(
            list_wrap,
            columns=("kind",),
            show="headings",
            selectmode="browse",
            yscrollcommand=obj_scroll.set,
        )
        self.objects_list.heading("kind", text="ОБЪЕКТ")
        self.objects_list.column("kind", width=180, stretch=True)
        obj_scroll.configure(command=self.objects_list.yview)
        obj_scroll.pack(side="right", fill="y")
        self.objects_list.pack(side="left", fill="both", expand=True)
        self.objects_list.bind("<<TreeviewSelect>>", self._on_object_list_select)

        obj_btns = tk.Frame(right_panel, bg=BG_PANEL)
        obj_btns.pack(fill="x", padx=10, pady=(4, 4))
        ttk.Button(obj_btns, text="↑", width=3, command=lambda: self.move_layer(-1)).pack(side="left", padx=1)
        ttk.Button(obj_btns, text="↓", width=3, command=lambda: self.move_layer(1)).pack(side="left", padx=1)
        ttk.Button(obj_btns, text="Удалить", command=self.delete_selected).pack(side="right", fill="x", expand=True, padx=(4, 0))
        ttk.Button(right_panel, text="Очистить", command=self.new_sight).pack(fill="x", padx=10, pady=(0, 10))

        # 4. Center canvas + compact corner controls
        center_wrap = tk.Frame(main_area, bg=BG_MAIN)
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

        tl_box = tk.Frame(center_wrap, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
        tl_box.place(x=10, y=10, anchor="nw")
        tk.Button(
            tl_box, text="\ue72c", bg=BG_CARD, fg=FG_TEXT, activebackground=ACCENT,
            relief="flat", borderwidth=0, cursor="hand2", width=3,
            font=("Segoe Fluent Icons", 11), command=self._reset_view
        ).pack(side="left", padx=3, pady=3)
        tk.Button(
            tl_box, text="\ue7b3", bg=BG_CARD, fg=FG_TEXT, activebackground=ACCENT,
            relief="flat", borderwidth=0, cursor="hand2", width=3,
            font=("Segoe Fluent Icons", 11), command=self._toggle_ref_visibility
        ).pack(side="left", padx=3, pady=3)

        # 5. Bottom status & hints bar
        self.bottom_bar = tk.Frame(self.sight_frame, bg=BG_RAIL, height=32, highlightbackground=BORDER, highlightthickness=1)
        self.bottom_bar.pack(side="bottom", fill="x")
        self.bottom_bar.pack_propagate(False)
        tk.Frame(self.bottom_bar, bg=ACCENT, width=3).pack(side="left", fill="y")
        tk.Label(
            self.bottom_bar,
            text="ПКМ  Холст   ·   СКМ  Выбор   ·   ЛКМ  Действие   ·   Ctrl  Магнит   ·   Колёсико  Масштаб",
            bg=BG_RAIL,
            fg=FG_MUTED,
            font=("Segoe UI", 8),
        ).pack(side="left", padx=10, pady=7)

        self.status_var = tk.StringVar(value="Объектов: 0 | BLK: 0 Б")
        tk.Label(self.bottom_bar, textvariable=self.status_var, bg=BG_RAIL, fg=FG_TEXT, font=FONT_MONO).pack(side="right", padx=10)

        if not self.show_canvas_hints.get():
            self.bottom_bar.pack_forget()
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
        tk.Label(self.tool_panel, text=hint, bg=BG_PANEL, fg=FG_MUTED, font=FONT_UI, wraplength=216, justify="left").pack(
            anchor="w", padx=12, pady=(0, 6)
        )

        if self.tool == "ref_move":
            c1 = self._card(self.tool_panel, "ФАЙЛ")
            ttk.Button(c1, text="Выбрать файл...", command=self.import_reference).pack(fill="x", padx=8, pady=(2, 8))

            c2 = self._card(self.tool_panel, "ТРАНСФОРМАЦИЯ")
            row_scale = tk.Frame(c2, bg=BG_CARD)
            row_scale.pack(fill="x", padx=8, pady=(2, 2))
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
            c = self._card(self.tool_panel, "БЫСТРЫЕ ЛИНИИ")
            ttk.Button(c, text="Горизонтальная линия", command=lambda: self.add_axis_line(horizontal=True)).pack(fill="x", padx=8, pady=(4, 3))
            ttk.Button(c, text="Вертикальная линия", command=lambda: self.add_axis_line(horizontal=False)).pack(fill="x", padx=8, pady=(3, 8))

        elif self.tool == "freehand":
            c = self._card(self.tool_panel, "ПАРАМЕТРЫ КРИВОЙ")
            tk.Label(c, text="Упрощение линий:", bg=BG_CARD, fg=FG_TEXT, font=FONT_UI).pack(anchor="w", padx=8, pady=(4, 0))
            tk.Scale(
                c,
                from_=0.05,
                to=2.0,
                resolution=0.01,
                variable=self.smooth_tolerance_var,
                orient="horizontal",
                showvalue=True,
                bg=BG_CARD,
                fg=FG_TEXT,
                troughcolor=BG_INPUT,
                activebackground=ACCENT,
                highlightthickness=0,
                bd=0,
            ).pack(fill="x", padx=8, pady=(2, 8))

        elif self.tool == "quad":
            c = self._card(self.tool_panel, "ДЕЙСТВИЯ")
            ttk.Button(c, text="Сбросить точки", command=self.cancel_pending_points).pack(fill="x", padx=8, pady=(4, 8))

        elif self.tool == "hatch":
            c = self._card(self.tool_panel, "ПАРАМЕТРЫ ШТРИХОВКИ")
            row_ha = tk.Frame(c, bg=BG_CARD)
            row_ha.pack(fill="x", padx=8, pady=(4, 2))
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
            c = self._card(self.tool_panel, "ОБЪЕКТ")
            ttk.Button(c, text="Дублировать (Ctrl+D)", command=self.duplicate_selected).pack(fill="x", padx=8, pady=(4, 3))
            ttk.Button(c, text="Удалить (Del)", command=self.delete_selected).pack(fill="x", padx=8, pady=(3, 8))

        opacity_box = self._card(self.tool_panel, "НЕПРОЗРАЧНОСТЬ КАРТИНКИ")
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
            activebackground=ACCENT,
            highlightthickness=0,
            bd=0,
            command=lambda _v: self._sync_ref_controls(),
        )
        alpha_scale.pack(fill="x", padx=8, pady=(2, 8))
        alpha_scale.bind("<Button-1>", lambda e, s=alpha_scale: self._jump_scale_to_click(e, s))

        file_card = self._card(self.tool_panel, "ФАЙЛ .BLK")
        ttk.Button(file_card, text="Импорт .blk...", command=self.import_blk).pack(fill="x", padx=8, pady=(2, 3))
        ttk.Button(file_card, text="Экспорт .blk...", command=self.export_blk).pack(fill="x", padx=8, pady=(2, 8))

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
        if getattr(self, "_settings_window", None) is not None:
            try:
                self._settings_window.lift()
                self._settings_window.focus_force()
                return
            except tk.TclError:
                pass

        win = tk.Toplevel(self)
        win.title("Настройки")
        win.geometry("620x520")
        win.minsize(560, 460)
        win.configure(bg=BG_MAIN)
        win.transient(self)
        self._settings_window = win

        notebook = ttk.Notebook(win)
        notebook.pack(fill="both", expand=True, padx=10, pady=10)

        def scrollable_tab(title: str) -> tuple[tk.Frame, tk.Canvas]:
            tab = tk.Frame(notebook, bg=BG_PANEL)
            canvas = tk.Canvas(tab, bg=BG_PANEL, highlightthickness=0)
            scrollbar = ttk.Scrollbar(tab, orient="vertical", command=canvas.yview)
            canvas.configure(yscrollcommand=scrollbar.set)
            scrollbar.pack(side="right", fill="y")
            canvas.pack(side="left", fill="both", expand=True)

            content = tk.Frame(canvas, bg=BG_PANEL)
            window = canvas.create_window((0, 0), window=content, anchor="nw")
            content.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
            canvas.bind("<Configure>", lambda e: canvas.itemconfigure(window, width=e.width))

            def scroll_content(event: tk.Event) -> str:
                canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")
                return "break"

            canvas.bind("<MouseWheel>", scroll_content)
            content.bind("<MouseWheel>", scroll_content)
            notebook.add(tab, text=title)
            return content, canvas

        basics, _basics_canvas = scrollable_tab("Основные")
        controls, _controls_canvas = scrollable_tab("Управление")

        language_var = tk.StringVar(value=self.settings_language)
        background_var = tk.StringVar(value=self.doc.canvas_background)
        grid_var = tk.BooleanVar(value=self.show_canvas_grid.get())
        crosshair_var = tk.BooleanVar(value=self.show_canvas_crosshair.get())
        hints_var = tk.BooleanVar(value=self.show_canvas_hints.get())
        reference_var = tk.BooleanVar(value=self.save_reference_in_project.get())
        game_var = tk.StringVar(value=self.wt_game_path.get())
        sights_var = tk.StringVar(value=self.wt_user_sights_path.get())
        skins_var = tk.StringVar(value=self.wt_user_skins_path.get())

        def section(parent: tk.Misc, title: str) -> tk.Frame:
            card = self._card(parent, title)
            card.pack_configure(padx=6, pady=(4, 6))
            return card

        interface_card = section(basics, "ИНТЕРФЕЙС")
        row = tk.Frame(interface_card, bg=BG_CARD)
        row.pack(fill="x", padx=8, pady=4)
        tk.Label(row, text="Язык UI:", bg=BG_CARD, fg=FG_TEXT, font=FONT_UI).pack(side="left")
        ttk.Combobox(row, textvariable=language_var, values=("RU",), state="readonly", width=8).pack(side="right")

        color_row = tk.Frame(interface_card, bg=BG_CARD)
        color_row.pack(fill="x", padx=8, pady=(4, 8))
        tk.Label(color_row, text="Фон холста:", bg=BG_CARD, fg=FG_TEXT, font=FONT_UI).pack(side="left")
        background_entry = ttk.Entry(color_row, textvariable=background_var, width=10)
        background_entry.pack(side="right")

        def choose_background() -> None:
            chosen = colorchooser.askcolor(color=background_var.get(), parent=win, title="Цвет фона холста")
            if chosen[1]:
                background_var.set(chosen[1])

        ttk.Button(color_row, text="Выбрать...", command=choose_background).pack(side="right", padx=(0, 6))

        view_card = section(basics, "ВИД ХОЛСТА")
        tk.Checkbutton(view_card, text="Сетка прицела", variable=grid_var, bg=BG_CARD, fg=FG_TEXT,
                       selectcolor=BG_INPUT, activebackground=BG_CARD, activeforeground=FG_TEXT).pack(anchor="w", padx=8, pady=3)
        tk.Checkbutton(view_card, text="Перекрестие", variable=crosshair_var, bg=BG_CARD, fg=FG_TEXT,
                       selectcolor=BG_INPUT, activebackground=BG_CARD, activeforeground=FG_TEXT).pack(anchor="w", padx=8, pady=3)
        tk.Checkbutton(view_card, text="Подсказки управления", variable=hints_var, bg=BG_CARD, fg=FG_TEXT,
                       selectcolor=BG_INPUT, activebackground=BG_CARD, activeforeground=FG_TEXT).pack(anchor="w", padx=8, pady=(3, 8))

        reference_card = section(basics, "РЕФЕРЕНС")
        tk.Checkbutton(reference_card, text="Сохранять референс в файле проекта",
                       variable=reference_var, bg=BG_CARD, fg=FG_TEXT,
                       selectcolor=BG_INPUT, activebackground=BG_CARD, activeforeground=FG_TEXT).pack(anchor="w", padx=8, pady=8)

        paths_card = section(basics, "ПУТИ WAR THUNDER")
        for label, variable in (
            ("Папка War Thunder:", game_var),
            ("Папка UserSights:", sights_var),
            ("Папка UserSkins:", skins_var),
        ):
            path_row = tk.Frame(paths_card, bg=BG_CARD)
            path_row.pack(fill="x", padx=8, pady=3)
            tk.Label(path_row, text=label, bg=BG_CARD, fg=FG_TEXT, font=FONT_UI).pack(anchor="w")
            entry_row = tk.Frame(path_row, bg=BG_CARD)
            entry_row.pack(fill="x", pady=(2, 3))
            entry = ttk.Entry(entry_row, textvariable=variable)
            entry.pack(side="left", fill="x", expand=True)

            def browse(target=variable) -> None:
                chosen = filedialog.askdirectory(parent=win, title="Выберите папку")
                if chosen:
                    target.set(chosen)

            ttk.Button(entry_row, text="...", width=3, command=browse).pack(side="right", padx=(4, 0))

        shortcuts_card = section(controls, "ФАЙЛ И ДЕЙСТВИЯ")
        shortcuts = (
            ("Ctrl+S", "Сохранить проект"),
            ("Ctrl+Z", "Шаг назад"),
            ("Ctrl+Y", "Шаг вперёд"),
            ("Ctrl+D", "Дублировать объект"),
            ("Delete", "Удалить объект"),
            ("Ctrl+A", "Снять выделение"),
        )
        for key, action in shortcuts:
            row = tk.Frame(shortcuts_card, bg=BG_CARD)
            row.pack(fill="x", padx=8, pady=2)
            tk.Label(row, text=key, width=10, anchor="w", bg=BG_CARD, fg=ACCENT, font=FONT_MONO).pack(side="left")
            tk.Label(row, text=action, bg=BG_CARD, fg=FG_TEXT, font=FONT_UI).pack(side="left")

        canvas_card = section(controls, "ХОЛСТ И МАГНИТ")
        canvas_shortcuts = (
            ("ПКМ", "Панорама холста"),
            ("СКМ", "Выбрать ближайший объект"),
            ("Колёсико", "Масштаб"),
            ("Ctrl", "Магнит к точкам и линиям"),
        )
        for key, action in canvas_shortcuts:
            row = tk.Frame(canvas_card, bg=BG_CARD)
            row.pack(fill="x", padx=8, pady=2)
            tk.Label(row, text=key, width=10, anchor="w", bg=BG_CARD, fg=ACCENT, font=FONT_MONO).pack(side="left")
            tk.Label(row, text=action, bg=BG_CARD, fg=FG_TEXT, font=FONT_UI).pack(side="left")

        tool_card = section(controls, "БЫСТРЫЕ КЛАВИШИ ИНСТРУМЕНТОВ")
        tool_shortcuts = (
            ("R", "Референс"),
            ("L", "Линия"),
            ("C", "Кривая"),
            ("Q", "Четырёхугольник"),
            ("H", "Штриховка"),
            ("S", "Выбор"),
        )
        tool_grid = tk.Frame(tool_card, bg=BG_CARD)
        tool_grid.pack(fill="x", padx=8, pady=6)
        for index, (key, action) in enumerate(tool_shortcuts):
            row = index // 2
            col = index % 2
            cell = tk.Frame(tool_grid, bg=BG_CARD)
            cell.grid(row=row, column=col, sticky="ew", padx=5, pady=3)
            tool_grid.columnconfigure(col, weight=1)
            tk.Label(cell, text=key, width=3, bg=BG_CARD, fg=ACCENT, font=FONT_MONO).pack(side="left")
            tk.Label(cell, text=action, bg=BG_CARD, fg=FG_TEXT, font=FONT_UI).pack(side="left")

        footer = tk.Frame(win, bg=BG_MAIN)
        footer.pack(fill="x", padx=10, pady=(0, 10))

        def reset_dialog() -> None:
            language_var.set("RU")
            background_var.set("#d4d8df")
            grid_var.set(True)
            crosshair_var.set(True)
            hints_var.set(True)
            reference_var.set(True)
            game_var.set("")
            sights_var.set("")
            skins_var.set("")

        def apply_and_close(save: bool) -> None:
            if save:
                self.settings_language = language_var.get()
                self.doc.canvas_background = background_var.get()
                self.show_canvas_grid.set(grid_var.get())
                self.show_canvas_crosshair.set(crosshair_var.get())
                self.show_canvas_hints.set(hints_var.get())
                self.save_reference_in_project.set(reference_var.get())
                self.wt_game_path.set(game_var.get())
                self.wt_user_sights_path.set(sights_var.get())
                self.wt_user_skins_path.set(skins_var.get())
                self._save_settings()
            self._settings_window = None
            win.destroy()

        ttk.Button(footer, text="Сбросить настройки", command=reset_dialog).pack(side="left")
        ttk.Button(footer, text="Отмена", command=lambda: apply_and_close(False)).pack(side="right")
        ttk.Button(footer, text="Применить", command=lambda: apply_and_close(True)).pack(side="right", padx=(0, 6))

        def close_window(_event: tk.Event | None = None) -> str:
            self._settings_window = None
            win.destroy()
            return "break"

        win.protocol("WM_DELETE_WINDOW", close_window)
        win.update_idletasks()
        width = win.winfo_width()
        height = win.winfo_height()
        x = (win.winfo_screenwidth() - width) // 2
        y = (win.winfo_screenheight() - height) // 2
        win.geometry(f"{width}x{height}+{x}+{y}")

    def add_axis_line(self, horizontal: bool) -> None:
        try:
            from .models import Primitive
        except ImportError:
            from models import Primitive
        pts = [(-CANVAS_BOUND_X, 0.0), (CANVAS_BOUND_X, 0.0)] if horizontal else [(0.0, -CANVAS_BOUND_Y), (0.0, CANVAS_BOUND_Y)]
        self.doc.primitives.append(Primitive(kind="line", points=pts))
        self._snapshot()
        self.update_status()
        self.draw_canvas()
