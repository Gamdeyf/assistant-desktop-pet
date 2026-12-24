"""悬浮窗布局编辑窗口:所见即所得预览 + 组件拖入拖出。

画布按大窗口真实比例渲染实际控件(皮肤帧/对话泡/输入框),
右侧组件面板可拖入画布添加,画布内组件拖到画布外移除。
对话泡与输入框各最多一个;桌宠必需不可移除。
"""
import os
import sys

# 支持直接从 UI 目录运行:把包根(src/python)加入 sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QMimeData, QPoint, QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QDrag, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QHBoxLayout,
    QWidget,
)

from Modules.Stream import Config, Module
from Services.elf import Elf
from UI.bubble import SpeechBubble
from UI.nowheel import NoWheelDoubleSpinBox, NoWheelSlider
from UI.setting import ColorButton
from UI.style import load_style

module = Module("LayoutEditor")

MIME = "ark/component"

# 大窗口下各组件的位置与大小,均为相对窗口的比例 [x, y, w, h]
DEFAULT_LARGE_LAYOUT = {
    "pet": [0.03, 0.03, 0.94, 0.50],
    "input": [0.03, 0.56, 0.74, 0.08],
    "display": [0.03, 0.66, 0.94, 0.28],
}

BASE_LABELS = {"pet": "桌宠", "input": "输入框", "display": "对话泡"}

# 组件面板可选项(kind, 显示名)
PALETTE = [("display", "对话泡"), ("input", "输入框")]

# 拖入新组件的默认尺寸(比例宽,高),中心对准松手点
ADD_DEFAULT_SIZE = {"display": (0.55, 0.24), "input": (0.55, 0.09)}


def component_label(name: str) -> str:
    if name in BASE_LABELS:
        return BASE_LABELS[name]
    if name.startswith("display"):
        return f"对话泡 {name[len('display'):]}"
    return name


def clamp_layout(values) -> list:
    """把比例限制在窗口内,并保证最小尺寸。"""
    x, y, w, h = [float(v) for v in values]
    w = min(max(w, 0.03), 1.0)
    h = min(max(h, 0.03), 1.0)
    x = min(max(x, 0.0), 1.0 - w)
    y = min(max(y, 0.0), 1.0 - h)
    return [x, y, w, h]


def normalize_layout(layout: dict | None) -> dict:
    """pet 必需(缺失补默认);input/display* 按存在保留,非法值丢弃。"""
    layout = layout or {}
    result = {}
    try:
        result["pet"] = clamp_layout(layout["pet"])
    except Exception:
        result["pet"] = list(DEFAULT_LARGE_LAYOUT["pet"])
    for name, vals in layout.items():
        if name == "input" or name.startswith("display"):
            try:
                result[name] = clamp_layout(vals)
            except Exception:
                pass
    return result


# 兼容旧调用(固定三件套)
def merged_layout(layout: dict | None) -> dict:
    layout = layout or {}
    result = {}
    for name in BASE_LABELS:
        try:
            result[name] = clamp_layout(layout.get(name, DEFAULT_LARGE_LAYOUT[name]))
        except Exception:
            result[name] = list(DEFAULT_LARGE_LAYOUT[name])
    return result


def paint_component_preview(painter, rect, kind, bubble, pet_pix=None, style="oval"):
    """在 rect 内绘制某类控件的外观预览(供组件行与拖拽阴影复用)。"""
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    fill = QColor(bubble.get("bg_color", "#1c1c2a"))
    try:
        fill.setAlpha(min(255, max(0, int(bubble.get("bg_alpha", 235)))))
    except (TypeError, ValueError):
        fill.setAlpha(235)
    border = QColor(bubble.get("border_color", "#89b4fa"))

    if kind == "pet":
        if pet_pix is not None and not pet_pix.isNull():
            scaled = pet_pix.scaled(
                rect.width() - 8, rect.height() - 4,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            painter.drawPixmap(
                int(rect.center().x() - scaled.width() / 2),
                int(rect.center().y() - scaled.height() / 2),
                scaled,
            )
        return

    if kind != "display":  # input
        box = QRectF(rect.left() + 4, rect.center().y() - 11,
                     rect.width() - 8, 22)
        painter.setPen(QPen(border, 1.2))
        painter.setBrush(QColor(40, 40, 40, 160))
        painter.drawRoundedRect(box, 5, 5)
        painter.setPen(QPen(QColor(230, 230, 230), 1))
        painter.drawLine(
            int(box.left() + 8), int(box.top() + 5),
            int(box.left() + 8), int(box.bottom() - 5))
        return

    # 对话泡:按样式绘制微缩版
    body = QRectF(rect.left() + 6, rect.top() + 5,
                  rect.width() - 12, rect.height() - 16)
    painter.setPen(QPen(border, 1.2))
    painter.setBrush(fill)
    cx, cy = body.center().x(), body.center().y()

    if style == "spiky":
        import math as _math
        a, b = body.width() / 2, body.height() / 2
        path = QPainterPath()
        steps = 10
        for i in range(steps + 1):
            ang = 2 * _math.pi * i / steps
            f = 1.0 if i % 2 == 0 else 0.78
            x = cx + a * f * _math.cos(ang)
            y = cy + b * f * _math.sin(ang)
            if i == 0:
                path.moveTo(x, y)
            else:
                path.lineTo(x, y)
        path.closeSubpath()
        painter.drawPath(path)
    elif style == "thought":
        painter.drawEllipse(body)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        r1 = min(body.width(), body.height()) * 0.16
        bx = body.left() + body.width() * 0.35
        by = body.bottom()
        painter.drawEllipse(QPointF(bx, by + r1 * 0.9), r1, r1)
        painter.drawEllipse(QPointF(bx - r1, by + r1 * 2.1), r1 * 0.6, r1 * 0.6)
    else:  # oval
        path = QPainterPath()
        path.addEllipse(body)
        tail = QPainterPath()
        tail.moveTo(cx - 6, body.bottom() - 3)
        tail.lineTo(cx - 12, body.bottom() + 7)
        tail.lineTo(cx + 4, body.bottom() - 5)
        tail.closeSubpath()
        painter.drawPath(path.united(tail))
    # 示意文字行(喊话泡空间小,画两行)
    if style != "spiky":
        painter.setPen(QPen(border.lighter(150), 1))
    else:
        painter.setPen(QPen(border.lighter(150), 1))
    line_y = cy - 4
    rows = 3 if style != "spiky" else 2
    for i in range(rows):
        w = (body.width() - 20) * (1.0 if i < rows - 1 else 0.6)
        painter.drawLine(
            int(cx - w / 2), int(line_y), int(cx + w / 2), int(line_y))
        line_y += 6


class PreviewWidget(QWidget):
    """组件行右侧的可拖预览:拖到画布添加,双击添加。

    raw 形如 "display/spiky"、"input"、"pet"。
    """

    add_requested = Signal(str)

    def __init__(self, raw: str, config: Config, parent=None):
        super().__init__(parent)
        self.raw = raw
        kind, _, style = raw.partition("/")
        self.kind = kind
        self.style = style or "oval"
        self.set = config
        self.pet_pix = QPixmap()
        self.setFixedSize(150, 52)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self._press_pos = None

    def set_pet_pixmap(self, pix: QPixmap):
        self.pet_pix = pix
        self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        rect = self.rect().adjusted(2, 2, -2, -2)
        bubble = self.set.bubble if isinstance(self.set.bubble, dict) else {}
        paint_component_preview(painter, rect, self.kind, bubble,
                                self.pet_pix, self.style)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_pos = event.position().toPoint()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.kind == "pet":
            return  # 桌宠必需,不提供拖拽添加
        if (self._press_pos is not None
                and event.buttons() & Qt.MouseButton.LeftButton
                and (event.position().toPoint() - self._press_pos).manhattanLength() > 6):
            self._press_pos = None
            drag = QDrag(self)
            mime = QMimeData()
            mime.setData(MIME, self.raw.encode())
            drag.setMimeData(mime)
            pix = QPixmap(self.size() * 2)
            pix.setDevicePixelRatio(2.0)
            pix.fill(Qt.GlobalColor.transparent)
            self.render(pix)
            drag.setPixmap(pix)
            drag.setHotSpot(self.rect().center())
            drag.exec(Qt.DropAction.CopyAction)
        super().mouseMoveEvent(event)

    def mouseDoubleClickEvent(self, _event):
        if self.kind != "pet":
            self.add_requested.emit(self.raw)
        super().mouseDoubleClickEvent(_event)


class ComponentRow(QWidget):
    """组件库横条:左侧类型名,右侧一个或多个外观预览(可拖)。"""

    add_requested = Signal(str)

    def __init__(self, raws, title, config, parent=None):
        super().__init__(parent)
        if isinstance(raws, str):
            raws = [raws]
        self.previews = []
        row = QHBoxLayout(self)
        row.setContentsMargins(2, 2, 2, 2)
        row.setSpacing(4)
        name = QLabel(title)
        name.setFixedWidth(64)
        name.setStyleSheet("color: #cdd6f4;")
        row.addWidget(name)
        for raw in raws:
            preview = PreviewWidget(raw, config, self)
            preview.add_requested.connect(self.add_requested)
            row.addWidget(preview)
            self.previews.append(preview)
        row.addStretch(1)
        self.setFixedHeight(56)

    def set_pet_pixmap(self, pix):
        for preview in self.previews:
            preview.set_pet_pixmap(pix)


class LayoutCanvas(QWidget):
    """所见即所得画布:真实控件预览,拖动调整,拖出移除,面板拖入添加。"""

    changed = Signal()
    selected_changed = Signal(str)
    drop_requested = Signal(str, QPoint)   # (raw 组件标识, 画布内落点)

    def __init__(self, layout=None, pet_ratio=1.0, window_ratio=1.0, parent=None):
        super().__init__(parent)
        self.setObjectName("layoutCanvas")
        self.setMinimumSize(0, 0)
        self.setAcceptDrops(True)

        self._pet_ratio = pet_ratio or 1.0
        self._window_ratio = window_ratio or 1.0
        self._ref_width = 0
        self._ref_height = 0
        self._pet_pix = QPixmap()
        self._pet_box = (0.0, 0.0, 1.0, 1.0)
        self._widgets: dict[str, QWidget] = {}
        self._rects = normalize_layout(layout)
        self._drag = None
        self._selected = "pet"
        self._rebuild_widgets()
        self._apply_boxes()
        self._select("pet")

    # ---------------- 组件构建 ----------------
    def _make_widget(self, name: str) -> QWidget:
        if name.startswith("display"):
            bubble = SpeechBubble(self)
            bubble.apply_config()
            bubble.edit.setPlainText("这里是回复效果的预览文字……")
            bubble.edit.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            bubble.show()
            return bubble
        if name == "input":
            line = QLineEdit(self)
            line.setPlaceholderText("和我说点什么...")
            line.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            line.show()
            return line
        pet = QLabel(self)
        pet.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pet.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        pet.show()
        return pet

    def _rebuild_widgets(self):
        for old in self._widgets.values():
            old.deleteLater()
        self._widgets = {}
        for name in self._rects:
            self._widgets[name] = self._make_widget(name)

    def set_pet_source(self, image_path: str, content_box=None):
        """设置桌宠预览图(当前皮肤首帧)与角色可见内容边界。"""
        self._pet_pix = QPixmap(image_path) if image_path else QPixmap()
        self._pet_box = content_box or (0.0, 0.0, 1.0, 1.0)
        self._apply_boxes()
        self.update()

    # ---------------- 增删 ----------------
    def add_component(self, kind: str, center_px: QPoint | None = None) -> str:
        """添加组件;对话泡与输入框唯一,重复添加时替换旧的。"""
        if kind not in ("input", "display"):
            return ""
        if kind == "display":
            for name in [k for k in self._rects if k.startswith("display")]:
                del self._rects[name]
        elif kind == "input" and "input" in self._rects:
            del self._rects["input"]
        base = DEFAULT_LARGE_LAYOUT[kind]
        # 新组件用较小的默认尺寸,保证能完整落在松手点周围
        add_size = ADD_DEFAULT_SIZE.get(kind, (base[2], base[3]))
        w, h = add_size
        if center_px is not None and self.width() > 0 and self.height() > 0:
            x = center_px.x() / self.width() - w / 2
            y = center_px.y() / self.height() - h / 2
        else:
            x, y = base[0], base[1]
        self._rects[kind] = clamp_layout([x, y, w, h])
        self._rebuild_widgets()
        self._apply_boxes()
        self._select(kind)
        self.changed.emit()
        return kind

    def remove_component(self, name: str) -> bool:
        if name == "pet" or name not in self._rects:
            return False
        del self._rects[name]
        self._rebuild_widgets()
        self._apply_boxes()
        self._select("pet")
        self.changed.emit()
        return True

    def has_input(self) -> bool:
        return "input" in self._rects

    def has_display(self) -> bool:
        return any(k.startswith("display") for k in self._rects)

    def select(self, name: str):
        if name in self._widgets:
            self._select(name)

    def refresh_bubble_style(self):
        """气泡外观设置变化后刷新预览。"""
        for name, widget in self._widgets.items():
            if name.startswith("display"):
                widget.apply_config()
                widget.edit.setPlainText("这里是回复效果的预览文字……")

    # ---------------- 布局 ----------------
    def ratios(self) -> dict:
        return {name: list(vals) for name, vals in self._rects.items()}

    def set_layout(self, layout: dict | None):
        self._rects = normalize_layout(layout)
        self._rebuild_widgets()
        self._apply_boxes()

    def set_reference(self, pet_ratio: float, window_ratio: float,
                      ref_width: int = 0, ref_height: int = 0):
        self._pet_ratio = pet_ratio or 1.0
        self._window_ratio = window_ratio or 1.0
        if ref_width > 0:
            self._ref_width = ref_width
        if ref_height > 0:
            self._ref_height = ref_height
        self._apply_boxes()

    def _px_rect(self, name: str) -> QRect:
        x, y, w, h = self._rects[name]
        width, height = self.width(), self.height()
        return QRect(
            round(x * width),
            round(y * height),
            max(1, round(w * width)),
            max(1, round(h * height)),
        )

    def _apply_boxes(self):
        for name, widget in self._widgets.items():
            rect = self._px_rect(name)
            widget.setGeometry(rect)
            if name == "pet" and not self._pet_pix.isNull():
                widget.setPixmap(self._pet_pix.scaled(
                    rect.size(),
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                ))
            elif name.startswith("display"):
                pet = self._px_rect("pet")
                widget.set_target(QPoint(pet.center().x() - rect.x(),
                                         pet.center().y() - rect.y()))
                # 预览缩放:固定像素的尾巴/边距/字号按画布与真实窗宽比例换算
                if self._ref_width > 0:
                    widget.set_scale(self.width() / self._ref_width)
        self.update()

    def _set_from_px(self, name: str, rect: QRect):
        width = max(1, self.width())
        height = max(1, self.height())
        self._rects[name] = clamp_layout([
            rect.x() / width, rect.y() / height,
            rect.width() / width, rect.height() / height,
        ])
        self._apply_boxes()

    def _select(self, name: str):
        self._selected = name
        self.update()
        self.selected_changed.emit(name)

    # ---------------- 绘制编辑框线 ----------------
    def _visual_rect(self, name: str) -> QRect:
        """组件的视觉边界(框线/手柄/命中区统一使用,所见即所得)。"""
        widget = self._widgets[name]
        r = widget.geometry()
        if name.startswith("display"):
            inner = widget.visual_rect()
            return QRect(r.x() + int(inner.x()), r.y() + int(inner.y()),
                         max(8, int(inner.width())), max(8, int(inner.height())))
        if name == "pet" and not self._pet_pix.isNull():
            scaled = self._pet_pix.scaled(
                r.size(), Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation)
            return QRect(r.center().x() - scaled.width() // 2,
                         r.center().y() - scaled.height() // 2,
                         scaled.width(), scaled.height())
        return r

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        # 画布背景
        painter.fillRect(self.rect(), QColor(20, 20, 30, 200))
        pen = QPen(QColor(255, 255, 255, 70))
        pen.setStyle(Qt.PenStyle.DashLine)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 6, 6)
        # 组件编辑框线:贴合视觉边界(气泡本体/居中后的帧图),而非控件矩形
        for name in self._widgets:
            r = self._visual_rect(name).adjusted(0, 0, -1, -1)
            if name == self._selected:
                pen2 = QPen(QColor("#f9e2af"), 2, Qt.PenStyle.DashLine)
            else:
                pen2 = QPen(QColor(137, 180, 250, 140), 1, Qt.PenStyle.DashLine)
            painter.setPen(pen2)
            painter.drawRect(r)
            if name == self._selected:
                # 缩放手柄:贴在视觉框右下角(用完必须恢复 NoBrush,防止泄漏填充)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor("#f9e2af"))
                painter.drawRect(r.right() - 9, r.bottom() - 9, 10, 10)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(pen2)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._apply_boxes()

    # ---------------- 鼠标:移动/缩放/拖出移除 ----------------
    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return super().mousePressEvent(event)
        pos = event.position().toPoint()
        for name in reversed(list(self._widgets)):
            # 命中用视觉框,但拖动基准必须是控件矩形(否则气泡每拖一次缩一圈)
            vr = self._visual_rect(name)
            corner = QRect(vr.right() - 12, vr.bottom() - 12, 14, 14)
            widget_rect = QRect(self._widgets[name].geometry())
            if corner.contains(pos):
                self._drag = ("resize", name, pos, widget_rect)
                self._select(name)
                return
            if vr.contains(pos):
                self._drag = ("move", name, pos, widget_rect)
                self._select(name)
                return
        return super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag is None:
            return super().mouseMoveEvent(event)
        mode, name, start, start_rect = self._drag
        diff = event.position().toPoint() - start
        rect = QRect(start_rect)
        if mode == "move":
            rect.translate(diff)
        elif name == "pet":
            rect = self._resize_pet(start_rect, diff)
        else:
            rect.setWidth(max(24, start_rect.width() + diff.x()))
            rect.setHeight(max(18, start_rect.height() + diff.y()))
        self._set_from_px(name, rect)

    def _resize_pet(self, start_rect: QRect, diff) -> QRect:
        """人物按固定长宽比缩放,以变化更大的方向为准。"""
        ratio = self._pet_ratio
        if abs(diff.x()) >= abs(diff.y()):
            new_w = max(24, start_rect.width() + diff.x())
            new_h = max(18, round(new_w / ratio))
        else:
            new_h = max(18, start_rect.height() + diff.y())
            new_w = max(24, round(new_h * ratio))
        new_w = min(new_w, max(1, self.width() - start_rect.x()))
        new_h = min(new_h, max(1, self.height() - start_rect.y()))
        if new_w / max(1, new_h) > ratio:
            new_w = max(1, round(new_h * ratio))
        else:
            new_h = max(1, round(new_w / ratio))
        return QRect(start_rect.x(), start_rect.y(), new_w, new_h)

    def mouseReleaseEvent(self, event):
        if self._drag is not None:
            mode, name, _start, _rect = self._drag
            self._drag = None
            # 拖出画布外松手 = 移除该组件(桌宠除外)
            if event.position().toPoint() not in self.rect():
                self.remove_component(name)
            else:
                self.changed.emit()
            return
        super().mouseReleaseEvent(event)

    # ---------------- 面板拖入 ----------------
    def dragEnterEvent(self, event):
        if event.mimeData().hasFormat(MIME):
            event.acceptProposedAction()

    def dragMoveEvent(self, event):
        if event.mimeData().hasFormat(MIME):
            event.acceptProposedAction()

    def dropEvent(self, event):
        if not event.mimeData().hasFormat(MIME):
            return
        raw = bytes(event.mimeData().data(MIME)).decode()
        self.drop_requested.emit(raw, event.position().toPoint())
        event.acceptProposedAction()


class CanvasHolder(QWidget):
    """让画布保持与大窗口一致的宽高比,居中显示。"""

    def __init__(self, canvas: QWidget, ratio: float, parent=None):
        super().__init__(parent)
        self.canvas = canvas
        self.canvas.setParent(self)
        self.ratio = max(0.05, ratio)
        self.setMinimumSize(260, 300)

    def set_ratio(self, ratio: float):
        self.ratio = max(0.05, ratio)
        self._place()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._place()

    def _place(self):
        width, height = self.width(), self.height()
        if width <= 0 or height <= 0:
            return
        if width / height > self.ratio:
            canvas_w, canvas_h = int(height * self.ratio), height
        else:
            canvas_w, canvas_h = width, int(width / self.ratio)
        self.canvas.setGeometry(
            (width - canvas_w) // 2,
            (height - canvas_h) // 2,
            max(1, canvas_w),
            max(1, canvas_h),
        )


class LayoutEditor(QWidget):
    """页面布局与气泡设置窗口。"""

    saved = Signal()

    def __init__(self, config: Config | None = None, parent=None):
        super().__init__(parent)
        self.set = config or Config()
        self.setObjectName("layoutEditor")
        module.log_write("打开布局编辑器")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setWindowTitle("页面布局与气泡设置")
        self.setWindowFlags(
            Qt.WindowType.Window | Qt.WindowType.WindowStaysOnTopHint
        )
        self.resize(1020, 680)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(8)

        self._ref_width, self._ref_height = self._reference_size()
        self._pet_ratio = self._sprite_ratio()
        self.ref_label = QLabel()
        self.ref_label.setStyleSheet("color: #a6adc8;")
        root.addWidget(self.ref_label)
        self._update_ref_label()

        title = QLabel(
            "画布为真实效果预览:拖动移动,拖右下角缩放;"
            "从右侧「可用组件」拖入添加,拖出画布即移除(桌宠除外)")
        title.setStyleSheet("color: #a6adc8;")
        title.setWordWrap(True)
        root.addWidget(title)

        body = QHBoxLayout()
        body.setSpacing(12)

        window_ratio = self._ref_width / max(1, self._ref_height)
        self.canvas = LayoutCanvas(
            self.set.window.get("large_layout"),
            pet_ratio=self._pet_ratio,
            window_ratio=window_ratio,
        )
        self.canvas.set_reference(self._pet_ratio, window_ratio,
                                  self._ref_width, self._ref_height)
        self.canvas.drop_requested.connect(self._add_from_palette)
        skin = self._current_skin()
        self.canvas.set_pet_source(self._pet_frame_path(),
                                   skin.content_box if skin else None)
        self.rows = {}
        self.canvas_holder = CanvasHolder(self.canvas, window_ratio)
        body.addWidget(self.canvas_holder, 1)

        form = QVBoxLayout()
        form.setSpacing(8)

        # ---- 组件库:每类控件一行,右侧重样式预览,拖入画布 ----
        form.addWidget(QLabel("组件库(拖入画布 / 双击添加):"))
        self.rows = {}
        for raws, title in [
            (["pet"], "桌宠"),
            (["display/oval", "display/spiky", "display/thought"], "对话泡"),
            (["input"], "输入框"),
        ]:
            row = ComponentRow(raws, title, self.set)
            row.add_requested.connect(lambda r: self._add_from_palette(r))
            form.addWidget(row)
            self.rows[raws[0]] = row
        tip = QLabel("对话泡与输入框唯一:再拖入会替换旧的(含样式)")
        tip.setStyleSheet("color: #a6adc8;")
        form.addWidget(tip)
        # 桌宠行预览当前皮肤首帧
        self.rows["pet"].set_pet_pixmap(QPixmap(self._pet_frame_path()))

        # ---- 气泡设置 ----
        bubble = self.set.bubble if isinstance(self.set.bubble, dict) else {}
        form.addWidget(QLabel("对话泡设置:"))

        dur_row = QHBoxLayout()
        dur_row.addWidget(QLabel("流式停留(秒):"))
        self.stream_hide_spin = self._int_spin(bubble.get("stream_hide_s", 10), 1, 300)
        dur_row.addWidget(self.stream_hide_spin)
        dur_row.addWidget(QLabel("普通停留(秒):"))
        self.reply_hide_spin = self._int_spin(bubble.get("reply_hide_s", 30), 1, 600)
        dur_row.addWidget(self.reply_hide_spin)
        dur_row.addWidget(QLabel("字号(0=默认):"))
        self.font_spin = self._int_spin(bubble.get("font_size", 0), 0, 40)
        self.font_spin.valueChanged.connect(self._on_bubble_visual_changed)
        dur_row.addWidget(self.font_spin)
        form.addLayout(dur_row)

        alpha_row = QHBoxLayout()
        alpha_row.addWidget(QLabel("背景不透明度:"))
        self.alpha_slider = NoWheelSlider(Qt.Orientation.Horizontal)
        self.alpha_slider.setRange(0, 255)
        self.alpha_slider.setValue(self._clamp(bubble.get("bg_alpha", 235), 0, 255))
        self.alpha_label = QLabel(str(self.alpha_slider.value()))
        self.alpha_slider.valueChanged.connect(self._on_alpha_changed)
        alpha_row.addWidget(self.alpha_slider, 1)
        alpha_row.addWidget(self.alpha_label)
        form.addLayout(alpha_row)

        color_row = QHBoxLayout()
        color_row.addWidget(QLabel("背景色:"))
        self.bg_btn = ColorButton(str(bubble.get("bg_color", "#1c1c2a")))
        self.bg_btn.color_changed.connect(self._on_bubble_visual_changed)
        color_row.addWidget(self.bg_btn)
        color_row.addWidget(QLabel("边框色:"))
        self.border_btn = ColorButton(str(bubble.get("border_color", "#89b4fa")))
        self.border_btn.color_changed.connect(self._on_bubble_visual_changed)
        color_row.addWidget(self.border_btn)
        form.addLayout(color_row)

        form.addStretch(1)

        buttons = QHBoxLayout()
        reset_btn = QPushButton("恢复默认")
        reset_btn.clicked.connect(self.reset_layout)
        buttons.addWidget(reset_btn)
        save_btn = QPushButton("保存")
        save_btn.clicked.connect(self.save_layout)
        buttons.addWidget(save_btn)
        form.addLayout(buttons)

        body.addLayout(form, 1)
        root.addLayout(body, 1)

        self.canvas.changed.connect(self._update_palette_state)
        self._update_palette_state()
        load_style(self)

    # ---------------- 组件添加(drop/双击统一入口) ----------------
    def _add_from_palette(self, raw, center=None):
        """按组件库标识添加:display/<style> 同时切换气泡样式。"""
        kind, _, style = raw.partition("/")
        self.canvas.add_component(kind, center)
        if kind == "display" and style:
            self.set.bubble["style"] = style
            self.canvas.refresh_bubble_style()

    # ---------------- 气泡视觉实时预览 ----------------
    def _on_alpha_changed(self, value: int):
        self.alpha_label.setText(str(value))
        self._on_bubble_visual_changed()

    def _on_bubble_visual_changed(self, *_):
        """颜色/字号调整时,临时写入配置让画布气泡实时反映,保存兜底。"""
        bubble = self.set.bubble
        bubble["font_size"] = int(self.font_spin.value())
        bubble["bg_color"] = self.bg_btn.color
        bubble["bg_alpha"] = self.alpha_slider.value()
        bubble["border_color"] = self.border_btn.color
        self.canvas.refresh_bubble_style()
        # 组件库预览同步气泡外观
        for row in self.rows.values():
            for preview in row.previews:
                preview.update()

    def _update_palette_state(self):
        # 对话泡唯一:面板始终可拖入(重复拖入替换旧的)
        pass

    # ---------------- 参考尺寸 ----------------
    def _reference_size(self) -> tuple:
        width = int(self.set.window.get("size", 200))
        mode = self.set.window.get("mode") or Elf.infer_mode(width)
        return max(1, width), max(1, Elf.height_for(mode, width))

    def _current_skin(self):
        from Services.skin import discover_skins

        skins = discover_skins(self.set.data_path)
        pet = self.set.pet if isinstance(self.set.pet, dict) else {}
        return skins.get(str(pet.get("skin", ""))) or next(iter(skins.values()), None)

    def _sprite_ratio(self) -> float:
        skin = self._current_skin()
        return skin.ratio if skin else 1.0

    def _pet_frame_path(self) -> str:
        skin = self._current_skin()
        frames = skin.frames("idle") if skin else []
        return str(frames[0]) if frames else ""

    def _update_ref_label(self):
        self.ref_label.setText(
            f"参考大窗口尺寸:{self._ref_width} × {self._ref_height} px"
            "(窗口缩放时布局等比跟随)"
        )

    @staticmethod
    def _clamp(value, lo: int, hi: int) -> int:
        try:
            return max(lo, min(hi, int(value)))
        except (TypeError, ValueError):
            return lo

    @staticmethod
    def _int_spin(value, lo: int, hi: int) -> NoWheelDoubleSpinBox:
        spin = NoWheelDoubleSpinBox()
        spin.setDecimals(0)
        spin.setRange(lo, hi)
        spin.setValue(LayoutEditor._clamp(value, lo, hi))
        return spin

    def refresh_reference(self):
        """窗口尺寸/皮肤变化后刷新参考尺寸与预览。"""
        self._pet_ratio = self._sprite_ratio()
        self._ref_width, self._ref_height = self._reference_size()
        self._update_ref_label()
        window_ratio = self._ref_width / max(1, self._ref_height)
        self.canvas.set_reference(self._pet_ratio, window_ratio,
                                  self._ref_width, self._ref_height)
        skin = self._current_skin()
        self.canvas.set_pet_source(self._pet_frame_path(),
                                   skin.content_box if skin else None)
        self.rows["pet"].set_pet_pixmap(QPixmap(self._pet_frame_path()))
        if hasattr(self, "canvas_holder"):
            self.canvas_holder.set_ratio(window_ratio)

    # ---------------- 保存 ----------------
    def reset_layout(self):
        self.canvas.set_layout(DEFAULT_LARGE_LAYOUT)

    def save_layout(self):
        self.set.window["large_layout"] = self.canvas.ratios()
        bubble = self.set.bubble
        bubble["stream_hide_s"] = int(self.stream_hide_spin.value())
        bubble["reply_hide_s"] = int(self.reply_hide_spin.value())
        bubble["border_alpha"] = 200
        try:
            self.set.save()
        except Exception as e:
            module.log_write(f"保存布局失败: {e}")
            return
        module.log_write("保存布局与气泡设置")
        self.saved.emit()
        self.close()

    def move_center(self):
        screen = QApplication.primaryScreen().geometry()
        size = self.geometry()
        self.move(
            int((screen.width() - size.width()) / 2),
            int((screen.height() - size.height()) / 2),
        )


if __name__ == "__main__":
    Config().load()
    app = QApplication(sys.argv)
    window = LayoutEditor()
    window.move_center()
    window.show()
    sys.exit(app.exec())
