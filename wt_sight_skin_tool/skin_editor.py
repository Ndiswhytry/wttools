from __future__ import annotations

from collections import deque
from pathlib import Path
import shutil

from PIL import Image, ImageDraw
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtWidgets import (
    QColorDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

try:
    from .dagor import update_replace_tex_in_blk
    from .ui_theme import BG_INPUT, FG_MUTED
except ImportError:
    from dagor import update_replace_tex_in_blk
    from ui_theme import BG_INPUT, FG_MUTED


SUPPORTED_TEX_EXTS = {".dds", ".tga", ".png", ".jpg", ".jpeg", ".bmp"}


def _hex_to_rgba(hex_color: str, alpha: int) -> tuple[int, int, int, int]:
    h = hex_color.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    if len(h) != 6:
        return (216, 75, 75, alpha)
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), alpha)


def _qimage(image: Image.Image) -> QImage:
    rgba = image.convert("RGBA")
    return QImage(rgba.tobytes(), rgba.width, rgba.height, rgba.width * 4, QImage.Format.Format_RGBA8888).copy()


def flood_fill(
    image: Image.Image,
    start_x: int,
    start_y: int,
    fill_rgba: tuple[int, int, int, int],
    tolerance: int = 24,
) -> None:
    """In-place 4-connected flood fill on an RGBA Pillow image."""
    width, height = image.size
    if not (0 <= start_x < width and 0 <= start_y < height):
        return
    pixels = image.load()
    target = pixels[start_x, start_y]
    if target == fill_rgba:
        return

    def matches(color: tuple[int, int, int, int]) -> bool:
        return all(abs(color[i] - target[i]) <= tolerance for i in range(4))

    queue = deque([(start_x, start_y)])
    visited = {(start_x, start_y)}
    while queue:
        x, y = queue.popleft()
        pixels[x, y] = fill_rgba
        for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if 0 <= nx < width and 0 <= ny < height and (nx, ny) not in visited and matches(pixels[nx, ny]):
                visited.add((nx, ny))
                queue.append((nx, ny))


class SkinCanvas(QWidget):
    def __init__(self, editor: SkinEditorFrame) -> None:
        super().__init__()
        self.editor = editor
        self.setMouseTracking(True)
        self.setMinimumSize(320, 240)
        self.setStyleSheet(f"background: {BG_INPUT};")

    def paintEvent(self, _event) -> None:
        editor = self.editor
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#15181d"))
        image = editor.active_image
        if image is None:
            return
        shown = _qimage(image)
        width, height = image.width * editor.zoom, image.height * editor.zoom
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, editor.zoom < 2)
        painter.drawImage(QRectF(editor.offset_x, editor.offset_y, width, height), shown)
        if editor._shape_start is not None and editor._shape_current is not None:
            x1, y1 = editor._shape_start
            x2, y2 = editor._shape_current
            rect = QRectF(
                editor.offset_x + min(x1, x2) * editor.zoom,
                editor.offset_y + min(y1, y2) * editor.zoom,
                abs(x2 - x1) * editor.zoom,
                abs(y2 - y1) * editor.zoom,
            )
            painter.setPen(QPen(QColor(editor.brush_color), 2))
            if editor.skin_tool in {"rect"}:
                painter.drawRect(rect)
            elif editor.skin_tool == "ellipse":
                painter.drawEllipse(rect)
            elif editor.skin_tool == "line":
                painter.drawLine(
                    QPointF(editor.offset_x + x1 * editor.zoom, editor.offset_y + y1 * editor.zoom),
                    QPointF(editor.offset_x + x2 * editor.zoom, editor.offset_y + y2 * editor.zoom),
                )

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.editor._on_left_down(event.position().x(), event.position().y())
        elif event.button() in {Qt.MouseButton.MiddleButton, Qt.MouseButton.RightButton}:
            self.editor._on_pan_start(event.position().x(), event.position().y())

    def mouseMoveEvent(self, event) -> None:
        if event.buttons() & Qt.MouseButton.LeftButton:
            self.editor._on_left_drag(event.position().x(), event.position().y())
        elif event.buttons() & (Qt.MouseButton.MiddleButton | Qt.MouseButton.RightButton):
            self.editor._on_pan_move(event.position().x(), event.position().y())

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.editor._on_left_up(event.position().x(), event.position().y())

    def wheelEvent(self, event) -> None:
        self.editor._on_zoom(event.position().x(), event.position().y(), event.angleDelta().y())


class SkinEditorFrame(QWidget):
    """2D skin texture editor with drawing tools, zoom/pan, undo/redo, and UserSkins export."""

    def __init__(self, master: QWidget) -> None:
        super().__init__(master)
        self.skin_dir: Path | None = None
        self.blk_path: Path | None = None
        self.blk_text = ""
        self.textures: dict[str, Image.Image] = {}
        self.modified_textures: set[str] = set()
        self.active_tex_name: str | None = None
        self.undo_stack: list[Image.Image] = []
        self.redo_stack: list[Image.Image] = []
        self.skin_tool = "brush"
        self.brush_size = 14
        self.brush_alpha = 255
        self.brush_color = "#d84b4b"
        self.zoom = 1.0
        self.offset_x = 20.0
        self.offset_y = 20.0
        self._pan_start: tuple[float, float] | None = None
        self._shape_start: tuple[int, int] | None = None
        self._shape_current: tuple[int, int] | None = None
        self._last_pt: tuple[int, int] | None = None
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        sidebar = QWidget()
        sidebar.setFixedWidth(244)
        controls = QVBoxLayout(sidebar)
        controls.setContentsMargins(10, 10, 10, 10)
        controls.setSpacing(6)
        for text, callback in (
            ("Открыть папку скина...", self.import_skin_folder),
            ("Импорт текстуры...", self.import_single_texture),
            ("Экспорт скина...", self.export_skin),
        ):
            button = QPushButton(text)
            button.clicked.connect(callback)
            controls.addWidget(button)
        controls.addWidget(QLabel("ТЕКСТУРЫ СКИНА"))
        self.tex_list = QListWidget()
        self.tex_list.currentTextChanged.connect(self._select_texture_by_name)
        controls.addWidget(self.tex_list, 1)
        controls.addWidget(QLabel("ИНСТРУМЕНТЫ"))
        self.tool_buttons: list[QRadioButton] = []
        tools = (
            ("brush", "Кисть"), ("eraser", "Ластик"), ("line", "Линия"),
            ("rect", "Прямоугольник"), ("ellipse", "Эллипс"),
            ("fill", "Заливка"), ("eyedropper", "Пипетка"),
        )
        for key, label in tools:
            button = QRadioButton(label)
            button.setChecked(key == self.skin_tool)
            button.toggled.connect(lambda checked, value=key: setattr(self, "skin_tool", value) if checked else None)
            self.tool_buttons.append(button)
            controls.addWidget(button)
        form = QFormLayout()
        self.size_control = QSlider(Qt.Orientation.Horizontal)
        self.size_control.setRange(1, 100)
        self.size_control.setValue(self.brush_size)
        self.size_control.valueChanged.connect(lambda value: setattr(self, "brush_size", value))
        form.addRow("Размер:", self.size_control)
        self.alpha_control = QSlider(Qt.Orientation.Horizontal)
        self.alpha_control.setRange(1, 255)
        self.alpha_control.setValue(self.brush_alpha)
        self.alpha_control.valueChanged.connect(lambda value: setattr(self, "brush_alpha", value))
        form.addRow("Непрозрачность:", self.alpha_control)
        controls.addLayout(form)
        color_row = QHBoxLayout()
        self.color_label = QLabel(self.brush_color)
        color_button = QPushButton("Цвет...")
        color_button.clicked.connect(self._pick_color)
        color_row.addWidget(self.color_label, 1)
        color_row.addWidget(color_button)
        controls.addLayout(color_row)
        history = QHBoxLayout()
        undo_button, redo_button = QPushButton("Отменить"), QPushButton("Повторить")
        undo_button.clicked.connect(self.undo)
        redo_button.clicked.connect(self.redo)
        history.addWidget(undo_button)
        history.addWidget(redo_button)
        controls.addLayout(history)
        self.info_label = QLabel("Текстура не загружена")
        self.info_label.setWordWrap(True)
        self.info_label.setStyleSheet(f"color: {FG_MUTED};")
        controls.addWidget(self.info_label)
        layout.addWidget(sidebar)
        self.canvas = SkinCanvas(self)
        layout.addWidget(self.canvas, 1)

    @property
    def active_image(self) -> Image.Image | None:
        return self.textures.get(self.active_tex_name) if self.active_tex_name is not None else None

    def _pick_color(self) -> None:
        color = QColorDialog.getColor(QColor(self.brush_color), self, "Выбор цвета")
        if color.isValid():
            self.brush_color = color.name()
            self.color_label.setText(self.brush_color)

    def _configured_user_skins_dir(self) -> str:
        return str(getattr(self.window(), "wt_user_skins_path", "")).strip()

    def import_skin_folder(self, initial_dir: str | None = None) -> None:
        initial = initial_dir or self._configured_user_skins_dir()
        folder = QFileDialog.getExistingDirectory(self, "Выберите папку скина (UserSkins/...)", initial)
        if not folder:
            return
        path = Path(folder)
        self.skin_dir = path
        self.textures.clear()
        self.modified_textures.clear()
        self.tex_list.clear()
        self.active_tex_name = None
        self.blk_path = None
        self.blk_text = ""
        blk_files = list(path.glob("*.blk"))
        if blk_files:
            self.blk_path = blk_files[0]
            self.blk_text = self.blk_path.read_text(encoding="utf-8-sig", errors="replace")
        for item in sorted(path.iterdir()):
            if item.is_file() and item.suffix.lower() in SUPPORTED_TEX_EXTS:
                try:
                    self.textures[item.name] = Image.open(item).convert("RGBA")
                    self.tex_list.addItem(item.name)
                except (OSError, ValueError):
                    continue
        if not self.textures:
            QMessageBox.warning(self, "Скины", "В выбранной папке не удалось загрузить текстуры (.dds/.tga/.png).")
            return
        self.tex_list.setCurrentRow(0)

    def import_single_texture(self) -> None:
        filename, _ = QFileDialog.getOpenFileName(
            self,
            "Импорт текстуры",
            self._configured_user_skins_dir(),
            "Textures (*.dds *.tga *.png *.jpg *.jpeg *.bmp)",
        )
        if not filename:
            return
        path = Path(filename)
        try:
            image = Image.open(path).convert("RGBA")
        except (OSError, ValueError) as exc:
            QMessageBox.critical(self, "Ошибка текстуры", f"Не удалось открыть {path.name}:\n{exc}")
            return
        self.textures[path.name] = image
        items = [self.tex_list.item(index).text() for index in range(self.tex_list.count())]
        if path.name not in items:
            self.tex_list.addItem(path.name)
        self.tex_list.setCurrentRow([self.tex_list.item(i).text() for i in range(self.tex_list.count())].index(path.name))

    def _select_texture_by_name(self, name: str) -> None:
        if not name or name not in self.textures:
            return
        self.active_tex_name = name
        self.undo_stack.clear()
        self.redo_stack.clear()
        image = self.active_image
        if image is not None:
            self.zoom = min(1.0, 720 / max(image.width, image.height))
            self.offset_x = self.offset_y = 20.0
            self.info_label.setText(f"{name}\n{image.width}x{image.height} px")
        self.redraw()

    def _push_undo(self) -> None:
        if self.active_image is None:
            return
        self.undo_stack.append(self.active_image.copy())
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

    def _to_image_coords(self, x: float, y: float) -> tuple[int, int]:
        return int((x - self.offset_x) / self.zoom), int((y - self.offset_y) / self.zoom)

    def _on_left_down(self, x: float, y: float) -> None:
        image = self.active_image
        if image is None or self.active_tex_name is None:
            return
        ix, iy = self._to_image_coords(x, y)
        if self.skin_tool == "eyedropper":
            if 0 <= ix < image.width and 0 <= iy < image.height:
                r, g, b, _ = image.getpixel((ix, iy))
                self.brush_color = f"#{r:02x}{g:02x}{b:02x}"
                self.color_label.setText(self.brush_color)
            return
        self._push_undo()
        if self.skin_tool == "fill":
            flood_fill(image, ix, iy, _hex_to_rgba(self.brush_color, self.brush_alpha))
            self.modified_textures.add(self.active_tex_name)
            self.redraw()
            return
        if self.skin_tool in {"line", "rect", "ellipse"}:
            self._shape_start = self._shape_current = (ix, iy)
            self.redraw()
            return
        self._last_pt = (ix, iy)
        self._draw_stroke_segment(image, (ix, iy), (ix, iy), self.skin_tool)
        self.modified_textures.add(self.active_tex_name)
        self.redraw()

    def _on_left_drag(self, x: float, y: float) -> None:
        image = self.active_image
        if image is None or self.active_tex_name is None:
            return
        ix, iy = self._to_image_coords(x, y)
        if self.skin_tool in {"line", "rect", "ellipse"} and self._shape_start is not None:
            self._shape_current = (ix, iy)
            self.canvas.update()
        elif self.skin_tool in {"brush", "eraser"} and self._last_pt is not None:
            self._draw_stroke_segment(image, self._last_pt, (ix, iy), self.skin_tool)
            self._last_pt = (ix, iy)
            self.modified_textures.add(self.active_tex_name)
            self.redraw()

    def _on_left_up(self, x: float, y: float) -> None:
        image = self.active_image
        if image is None or self.active_tex_name is None:
            return
        if self.skin_tool in {"line", "rect", "ellipse"} and self._shape_start is not None:
            x2, y2 = self._to_image_coords(x, y)
            x1, y1 = self._shape_start
            overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
            draw = ImageDraw.Draw(overlay)
            rgba = _hex_to_rgba(self.brush_color, self.brush_alpha)
            width = max(1, self.brush_size)
            if self.skin_tool == "line":
                draw.line([(x1, y1), (x2, y2)], fill=rgba, width=width)
            else:
                bounds = (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))
                if self.skin_tool == "rect":
                    draw.rectangle(bounds, outline=rgba, width=width)
                else:
                    draw.ellipse(bounds, outline=rgba, width=width)
            image.alpha_composite(overlay)
            self.modified_textures.add(self.active_tex_name)
            self._shape_start = self._shape_current = None
            self.redraw()
        self._last_pt = None

    def _draw_stroke_segment(self, image: Image.Image, first: tuple[int, int], second: tuple[int, int], tool: str) -> None:
        size = max(1, self.brush_size)
        radius = size / 2
        if tool == "eraser":
            draw = ImageDraw.Draw(image)
            draw.line([first, second], fill=(0, 0, 0, 0), width=size)
            draw.ellipse((second[0] - radius, second[1] - radius, second[0] + radius, second[1] + radius), fill=(0, 0, 0, 0))
            return
        overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)
        color = _hex_to_rgba(self.brush_color, self.brush_alpha)
        draw.line([first, second], fill=color, width=size)
        draw.ellipse((second[0] - radius, second[1] - radius, second[0] + radius, second[1] + radius), fill=color)
        image.alpha_composite(overlay)

    def _on_zoom(self, x: float, y: float, delta: int) -> None:
        if self.active_image is None:
            return
        old = self.zoom
        self.zoom = max(0.05, min(16.0, self.zoom * (1.15 if delta > 0 else 0.87)))
        self.offset_x = x - (x - self.offset_x) * (self.zoom / old)
        self.offset_y = y - (y - self.offset_y) * (self.zoom / old)
        self.redraw()

    def _on_pan_start(self, x: float, y: float) -> None:
        self._pan_start = (x, y)

    def _on_pan_move(self, x: float, y: float) -> None:
        if self._pan_start is None:
            return
        self.offset_x += x - self._pan_start[0]
        self.offset_y += y - self._pan_start[1]
        self._pan_start = (x, y)
        self.redraw()

    def redraw(self) -> None:
        self.canvas.update()

    def export_skin(self) -> str | None:
        if not self.textures:
            QMessageBox.warning(self, "Экспорт скина", "Сначала импортируйте скин или текстуру.")
            return None
        initial = self._configured_user_skins_dir() or (str(self.skin_dir.parent) if self.skin_dir else "")
        folder = QFileDialog.getExistingDirectory(self, "Выберите папку для экспорта скина (например UserSkins/my_skin)", initial)
        if not folder:
            return None
        target_dir = Path(folder)
        if target_dir.name.lower().startswith("template_"):
            answer = QMessageBox.warning(
                self,
                "Предупреждение",
                "Вы пытаетесь экспортировать прямо в папку шаблона template_*.\nРекомендуется создать новую папку скина. Продолжить?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return None
        target_dir.mkdir(parents=True, exist_ok=True)
        blk_content = self.blk_text
        for name, image in self.textures.items():
            source = (self.skin_dir / name) if self.skin_dir else None
            if name in self.modified_textures or source is None or not source.exists():
                output_name = Path(name).with_suffix(".tga").name
                output = target_dir / output_name
                if output.exists():
                    shutil.copy2(output, output.with_suffix(output.suffix + ".bak"))
                image.save(output, format="TGA")
                if blk_content and output_name.lower() != name.lower():
                    blk_content = update_replace_tex_in_blk(blk_content, name, output_name)
            else:
                output = target_dir / name
                if source.resolve() != output.resolve():
                    if output.exists():
                        shutil.copy2(output, output.with_suffix(output.suffix + ".bak"))
                    shutil.copy2(source, output)
        if self.blk_path is not None and blk_content:
            output_blk = target_dir / self.blk_path.name
            if output_blk.exists():
                shutil.copy2(output_blk, output_blk.with_suffix(output_blk.suffix + ".bak"))
            output_blk.write_text(blk_content, encoding="utf-8")
        QMessageBox.information(self, "Экспорт скина", f"Скин успешно экспортирован в:\n{target_dir}")
        return str(target_dir)
