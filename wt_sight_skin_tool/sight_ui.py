from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

try:
    from .models import Primitive
    from .sight_canvas import CANVAS_BOUND_X, CANVAS_BOUND_Y, SightCanvas
    from .ui_theme import BG_PANEL, BG_RAIL, BORDER, FG_MUTED
except ImportError:
    from models import Primitive
    from sight_canvas import CANVAS_BOUND_X, CANVAS_BOUND_Y, SightCanvas
    from ui_theme import BG_PANEL, BG_RAIL, BORDER, FG_MUTED


class InvertedDoubleSpinBox(QDoubleSpinBox):
    def stepBy(self, steps: int) -> None:
        super().stepBy(-steps)


class SightUIMixin:
    def _build_sight_ui(self) -> None:
        page = QWidget()
        self.tabs.addTab(page, "Прицел")
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        main = QHBoxLayout()
        main.setContentsMargins(0, 0, 0, 0)
        outer.addLayout(main, 1)

        left = QWidget()
        left.setFixedWidth(260)
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(0)
        self.tool_scroll_area = QScrollArea()
        self.tool_scroll_area.setWidgetResizable(True)
        self.tool_scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.tool_scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.tool_scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        left_content = QWidget()
        left_content.setStyleSheet(f"background: {BG_PANEL}; border-right: 1px solid {BORDER};")
        tool_layout = QVBoxLayout(left_content)
        tool_layout.setContentsMargins(10, 10, 10, 10)
        tool_layout.setSpacing(7)
        tool_layout.addWidget(QLabel("ИНСТРУМЕНТЫ"))
        self.tool_buttons: dict[str, QPushButton] = {}
        tool_names = (
            ("ref_move", "Референс (R)"), ("line", "Линия (L)"),
            ("freehand", "Кривая (C)"), ("quad", "Четырёхугольник (Q)"),
            ("hatch", "Штриховка (H)"), ("select", "Выбор (S)"),
        )
        for key, label in tool_names:
            button = QPushButton(label)
            button.setCheckable(True)
            button.clicked.connect(lambda _checked=False, value=key: self.set_tool(value))
            self.tool_buttons[key] = button
            tool_layout.addWidget(button)

        self.options = QWidget()
        self.options_layout = QVBoxLayout(self.options)
        self.options_layout.setContentsMargins(0, 5, 0, 0)
        self.options_layout.setSpacing(6)
        tool_layout.addWidget(self.options, 1)
        self.tool_scroll_area.setWidget(left_content)
        left_layout.addWidget(self.tool_scroll_area)
        self._render_tool_panel()
        main.addWidget(left)

        canvas_area = QWidget()
        canvas_layout = QVBoxLayout(canvas_area)
        canvas_layout.setContentsMargins(0, 0, 0, 0)
        canvas_actions = QHBoxLayout()
        canvas_actions.setContentsMargins(8, 6, 8, 0)
        reset_view = QPushButton("Сбросить вид")
        reset_view.clicked.connect(self._reset_view)
        toggle_reference = QPushButton("Показать/скрыть референс")
        toggle_reference.clicked.connect(self._toggle_ref_visibility)
        canvas_actions.addWidget(reset_view)
        canvas_actions.addWidget(toggle_reference)
        canvas_actions.addStretch(1)
        canvas_layout.addLayout(canvas_actions)
        self.canvas = SightCanvas(self)
        canvas_layout.addWidget(self.canvas, 1)
        main.addWidget(canvas_area, 1)

        right = QWidget()
        right.setFixedWidth(220)
        right.setStyleSheet(f"background: {BG_PANEL}; border-left: 1px solid {BORDER};")
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(10, 10, 10, 10)
        self.objects_title_label = QLabel("Объекты (0)")
        right_layout.addWidget(self.objects_title_label)
        self.objects_list = QListWidget()
        self.objects_list.currentRowChanged.connect(self._on_object_list_select)
        right_layout.addWidget(self.objects_list, 1)
        layer_row = QHBoxLayout()
        for label, delta in (("↑", -1), ("↓", 1)):
            button = QPushButton(label)
            button.clicked.connect(lambda _checked=False, d=delta: self.move_layer(d))
            layer_row.addWidget(button)
        right_layout.addLayout(layer_row)
        for label, callback in (
            ("Дублировать", self.duplicate_selected),
            ("Удалить", self.delete_selected),
            ("Очистить", self.new_sight),
        ):
            button = QPushButton(label)
            button.clicked.connect(callback)
            right_layout.addWidget(button)
        main.addWidget(right)

        self.bottom_bar = QWidget()
        self.bottom_bar.setFixedHeight(32)
        self.bottom_bar.setStyleSheet(f"background: {BG_RAIL}; border-top: 1px solid {BORDER};")
        bottom = QHBoxLayout(self.bottom_bar)
        bottom.setContentsMargins(10, 2, 10, 2)
        self.hint_label = QLabel("ПКМ — панорама · СКМ — выбор · ЛКМ — действие · Ctrl — магнит · Колёсико — масштаб")
        self.hint_label.setStyleSheet(f"color: {FG_MUTED};")
        bottom.addWidget(self.hint_label)
        bottom.addStretch(1)
        self.status_label = QLabel()
        bottom.addWidget(self.status_label)
        outer.addWidget(self.bottom_bar)
        self.bottom_bar.setVisible(self.show_canvas_hints)

    def _clear_options(self) -> None:
        while self.options_layout.count():
            item = self.options_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def _add_option_button(self, text: str, callback) -> None:
        button = QPushButton(text)
        button.clicked.connect(callback)
        self.options_layout.addWidget(button)

    def _add_number(
        self,
        label: str,
        value: float,
        minimum: float,
        maximum: float,
        step: float,
        callback,
        inverted_controls: bool = False,
    ) -> QDoubleSpinBox:
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(QLabel(label))
        control_type = InvertedDoubleSpinBox if inverted_controls else QDoubleSpinBox
        control = control_type()
        control.setRange(minimum, maximum)
        control.setSingleStep(step)
        control.setValue(value)
        control.valueChanged.connect(callback)
        layout.addWidget(control)
        self.options_layout.addWidget(row)
        return control

    def _render_tool_panel(self) -> None:
        if not hasattr(self, "options"):
            return
        self._clear_options()
        for key, button in self.tool_buttons.items():
            button.setChecked(key == self.tool)
        titles = {
            "line": "Зажмите и тяните, чтобы создать линию.",
            "freehand": "Зажмите и рисуйте произвольную линию.",
            "quad": "Поставьте 4 точки кликами.",
            "hatch": "Поставьте минимум 3 точки контура, затем нажмите Enter.",
            "select": "Кликните по объекту для выбора/перетаскивания.",
            "ref_move": "Настройте и перетаскивайте референс.",
        }
        hint = QLabel(titles.get(self.tool, ""))
        hint.setWordWrap(True)
        hint.setStyleSheet(f"color: {FG_MUTED};")
        self.options_layout.addWidget(hint)
        if self.tool == "ref_move":
            self._add_option_button("Выбрать файл референса...", self.import_reference)
            self._add_number(
                "Размер", self.ref_scale_var.get(), 0.1, 5, 0.1, self._set_ref_scale, inverted_controls=True
            )
            self._add_number(
                "Поворот", self.ref_rotation_var.get(), -180, 180, 5, self._set_ref_rotation, inverted_controls=True
            )
            self._add_number(
                "Смещение X", self.ref_x_var.get(), -100, 100, 0.5, self._set_ref_x, inverted_controls=True
            )
            self._add_number(
                "Смещение Y", self.ref_y_var.get(), -100, 100, 0.5, self._set_ref_y, inverted_controls=True
            )
            self._add_number(
                "Непрозрачность",
                self.ref_alpha_var.get(),
                0,
                1,
                0.01,
                self._set_ref_alpha,
                inverted_controls=True,
            )
            free_move = QCheckBox("Свободное перемещение")
            free_move.setChecked(self.ref_free_move_var)
            free_move.toggled.connect(self._set_ref_free_move)
            self.options_layout.addWidget(free_move)
            visible = QCheckBox("Показывать референс")
            visible.setChecked(self.ref_visible_var)
            visible.toggled.connect(self._set_ref_visible)
            self.options_layout.addWidget(visible)
            self._add_option_button("В центр", self.reset_reference_position)
            self._add_option_button("Убрать референс", self.clear_reference)
        elif self.tool == "line":
            self._add_option_button("Горизонтальная линия", lambda: self.add_axis_line(horizontal=True))
            self._add_option_button("Вертикальная линия", lambda: self.add_axis_line(horizontal=False))
        elif self.tool == "freehand":
            self._add_number("Упрощение", self.smooth_tolerance, 0.05, 2, 0.01, self._set_smooth_tolerance)
        elif self.tool == "hatch":
            self._add_number("Угол", self.hatch_angle, -180, 180, 5, self._set_hatch_angle)
            self._add_number("Плотность", self.hatch_spacing, 0.1, 20, 0.1, self._set_hatch_spacing)
            self._add_option_button("Создать штриховку (Enter)", self.commit_hatch)
            self._add_option_button("Сбросить точки", self.cancel_pending_points)
        elif self.tool == "quad":
            self._add_option_button("Сбросить точки", self.cancel_pending_points)
        elif self.tool == "select":
            reflection = QGroupBox("Отражение")
            reflection_layout = QGridLayout(reflection)
            reflection_layout.addWidget(
                QLabel("A — верхняя левая, B — верхняя правая\nC — нижняя левая, D — нижняя правая"),
                0,
                0,
                1,
                2,
            )
            reflection_buttons = (
                (
                    "Инверсия ↔",
                    self.reflect_all_horizontally,
                    "Отразить все объекты относительно вертикальной оси перекрестия.",
                ),
                (
                    "Инверсия ↕",
                    self.reflect_all_vertically,
                    "Отразить все объекты относительно горизонтальной оси перекрестия.",
                ),
                (
                    "A ↔ B",
                    lambda: self._move_objects_between_zones((-1, 1), (1, 1)),
                    "Перенести между зонами A и B симметрично относительно центра, сохранив наклон линий.",
                ),
                (
                    "C ↔ D",
                    lambda: self._move_objects_between_zones((-1, -1), (1, -1)),
                    "Перенести между зонами C и D симметрично относительно центра, сохранив наклон линий.",
                ),
                (
                    "A ↔ C",
                    lambda: self._move_objects_between_zones((-1, 1), (-1, -1)),
                    "Перенести между зонами A и C симметрично относительно центра, сохранив наклон линий.",
                ),
                (
                    "B ↔ D",
                    lambda: self._move_objects_between_zones((1, 1), (1, -1)),
                    "Перенести между зонами B и D симметрично относительно центра, сохранив наклон линий.",
                ),
            )
            for index, (text, callback, tooltip) in enumerate(reflection_buttons):
                button = QPushButton(text)
                button.setToolTip(tooltip)
                button.clicked.connect(callback)
                reflection_layout.addWidget(button, 1 + index // 2, index % 2)
            self.options_layout.addWidget(reflection)
            self._add_option_button("Дублировать (Ctrl+D)", self.duplicate_selected)
            self._add_option_button("Удалить (Del)", self.delete_selected)
        self.options_layout.addStretch(1)
        file_label = QLabel("ФАЙЛ .BLK")
        self.options_layout.addWidget(file_label)
        self._add_option_button("Импорт .blk...", self.import_blk)
        self._add_option_button("Экспорт .blk...", self.export_blk)
        self._add_option_button("Настройки...", self._show_settings_info)

    def _set_ref_scale(self, value: float) -> None:
        self.ref_scale_var.set(value)
        self._sync_ref_controls()

    def _set_ref_rotation(self, value: float) -> None:
        self.ref_rotation_var.set(value)
        self._sync_ref_controls()

    def _set_ref_x(self, value: float) -> None:
        self.ref_x_var.set(value)
        self._sync_ref_controls()

    def _set_ref_y(self, value: float) -> None:
        self.ref_y_var.set(value)
        self._sync_ref_controls()

    def _set_ref_alpha(self, value: float) -> None:
        self.ref_alpha_var.set(value)
        self._sync_ref_controls()

    def _set_ref_free_move(self, value: bool) -> None:
        self.ref_free_move_var = value
        self._sync_ref_controls()

    def _set_ref_visible(self, value: bool) -> None:
        self.ref_visible_var = value
        self._sync_ref_controls()

    def _set_hatch_angle(self, value: float) -> None:
        self.hatch_angle = value
        self.draw_canvas()

    def _set_hatch_spacing(self, value: float) -> None:
        self.hatch_spacing = value
        self.draw_canvas()

    def _set_smooth_tolerance(self, value: float) -> None:
        self.smooth_tolerance = value

    def _on_object_list_select(self, index: int) -> None:
        self.selection = index if index >= 0 else None
        self.draw_canvas()

    def _reset_view(self) -> None:
        self.canvas_scale = 7.0
        self.offset_x = self.offset_y = 0.0
        self.draw_canvas()

    def _toggle_ref_visibility(self) -> None:
        self.ref_visible_var = not self.ref_visible_var
        self._sync_ref_controls()

    def _show_settings_info(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("Настройки")
        dialog.resize(620, 520)
        layout = QVBoxLayout(dialog)
        tabs = QTabWidget()
        layout.addWidget(tabs)
        basics = QWidget()
        form = QFormLayout(basics)
        background_row = QHBoxLayout()
        background = QLineEdit(self.doc.canvas_background)
        choose_color = QPushButton("Выбрать...")
        choose_color.clicked.connect(
            lambda: self._choose_background(background, dialog)
        )
        background_row.addWidget(background)
        background_row.addWidget(choose_color)
        form.addRow("Фон холста:", background_row)
        grid = QCheckBox("Сетка прицела")
        grid.setChecked(self.show_canvas_grid)
        crosshair = QCheckBox("Перекрестие")
        crosshair.setChecked(self.show_canvas_crosshair)
        hints = QCheckBox("Подсказки управления")
        hints.setChecked(self.show_canvas_hints)
        save_reference = QCheckBox("Сохранять референс в файле проекта")
        save_reference.setChecked(self.save_reference_in_project)
        for control in (grid, crosshair, hints, save_reference):
            form.addRow(control)
        path_rows = (
            ("Папка War Thunder:", self.wt_game_path, "Выберите папку War Thunder"),
            ("Папка UserSights:", self.wt_user_sights_path, "Выберите папку UserSights"),
            ("Папка UserSkins:", self.wt_user_skins_path, "Выберите папку UserSkins"),
        )
        paths = []
        for label, value, dialog_title in path_rows:
            row = QHBoxLayout()
            edit = QLineEdit(value)
            browse = QPushButton("...")
            browse.clicked.connect(
                lambda _checked=False, e=edit, title=dialog_title: self._browse_path(e, dialog, title)
            )
            row.addWidget(edit)
            row.addWidget(browse)
            form.addRow(label, row)
            paths.append(edit)
        tabs.addTab(basics, "Основные")
        controls_page = QLabel(
            "Ctrl+N/Т — новый · Ctrl+O/Щ — открыть · Ctrl+S/Ы — сохранить\n"
            "Ctrl+Z/Я и Ctrl+Y/Н — отменить/повторить\n"
            "Ctrl+D/В — дублировать · Ctrl+A/Ф — снять выделение\n"
            "ПКМ — панорама · СКМ — выбрать ближайший объект · Колёсико — масштаб\n"
            "R/К — референс · L/Д — линия · C/С — кривая · Q/Й — quad · H/Р — штриховка · S/Ы — выбор"
        )
        controls_page.setWordWrap(True)
        tabs.addTab(controls_page, "Управление")
        buttons = QHBoxLayout()
        reset = QPushButton("Сбросить")
        reset.clicked.connect(lambda: self._reset_settings_dialog(background, grid, crosshair, hints, save_reference, paths))
        buttons.addWidget(reset)
        buttons.addStretch(1)
        cancel = QPushButton("Отмена")
        cancel.clicked.connect(dialog.reject)
        save = QPushButton("Применить")

        def apply_settings() -> None:
            color = QColor(background.text())
            if not color.isValid():
                QMessageBox.warning(dialog, "Настройки", "Укажите корректный цвет фона холста.")
                return
            for (label, _, _), edit in zip(path_rows, paths):
                path = edit.text().strip()
                if path:
                    directory = Path(path).expanduser().resolve()
                    if not directory.is_dir():
                        QMessageBox.warning(dialog, "Настройки", f"{label}\nПапка не существует:\n{path}")
                        return
                    if label == "Папка UserSights:" and not any(
                        parent.name.casefold() == "usersights" for parent in (directory, *directory.parents)
                    ):
                        QMessageBox.warning(
                            dialog,
                            "Настройки",
                            "Выберите папку UserSights или существующую подпапку внутри неё.",
                        )
                        return

            self.doc.canvas_background = color.name()
            self.show_canvas_grid = grid.isChecked()
            self.show_canvas_crosshair = crosshair.isChecked()
            self.show_canvas_hints = hints.isChecked()
            self.save_reference_in_project = save_reference.isChecked()
            self.wt_game_path, self.wt_user_sights_path, self.wt_user_skins_path = [
                item.text().strip() for item in paths
            ]
            self._save_settings()
            self._apply_settings()
            dialog.accept()

        save.clicked.connect(apply_settings)
        buttons.addWidget(cancel)
        buttons.addWidget(save)
        layout.addLayout(buttons)
        dialog.exec()

    def _choose_background(self, edit: QLineEdit, parent: QWidget) -> None:
        color = QColorDialog.getColor(QColor(edit.text()), parent, "Цвет фона холста")
        if color.isValid():
            edit.setText(color.name())

    def _browse_path(self, edit: QLineEdit, parent: QWidget, title: str = "Выберите папку") -> None:
        chosen = QFileDialog.getExistingDirectory(parent, title, edit.text())
        if chosen:
            edit.setText(chosen)

    def _reset_settings_dialog(self, background, grid, crosshair, hints, reference, paths) -> None:
        background.setText("#d4d8df")
        for control in (grid, crosshair, hints, reference):
            control.setChecked(True)
        for path in paths:
            path.clear()

    def add_axis_line(self, horizontal: bool) -> None:
        if horizontal:
            points = [(-CANVAS_BOUND_X, 0.0), (CANVAS_BOUND_X, 0.0)]
        else:
            points = [(0.0, -CANVAS_BOUND_Y), (0.0, CANVAS_BOUND_Y)]
        self.doc.primitives.append(Primitive(kind="line", points=points))
        self._snapshot()
        self.draw_canvas()
        self.update_status()
