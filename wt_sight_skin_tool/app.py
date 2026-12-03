from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import sys
from typing import Callable

from PIL import Image
from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QMainWindow,
    QMessageBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

try:
    from .models import (
        Point,
        Primitive,
        Reference,
        SightDocument,
        export_primitive_lines,
        import_sight_from_blk,
        polygon_has_self_intersections,
    )
    from .sight_canvas import SightCanvasMixin, point_to_segment_projection
    from .sight_ui import SightUIMixin
    from .skin_editor import SkinEditorFrame
    from .ui_theme import configure_theme
except ImportError:
    from models import (
        Point,
        Primitive,
        Reference,
        SightDocument,
        export_primitive_lines,
        import_sight_from_blk,
        polygon_has_self_intersections,
    )
    from sight_canvas import SightCanvasMixin, point_to_segment_projection
    from sight_ui import SightUIMixin
    from skin_editor import SkinEditorFrame
    from ui_theme import configure_theme


class Value:
    def __init__(self, value):
        self.value = value

    def get(self):
        return self.value

    def set(self, value) -> None:
        self.value = value


def _find_usersights_root(directory: Path) -> Path | None:
    directory = directory.expanduser().resolve()
    if not directory.is_dir():
        return None
    for candidate in (directory, *directory.parents):
        if candidate.name.casefold() == "usersights":
            return candidate
    return None


def _line_primitives_connect(first: Primitive, second: Primitive) -> bool:
    tolerance = 0.01
    epsilon = 1e-9
    first_segments = list(zip(first.points, first.points[1:]))
    second_segments = list(zip(second.points, second.points[1:]))

    for a, b in first_segments:
        for c, d in second_segments:
            if (
                max(a[0], b[0]) < min(c[0], d[0]) - tolerance
                or max(c[0], d[0]) < min(a[0], b[0]) - tolerance
                or max(a[1], b[1]) < min(c[1], d[1]) - tolerance
                or max(c[1], d[1]) < min(a[1], b[1]) - tolerance
            ):
                continue
            if any(
                point_to_segment_projection(point, start, end)[1] <= tolerance
                for point, start, end in (
                    (a, c, d),
                    (b, c, d),
                    (c, a, b),
                    (d, a, b),
                )
            ):
                return True
            orientations = (
                (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]),
                (b[0] - a[0]) * (d[1] - a[1]) - (b[1] - a[1]) * (d[0] - a[0]),
                (d[0] - c[0]) * (a[1] - c[1]) - (d[1] - c[1]) * (a[0] - c[0]),
                (d[0] - c[0]) * (b[1] - c[1]) - (d[1] - c[1]) * (b[0] - c[0]),
            )
            if orientations[0] * orientations[1] < -epsilon and orientations[2] * orientations[3] < -epsilon:
                return True
    return False


class App(QMainWindow, SightUIMixin, SightCanvasMixin):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("WT Sight & Skin Tool")
        self.resize(1280, 800)
        self.setMinimumSize(980, 600)
        self.doc = SightDocument(canvas_background="#d4d8df")
        self.project_path: Path | None = None
        self.history: list[str] = []
        self.future: list[str] = []
        self.settings_path = Path(os.getenv("APPDATA", str(Path.home()))) / "WT Sight & Skin Tool" / "settings.json"
        self.show_canvas_grid = True
        self.show_canvas_crosshair = True
        self.show_canvas_hints = True
        self.save_reference_in_project = True
        self.wt_game_path = ""
        self.wt_user_sights_path = ""
        self.wt_user_skins_path = ""
        self._load_settings()
        self.tool = "ref_move"
        self.drawing: Primitive | None = None
        self.pending_points: list[Point] = []
        self._hatch_cursor_point: Point | None = None
        self.selection: int | None = None
        self._drag_last: Point | None = None
        self._dragging_ref = False
        self._snap_marker: tuple[Point, str] | None = None
        self.hatch_angle = 45.0
        self.hatch_spacing = 2.0
        self.smooth_tolerance = 0.25
        self.snap_enabled = False
        self.auto_backup = True
        self.canvas_scale = 7.0
        self.offset_x = self.offset_y = 0.0
        self.pan_x = self.pan_y = 0.0
        self._ref_image: Image.Image | None = None
        self.ref_visible_var = True
        self.ref_free_move_var = True
        self.ref_scale_var = Value(1.0)
        self.ref_rotation_var = Value(0.0)
        self.ref_x_var = Value(0.0)
        self.ref_y_var = Value(0.0)
        self.ref_alpha_var = Value(0.5)
        self._build_ui()
        self.history.append(self._serialize_doc())

    def _build_ui(self) -> None:
        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)
        self.setCentralWidget(central)
        self._build_sight_ui()
        self.skin_frame = SkinEditorFrame(self)
        self.tabs.addTab(self.skin_frame, "Скины")
        menu = self.menuBar().addMenu("Файл")
        actions = (
            ("Новый прицел", self.new_sight, QKeySequence.StandardKey.New),
            ("Открыть проект...", self.open_project, QKeySequence.StandardKey.Open),
            ("Сохранить проект", self.save_project, QKeySequence.StandardKey.Save),
            ("Импорт .blk...", self.import_blk, None),
            ("Экспорт .blk...", self.export_blk, None),
        )
        for label, callback, shortcut in actions:
            action = QAction(label, self)
            action.triggered.connect(callback)
            if shortcut is not None:
                action.setShortcut(shortcut)
            menu.addAction(action)
        menu.addSeparator()
        settings = QAction("Настройки...", self)
        settings.triggered.connect(self._show_settings_info)
        menu.addAction(settings)
        menu.addSeparator()
        exit_action = QAction("Выход", self)
        exit_action.triggered.connect(self.close)
        menu.addAction(exit_action)
        self.statusBar().showMessage("Готово")
        self.update_status()

    def keyPressEvent(self, event) -> None:
        focus = QApplication.focusWidget()
        if self.tabs.currentWidget() is self.skin_frame:
            if event.matches(QKeySequence.StandardKey.Redo) or self._matches_control_key(
                event, Qt.Key.Key_Y, "н"
            ):
                self.skin_frame.redo()
                return
            if event.matches(QKeySequence.StandardKey.Undo) or self._matches_control_key(
                event, Qt.Key.Key_Z, "я"
            ):
                self.skin_frame.undo()
                return
            if self._matches_control_key(event, Qt.Key.Key_S, "ы"):
                self.save_project()
                return
            if self._matches_control_key(event, Qt.Key.Key_N, "т"):
                self.new_sight()
                return
            if self._matches_control_key(event, Qt.Key.Key_O, "щ"):
                self.open_project()
                return
            super().keyPressEvent(event)
            return
        if isinstance(focus, QWidget) and focus.focusPolicy() & Qt.FocusPolicy.StrongFocus:
            if focus.metaObject().className() in {
                "QLineEdit", "QSpinBox", "QDoubleSpinBox", "QComboBox", "QPlainTextEdit"
            }:
                super().keyPressEvent(event)
                return
        if event.matches(QKeySequence.StandardKey.Redo) or self._matches_control_key(
            event, Qt.Key.Key_Y, "н"
        ):
            self.redo()
        elif event.matches(QKeySequence.StandardKey.Undo) or self._matches_control_key(
            event, Qt.Key.Key_Z, "я"
        ):
            self.undo()
        elif event.matches(QKeySequence.StandardKey.Save) or self._matches_control_key(
            event, Qt.Key.Key_S, "ы"
        ):
            self.save_project()
        elif self._matches_control_key(event, Qt.Key.Key_D, "в"):
            self.duplicate_selected()
        elif self._matches_control_key(event, Qt.Key.Key_A, "ф"):
            self._clear_selection()
        elif self._matches_control_key(event, Qt.Key.Key_N, "т"):
            self.new_sight()
        elif self._matches_control_key(event, Qt.Key.Key_O, "щ"):
            self.open_project()
        elif event.key() == Qt.Key.Key_Delete:
            self.delete_selected()
        elif self.tool == "hatch" and event.key() in {Qt.Key.Key_Return, Qt.Key.Key_Enter}:
            self.commit_hatch()
        elif not event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            tools_by_key = {
                Qt.Key.Key_R: "ref_move",
                Qt.Key.Key_L: "line",
                Qt.Key.Key_C: "freehand",
                Qt.Key.Key_Q: "quad",
                Qt.Key.Key_H: "hatch",
                Qt.Key.Key_S: "select",
            }
            tools_by_text = {
                "к": "ref_move",
                "д": "line",
                "с": "freehand",
                "й": "quad",
                "р": "hatch",
                "ы": "select",
            }
            tool = tools_by_key.get(event.key()) or tools_by_text.get(event.text().casefold())
            if tool:
                self.set_tool(tool)
            else:
                super().keyPressEvent(event)
        else:
            super().keyPressEvent(event)

    @staticmethod
    def _matches_control_key(event, key: Qt.Key, russian_text: str) -> bool:
        return (
            event.modifiers() == Qt.KeyboardModifier.ControlModifier
            and (event.key() == key or event.text().casefold() == russian_text)
        )

    def _clear_selection(self) -> None:
        self.selection = None
        self.draw_canvas()
        self.update_status()

    def _load_settings(self) -> None:
        defaults = {
            "canvas_background": "#d4d8df",
            "show_grid": True,
            "show_crosshair": True,
            "show_hints": True,
            "save_reference": True,
            "game_path": "",
            "user_sights_path": "",
            "user_skins_path": "",
        }
        try:
            loaded = json.loads(self.settings_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                defaults.update(loaded)
        except (OSError, json.JSONDecodeError):
            pass
        self.doc.canvas_background = str(defaults["canvas_background"])
        self.show_canvas_grid = bool(defaults["show_grid"])
        self.show_canvas_crosshair = bool(defaults["show_crosshair"])
        self.show_canvas_hints = bool(defaults["show_hints"])
        self.save_reference_in_project = bool(defaults["save_reference"])
        self.wt_game_path = str(defaults["game_path"])
        self.wt_user_sights_path = str(defaults["user_sights_path"])
        self.wt_user_skins_path = str(defaults["user_skins_path"])

    def _save_settings(self) -> None:
        data = {
            "canvas_background": self.doc.canvas_background,
            "show_grid": self.show_canvas_grid,
            "show_crosshair": self.show_canvas_crosshair,
            "show_hints": self.show_canvas_hints,
            "save_reference": self.save_reference_in_project,
            "game_path": self.wt_game_path,
            "user_sights_path": self.wt_user_sights_path,
            "user_skins_path": self.wt_user_skins_path,
        }
        try:
            self.settings_path.parent.mkdir(parents=True, exist_ok=True)
            self.settings_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError as exc:
            QMessageBox.critical(self, "Настройки", f"Не удалось сохранить настройки:\n{exc}")

    def _reset_settings(self) -> None:
        self.doc.canvas_background = "#d4d8df"
        self.show_canvas_grid = self.show_canvas_crosshair = self.show_canvas_hints = True
        self.save_reference_in_project = True
        self.wt_game_path = self.wt_user_sights_path = self.wt_user_skins_path = ""
        self._apply_settings()
        self._save_settings()

    def _apply_settings(self) -> None:
        if hasattr(self, "bottom_bar"):
            self.bottom_bar.setVisible(self.show_canvas_hints)
        self.draw_canvas()

    def set_tool(self, tool: str) -> None:
        if tool == self.tool:
            self._render_tool_panel()
            return
        self._cancel_active_interaction()
        self.tool = tool
        self._render_tool_panel()
        self.draw_canvas()
        self.update_status()

    def _cancel_active_interaction(self) -> None:
        if self.drawing is not None:
            self.doc.primitives[:] = [item for item in self.doc.primitives if item is not self.drawing]
            self.drawing = None
        if self._dragging_ref or (
            self.tool == "select" and self.selection is not None and self._drag_last is not None
        ):
            self._snapshot()
        self.pending_points.clear()
        self._hatch_cursor_point = None
        self._dragging_ref = False
        self._drag_last = None
        self._snap_marker = None

    def commit_hatch(self) -> None:
        if len(self.pending_points) < 3:
            QMessageBox.warning(self, "Штриховка", "Поставьте минимум 3 точки контура на холсте.")
            return
        if polygon_has_self_intersections(self.pending_points):
            self.statusBar().showMessage("Контур штриховки пересекается; исправьте точки перед завершением.", 5000)
            return
        self.doc.primitives.append(
            Primitive(
                kind="hatch",
                points=list(self.pending_points),
                hatch_angle=self.hatch_angle,
                hatch_spacing=max(0.025, self.hatch_spacing / 4.0),
            )
        )
        self._snapshot()
        self.pending_points.clear()
        self._hatch_cursor_point = None
        self.update_status()
        self.draw_canvas()

    def cancel_pending_points(self) -> None:
        self.pending_points.clear()
        self._hatch_cursor_point = None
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
        source = self.doc.primitives[self.selection]
        duplicate = Primitive(
            kind=source.kind,
            points=[(round(x + 2.0, 3), round(y - 2.0, 3)) for x, y in source.points],
            width=source.width,
            color=source.color,
            visible=source.visible,
            filled=source.filled,
            hatch_angle=source.hatch_angle,
            hatch_spacing=source.hatch_spacing,
            smooth_tolerance=source.smooth_tolerance,
        )
        self.doc.primitives.append(duplicate)
        self._snapshot()
        self.selection = len(self.doc.primitives) - 1
        self.draw_canvas()
        self.update_status()

    def _transform_all_primitives(self, transform: Callable[[Point], Point]) -> None:
        if not self.doc.primitives:
            return
        changed = False
        for primitive in self.doc.primitives:
            points = [transform(point) for point in primitive.points]
            if points != primitive.points:
                primitive.points = points
                changed = True
        if changed:
            self._snapshot()
            self.draw_canvas()

    def reflect_all_horizontally(self) -> None:
        self._transform_all_primitives(lambda point: (round(-point[0], 3), point[1]))

    def reflect_all_vertically(self) -> None:
        self._transform_all_primitives(lambda point: (point[0], round(-point[1], 3)))

    def _move_objects_between_zones(
        self, first_zone: tuple[int, int], second_zone: tuple[int, int]
    ) -> None:
        moved_count = 0
        zone_groups: dict[tuple[int, int], list[list[Primitive]]] = {
            first_zone: [],
            second_zone: [],
        }
        for primitives in self._connected_line_groups():
            points = [point for primitive in primitives for point in primitive.points]
            if not points:
                continue
            xs = [point[0] for point in points]
            ys = [point[1] for point in points]
            center_x = (min(xs) + max(xs)) / 2
            center_y = (min(ys) + max(ys)) / 2
            if center_x == 0 or center_y == 0:
                continue
            current_zone = (1 if center_x > 0 else -1, 1 if center_y > 0 else -1)
            if current_zone in zone_groups:
                zone_groups[current_zone].append(primitives)

        for current_zone, groups in zone_groups.items():
            primitives = [primitive for group in groups for primitive in group]
            points = [point for primitive in primitives for point in primitive.points]
            if not points:
                continue
            xs = [point[0] for point in points]
            ys = [point[1] for point in points]
            center_x = (min(xs) + max(xs)) / 2
            center_y = (min(ys) + max(ys)) / 2
            target_zone = second_zone if current_zone == first_zone else first_zone
            dx = target_zone[0] * abs(center_x) - center_x
            dy = target_zone[1] * abs(center_y) - center_y
            for primitive in primitives:
                primitive.points = [
                    (round(x + dx, 3), round(y + dy, 3)) for x, y in primitive.points
                ]
            moved_count += len(primitives)
        if moved_count:
            self._snapshot()
            self.draw_canvas()
            self.statusBar().showMessage(f"Перемещено объектов: {moved_count}.", 4000)
        else:
            self.statusBar().showMessage("В исходной зоне нет объектов для перемещения.", 4000)

    def _connected_line_groups(self) -> list[list[Primitive]]:
        primitives = self.doc.primitives
        parents = list(range(len(primitives)))

        def find(index: int) -> int:
            while parents[index] != index:
                parents[index] = parents[parents[index]]
                index = parents[index]
            return index

        def union(first: int, second: int) -> None:
            first_root, second_root = find(first), find(second)
            if first_root != second_root:
                parents[second_root] = first_root

        endpoint_owners: dict[Point, int] = {}
        for index, primitive in enumerate(primitives):
            if primitive.kind != "line" or len(primitive.points) < 2:
                continue
            for x, y in (primitive.points[0], primitive.points[-1]):
                endpoint = (round(x, 3), round(y, 3))
                if endpoint in endpoint_owners:
                    union(index, endpoint_owners[endpoint])
                else:
                    endpoint_owners[endpoint] = index
        line_indices = [
            index
            for index, primitive in enumerate(primitives)
            if primitive.kind == "line" and len(primitive.points) >= 2
        ]
        for offset, first_index in enumerate(line_indices):
            for second_index in line_indices[offset + 1:]:
                if _line_primitives_connect(primitives[first_index], primitives[second_index]):
                    union(first_index, second_index)

        groups: dict[int, list[Primitive]] = {}
        for index, primitive in enumerate(primitives):
            root = find(index) if primitive.kind == "line" and len(primitive.points) >= 2 else index
            groups.setdefault(root, []).append(primitive)
        return list(groups.values())

    def move_layer(self, delta: int) -> None:
        if self.selection is None:
            return
        new_index = self.selection + delta
        if not (0 <= new_index < len(self.doc.primitives)):
            return
        primitives = self.doc.primitives
        primitives[self.selection], primitives[new_index] = primitives[new_index], primitives[self.selection]
        self._snapshot()
        self.selection = new_index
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
                    "kind": item.kind,
                    "points": item.points,
                    "width": item.width,
                    "color": item.color,
                    "visible": item.visible,
                    "filled": item.filled,
                    "hatch_angle": item.hatch_angle,
                    "hatch_spacing": item.hatch_spacing,
                    "smooth_tolerance": item.smooth_tolerance,
                }
                for item in self.doc.primitives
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
                if self.doc.reference is not None and self.save_reference_in_project
                else None
            ),
            "preserved_blocks": self.doc.preserved_blocks,
        }
        return json.dumps(data, ensure_ascii=False)

    def _load_doc(self, state: str) -> None:
        data = json.loads(state)
        self.doc.name = data["name"]
        self.doc.canvas_background = data["background"]
        self.doc.primitives = [
            Primitive(
                kind=item["kind"],
                points=[tuple(point) for point in item["points"]],
                width=item["width"],
                color=item["color"],
                visible=item["visible"],
                filled=item.get("filled", False),
                hatch_angle=item.get("hatch_angle", 45.0),
                hatch_spacing=item.get("hatch_spacing", 2.0),
                smooth_tolerance=item.get("smooth_tolerance", 0.25),
            )
            for item in data["primitives"]
        ]
        ref_data = data.get("reference")
        self._ref_image = None
        if ref_data is None:
            self.doc.reference = None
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
            self.ref_visible_var = self.doc.reference.visible
            self.ref_free_move_var = not self.doc.reference.locked
            self.ref_scale_var.set(self.doc.reference.scale)
            self.ref_rotation_var.set(self.doc.reference.rotation)
            self.ref_x_var.set(self.doc.reference.x)
            self.ref_y_var.set(self.doc.reference.y)
            self.ref_alpha_var.set(self.doc.reference.alpha)
            if self.doc.reference.path:
                try:
                    self._ref_image = Image.open(self.doc.reference.path).convert("RGBA")
                except (OSError, ValueError):
                    self.doc.reference = None
        self.doc.preserved_blocks = data.get("preserved_blocks", "")
        self.selection = None
        self._render_tool_panel()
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

    def save_project(self, _checked=False) -> str | None:
        path = self.project_path
        if path is None:
            filename, _ = QFileDialog.getSaveFileName(self, "Сохранить проект", "", "WT Tool project (*.wttool)")
            if not filename:
                return None
            path = Path(filename)
            if path.suffix.lower() != ".wttool":
                path = path.with_suffix(".wttool")
        path.write_text(self._serialize_doc(), encoding="utf-8")
        self.project_path = path
        self.update_status()
        return str(path)

    def open_project(self) -> None:
        filename, _ = QFileDialog.getOpenFileName(self, "Открыть проект", "", "WT Tool project (*.wttool)")
        if not filename:
            return
        state = Path(filename).read_text(encoding="utf-8")
        self.project_path = Path(filename)
        self._load_doc(state)
        self.history = [state]
        self.future.clear()

    def import_blk(self) -> None:
        filename, _ = QFileDialog.getOpenFileName(self, "Импорт .blk", "", "Dagor BLK (*.blk)")
        if not filename:
            return
        text = Path(filename).read_text(encoding="utf-8-sig", errors="replace")
        doc, warnings = import_sight_from_blk(text, name=Path(filename).stem)
        doc.canvas_background = self.doc.canvas_background
        self.doc = doc
        self.selection = None
        self.history = [self._serialize_doc()]
        self.future.clear()
        self._fit_canvas_to_primitives()
        self.draw_canvas()
        self.update_status()
        message = f"Импортировано элементов: {len(doc.primitives)}.\nНеграфические блоки сохранены."
        if warnings:
            message += "\n\nПредупреждения:\n" + "\n".join(warnings[:5])
        QMessageBox.information(self, "Импорт .blk", message)

    def _fit_canvas_to_primitives(self) -> None:
        points = [point for item in self.doc.primitives for point in item.points]
        if not points:
            return
        extent_x = max(abs(point[0]) for point in points)
        extent_y = max(abs(point[1]) for point in points)
        available_x = max(1.0, self.canvas.width() / 2 - 24)
        available_y = max(1.0, self.canvas.height() / 2 - 24)
        scale_x = available_x / extent_x if extent_x else 300.0
        scale_y = available_y / extent_y if extent_y else 300.0
        self.canvas_scale = max(0.5, min(7.0, scale_x, scale_y))
        self.offset_x = self.offset_y = 0.0

    def export_blk(self) -> str | None:
        if not self.doc.primitives and not self.doc.preserved_blocks.strip():
            QMessageBox.warning(self, "Экспорт .blk", "Холст пуст. Добавьте хотя бы один элемент.")
            return None

        export_dir = Path(self.wt_user_sights_path).expanduser() if self.wt_user_sights_path.strip() else None
        sights_root = _find_usersights_root(export_dir) if export_dir is not None else None
        if sights_root is None and self.wt_game_path.strip():
            game_dir = Path(self.wt_game_path).expanduser()
            game_sights_dir = game_dir if game_dir.name.casefold() == "usersights" else game_dir / "UserSights"
            sights_root = _find_usersights_root(game_sights_dir)
            if sights_root is not None:
                export_dir = game_sights_dir
        if sights_root is None:
            selected_dir = QFileDialog.getExistingDirectory(
                self,
                "Выберите папку UserSights или подпапку прицелов",
                str(export_dir or self.wt_game_path or Path.home()),
            )
            if not selected_dir:
                return None
            export_dir = Path(selected_dir).expanduser().resolve()
            sights_root = _find_usersights_root(export_dir)
            if sights_root is None:
                QMessageBox.warning(
                    self,
                    "Экспорт .blk",
                    "Выберите папку UserSights или существующую подпапку внутри неё.",
                )
                return None
        if export_dir is None:
            export_dir = sights_root
        if not export_dir.is_dir():
            export_dir = sights_root
        if self.wt_user_sights_path != str(export_dir):
            self.wt_user_sights_path = str(export_dir)
            self._save_settings()

        default_name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", self.doc.name).strip(" .")
        if not default_name:
            default_name = "Untitled"
        filename, _ = QFileDialog.getSaveFileName(
            self,
            "Экспорт прицела в UserSights",
            str(export_dir / f"{default_name}.blk"),
            "Dagor BLK (*.blk)",
        )
        if not filename:
            return None
        path = Path(filename)
        if path.suffix.lower() != ".blk":
            path = path.with_suffix(".blk")
        try:
            path.resolve().relative_to(sights_root.resolve())
        except ValueError:
            QMessageBox.warning(
                self,
                "Экспорт .blk",
                f"Сохраните прицел в папке UserSights или её подпапке:\n{sights_root}",
            )
            return None
        if path.exists():
            answer = QMessageBox.question(
                self,
                "Перезаписать прицел?",
                f"Файл уже существует:\n{path}\n\nПерезаписать?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return None
            if self.auto_backup:
                try:
                    shutil.copy2(path, path.with_suffix(path.suffix + ".bak"))
                except OSError as exc:
                    QMessageBox.critical(self, "Экспорт .blk", f"Не удалось создать резервную копию:\n{exc}")
                    return None
        try:
            path.write_text("\n".join(export_primitive_lines(self.doc)), encoding="utf-8")
        except OSError as exc:
            QMessageBox.critical(self, "Экспорт .blk", f"Не удалось записать файл:\n{path}\n\n{exc}")
            return None
        self.update_status()
        QMessageBox.information(
            self,
            "Экспорт .blk",
            f"Прицел сохранён внутри папки UserSights:\n{path}\n\n"
            "Если игра уже запущена, вернитесь к списку прицелов или перезапустите игру.",
        )
        return str(path)

    def import_reference(self) -> None:
        filename, _ = QFileDialog.getOpenFileName(self, "Выбрать референс", "", "Images (*.png *.jpg *.jpeg *.bmp)")
        if not filename:
            return
        try:
            self._ref_image = Image.open(filename).convert("RGBA")
        except (OSError, ValueError) as exc:
            QMessageBox.critical(self, "Референс", f"Не удалось открыть изображение:\n{exc}")
            return
        self.doc.reference = Reference(
            path=filename,
            x=self.ref_x_var.get(),
            y=self.ref_y_var.get(),
            scale=self.ref_scale_var.get(),
            rotation=self.ref_rotation_var.get(),
            alpha=self.ref_alpha_var.get(),
            visible=self.ref_visible_var,
            locked=not self.ref_free_move_var,
        )
        self._snapshot()
        self.draw_canvas()

    def _sync_ref_controls(self) -> None:
        if self.doc.reference is None:
            return
        self.doc.reference.visible = self.ref_visible_var
        self.doc.reference.locked = not self.ref_free_move_var
        self.doc.reference.scale = round(float(self.ref_scale_var.get()), 3)
        self.doc.reference.rotation = round(float(self.ref_rotation_var.get()), 2)
        self.doc.reference.x = round(float(self.ref_x_var.get()), 3)
        self.doc.reference.y = round(float(self.ref_y_var.get()), 3)
        self.doc.reference.alpha = round(float(self.ref_alpha_var.get()), 3)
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
        self._snapshot()
        self.draw_canvas()

    def update_status(self, cursor: Point | None = None) -> None:
        if not hasattr(self, "objects_list"):
            return
        count = len(self.doc.primitives)
        data_size = len("\n".join(export_primitive_lines(self.doc)).encode("utf-8"))
        position = f" | ({cursor[0]:.1f}, {cursor[1]:.1f})" if cursor else ""
        self.status_label.setText(f"Объектов: {count} | BLK: {data_size} байт{position}")
        self.objects_title_label.setText(f"Объекты ({count})")
        blocker = QSignalBlocker(self.objects_list)
        self.objects_list.clear()
        names = {
            "line": "Линия", "freehand": "Кривая",
            "quad": "Четырёхугольник", "hatch": "Штриховка",
        }
        for item in self.doc.primitives:
            self.objects_list.addItem(names.get(item.kind, item.kind))
        if self.selection is not None and 0 <= self.selection < count:
            self.objects_list.setCurrentRow(self.selection)
        del blocker


def main() -> None:
    app = QApplication.instance() or QApplication(sys.argv)
    configure_theme(app)
    window = App()
    window.show()
    app.exec()


if __name__ == "__main__":
    main()
