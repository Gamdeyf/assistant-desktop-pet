"""悬浮窗布局编辑窗口:可视化调整大窗口下各组件的页面布局。"""
import os
import sys
from pathlib import Path

# 支持直接从 UI 目录运行:把包根(src/python)加入 sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QRect, Qt, Signal
from PySide6.QtGui import QImage
from PySide6.QtWidgets import (
    QApplication,
    QDoubleSpinBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from Modules.Stream import Config, Module
from UI.style import load_style

module = Module("LayoutEditor")

# 大窗口下各组件的位置与大小,均为相对窗口的比例 [x, y, w, h]
DEFAULT_LARGE_LAYOUT = {
    "pet": [0.03, 0.03, 0.94, 0.50],
    "input": [0.03, 0.56, 0.74, 0.08],
    "display": [0.03, 0.66, 0.94, 0.28],
}

COMPONENTS = [("pet", "桌宠"), ("input", "输入框"), ("display", "回复区")]


def clamp_layout(values) -> list:
    """把比例限制在窗口内,并保证最小尺寸。"""
    x, y, w, h = [float(v) for v in values]
    w = min(max(w, 0.03), 1.0)
    h = min(max(h, 0.03), 1.0)
    x = min(max(x, 0.0), 1.0 - w)
    y = min(max(y, 0.0), 1.0 - h)
    return [x, y, w, h]


def merged_layout(layout: dict | None) -> dict:
    """用默认值补齐缺失或非法的组件。"""
    layout = layout or {}
    result = {}
    for name, _ in COMPONENTS:
        try:
            result[name] = clamp_layout(layout.get(name, DEFAULT_LARGE_LAYOUT[name]))
        except Exception:
            result[name] = list(DEFAULT_LARGE_LAYOUT[name])
    return result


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


class LayoutCanvas(QWidget):
    """按比例绘制组件框,支持拖动移动和右下角拖动缩放。"""

    changed = Signal()

    def __init__(
        self,
        layout: dict | None = None,
        pet_ratio: float = 1.0,
        window_ratio: float = 1.0,
        parent=None,
    ):
        super().__init__(parent)
        self.setObjectName("layoutCanvas")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setMinimumSize(0, 0)
        self.setStyleSheet(
            "QWidget#layoutCanvas { background: rgba(20, 20, 30, 220);"
            " border: 1px dashed rgba(255, 255, 255, 60); border-radius: 6px; }"
        )

        self._pet_ratio = pet_ratio or 1.0
        self._window_ratio = window_ratio or 1.0
        self._boxes: dict[str, QLabel] = {}
        for name, text in COMPONENTS:
            box = QLabel(text, self)
            box.setAlignment(Qt.AlignmentFlag.AlignCenter)
            box.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            self._boxes[name] = box

        self._rects = merged_layout(layout)
        self._drag = None
        self._selected = None
        self._normalize_pet()
        self._apply_boxes()
        self._select("pet")

    def ratios(self) -> dict:
        """返回当前布局比例,供保存到配置。"""
        return {name: list(vals) for name, vals in self._rects.items()}

    def set_layout(self, layout: dict | None):
        self._rects = merged_layout(layout)
        self._normalize_pet()
        self._apply_boxes()

    def set_reference(self, pet_ratio: float, window_ratio: float):
        self._pet_ratio = pet_ratio or 1.0
        self._window_ratio = window_ratio or 1.0
        self._normalize_pet()
        self._apply_boxes()

    def _normalize_pet(self):
        """把人物区域调整为固定长宽比,保持中心和可见大小。"""
        x, y, w, h = self._rects["pet"]
        ratio = self._pet_ratio
        window_ratio = self._window_ratio
        if w * window_ratio > h * ratio:
            # 区域偏宽,高度是限制边
            new_h = h
            new_w = h * ratio / window_ratio
        else:
            new_w = w
            new_h = w * window_ratio / ratio
        new_x = x + (w - new_w) / 2
        new_y = y + (h - new_h) / 2
        self._rects["pet"] = clamp_layout([new_x, new_y, new_w, new_h])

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
        for name, box in self._boxes.items():
            box.setGeometry(self._px_rect(name))

    def _set_from_px(self, name: str, rect: QRect):
        width = max(1, self.width())
        height = max(1, self.height())
        self._rects[name] = clamp_layout(
            [
                rect.x() / width,
                rect.y() / height,
                rect.width() / width,
                rect.height() / height,
            ]
        )
        self._boxes[name].setGeometry(self._px_rect(name))

    def _select(self, name: str):
        self._selected = name
        for key, box in self._boxes.items():
            if key == name:
                box.setStyleSheet(
                    "background: rgba(137, 180, 250, 60); color: #f9e2af;"
                    " border: 2px solid #f9e2af; border-radius: 5px;"
                )
            else:
                box.setStyleSheet(
                    "background: rgba(137, 180, 250, 30); color: #e6e6e6;"
                    " border: 1px solid #89b4fa; border-radius: 5px;"
                )

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._apply_boxes()

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return super().mousePressEvent(event)

        pos = event.position().toPoint()
        for name in reversed(list(self._boxes)):
            rect = self._boxes[name].geometry()
            corner = QRect(rect.right() - 12, rect.bottom() - 12, 14, 14)
            if corner.contains(pos):
                self._drag = ("resize", name, pos, QRect(rect))
                self._select(name)
                return
            if rect.contains(pos):
                self._drag = ("move", name, pos, QRect(rect))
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
        self._apply_boxes()
        self.changed.emit()

    def _resize_pet(self, start_rect: QRect, diff) -> QRect:
        """人物按固定长宽比缩放,以变化更大的方向为准。"""
        ratio = self._pet_ratio
        if abs(diff.x()) >= abs(diff.y()):
            new_w = max(24, start_rect.width() + diff.x())
            new_h = max(18, round(new_w / ratio))
        else:
            new_h = max(18, start_rect.height() + diff.y())
            new_w = max(24, round(new_h * ratio))

        # 不超出画布右下边界
        new_w = min(new_w, max(1, self.width() - start_rect.x()))
        new_h = min(new_h, max(1, self.height() - start_rect.y()))
        if new_w / max(1, new_h) > ratio:
            new_w = max(1, round(new_h * ratio))
        else:
            new_h = max(1, round(new_w / ratio))
        return QRect(start_rect.x(), start_rect.y(), new_w, new_h)

    def mouseReleaseEvent(self, event):
        if self._drag is not None:
            self._drag = None
            self.changed.emit()
            return
        super().mouseReleaseEvent(event)


class LayoutEditor(QWidget):
    """独立的大窗口页面布局编辑窗口。"""

    saved = Signal()

    def __init__(self, config: Config | None = None, parent=None):
        super().__init__(parent)
        self.set = config or Config()
        self.setObjectName("layoutEditor")
        module.log_write("打开布局编辑器")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setWindowTitle("悬浮窗布局编辑")
        self.setWindowFlags(
            Qt.WindowType.Window | Qt.WindowType.WindowStaysOnTopHint
        )
        self.resize(980, 640)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)

        self._ref_width, self._ref_height = self._reference_size()
        self._pet_ratio = self._sprite_ratio()
        self.ref_label = QLabel()
        self.ref_label.setStyleSheet("color: #888888;")
        root.addWidget(self.ref_label)
        self._update_ref_label()

        title = QLabel("拖动组件可移动,拖右下角可调整大小;人物固定长宽比")
        title.setStyleSheet("color: #888888;")
        root.addWidget(title)

        body = QHBoxLayout()
        body.setSpacing(12)

        window_ratio = self._ref_width / max(1, self._ref_height)
        self.canvas = LayoutCanvas(
            self.set.window.get("large_layout"),
            pet_ratio=self._pet_ratio,
            window_ratio=window_ratio,
        )
        self.canvas_holder = CanvasHolder(self.canvas, window_ratio)
        body.addWidget(self.canvas_holder, 1)

        form = QVBoxLayout()
        form.addWidget(QLabel("组件位置与大小"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(6)
        for col, text in enumerate(["组件", "X %", "Y %", "宽 %", "高 %", "宽 px", "高 px"]):
            grid.addWidget(QLabel(text), 0, col)

        self._spins = {}
        self._px_spins = {}
        self._syncing = False
        for row, (name, text) in enumerate(COMPONENTS, start=1):
            grid.addWidget(QLabel(text), row, 0)

            spins = []
            for col in range(1, 5):
                spin = self._make_spin(0, 100, " %")
                spin.valueChanged.connect(self._on_spin_changed)
                grid.addWidget(spin, row, col)
                spins.append(spin)
            self._spins[name] = spins

            px_spins = []
            for col, maximum in ((5, self._ref_width), (6, self._ref_height)):
                spin = self._make_spin(1, maximum, " px")
                spin.valueChanged.connect(self._on_px_changed)
                grid.addWidget(spin, row, col)
                px_spins.append(spin)
            self._px_spins[name] = px_spins

            if name == "pet":
                spins[3].setEnabled(False)
                spins[3].setToolTip("人物固定长宽比,高度随宽度变化")
                px_spins[1].setEnabled(False)
                px_spins[1].setToolTip("人物固定长宽比,高度随宽度变化")
        form.addLayout(grid)
        hint = QLabel("人物固定长宽比:只需调整宽度,高度自动跟随")
        hint.setStyleSheet("color: #888888;")
        hint.setWordWrap(True)
        form.addWidget(hint)
        form.addStretch(1)

        buttons = QHBoxLayout()
        reset_btn = QPushButton("恢复默认")
        reset_btn.clicked.connect(self.reset_layout)
        buttons.addWidget(reset_btn)
        save_btn = QPushButton("保存")
        save_btn.clicked.connect(self.save_layout)
        buttons.addWidget(save_btn)
        form.addLayout(buttons)

        body.addLayout(form)
        root.addLayout(body, 1)

        self.canvas.changed.connect(self._sync_spins)
        self._sync_spins()
        load_style(self)

    def _reference_size(self) -> tuple:
        """按当前窗口大小计算参考尺寸(与 Elf.get_height 的规则一致)。"""
        width = int(self.set.window.get("size", 200))
        if width < 100:
            height = int(1.35 * width)
        elif width < 300:
            height = int(width * 1.325 + 2.5)
        else:
            height = width + 100
        return max(1, width), max(1, height)

    def _sprite_ratio(self) -> float:
        """读取桌宠首帧的宽高比;读不到时按 1:1 处理。"""
        for folder in ("pet_idle_boc4", "pet_idle"):
            path = Path(self.set.data_path) / "sprites" / folder / "frame_000.png"
            if not path.exists():
                continue
            image = QImage(str(path))
            if not image.isNull() and image.height():
                return image.width() / image.height()
        return 1.0

    def _update_ref_label(self):
        self.ref_label.setText(
            f"参考大窗口尺寸:{self._ref_width} × {self._ref_height} px"
            "(像素值按此换算,窗口缩放时布局等比跟随)"
        )

    @staticmethod
    def _make_spin(minimum: float, maximum: float, suffix: str) -> QDoubleSpinBox:
        spin = QDoubleSpinBox()
        spin.setRange(minimum, maximum)
        spin.setDecimals(0)
        spin.setSingleStep(1)
        spin.setSuffix(suffix)
        spin.setFixedWidth(72)
        return spin

    def refresh_reference(self):
        """窗口尺寸变化后刷新参考尺寸和像素输入范围。"""
        self._pet_ratio = self._sprite_ratio()
        self._ref_width, self._ref_height = self._reference_size()
        self._update_ref_label()
        for spins in self._px_spins.values():
            spins[0].setMaximum(self._ref_width)
            spins[1].setMaximum(self._ref_height)
        window_ratio = self._ref_width / max(1, self._ref_height)
        self.canvas.set_reference(self._pet_ratio, window_ratio)
        if hasattr(self, "canvas_holder"):
            self.canvas_holder.set_ratio(window_ratio)
        self._sync_spins()

    def _layout_from_spins(self) -> dict:
        result = {}
        for name, spins in self._spins.items():
            result[name] = [spin.value() / 100 for spin in spins]
        return result

    def _layout_from_px(self) -> dict:
        """按像素宽高换算布局比例,位置保持不变。"""
        base = self.canvas.ratios()
        result = {}
        for name, spins in self._spins.items():
            x, y = base[name][0], base[name][1]
            w = self._px_spins[name][0].value() / self._ref_width
            h = self._px_spins[name][1].value() / self._ref_height
            result[name] = [x, y, w, h]
        return result

    def _sync_spins(self):
        """把画布上的布局同步到百分比和像素输入框。"""
        if self._syncing:
            return
        self._syncing = True
        layout = self.canvas.ratios()
        for name, spins in self._spins.items():
            for spin, value in zip(spins, layout[name]):
                spin.setValue(round(value * 100))
            self._px_spins[name][0].setValue(
                round(layout[name][2] * self._ref_width)
            )
            self._px_spins[name][1].setValue(
                round(layout[name][3] * self._ref_height)
            )
        self._syncing = False

    def _on_spin_changed(self, _value):
        """百分比输入框变化时同步到画布。"""
        if self._syncing:
            return
        self._syncing = True
        layout = self._layout_from_spins()
        sender = self.sender()
        if sender is self._spins["pet"][2]:
            # 人物高度按固定长宽比跟随宽度
            window_ratio = self._ref_width / max(1, self._ref_height)
            layout["pet"][3] = (
                layout["pet"][2] * window_ratio / max(1e-6, self._pet_ratio)
            )
        self.canvas.set_layout(layout)
        self._syncing = False
        # 画布会做边界限制,这里把限制后的值回填到输入框
        self._sync_spins()

    def _on_px_changed(self, _value):
        """像素宽高变化时同步到画布。"""
        if self._syncing:
            return
        self._syncing = True
        layout = self._layout_from_px()
        sender = self.sender()
        if sender is self._px_spins["pet"][0]:
            # 人物高度按固定长宽比跟随宽度
            px = self._px_spins["pet"][0].value()
            layout["pet"][2] = px / max(1, self._ref_width)
            layout["pet"][3] = px / (
                max(1e-6, self._pet_ratio) * max(1, self._ref_height)
            )
        self.canvas.set_layout(layout)
        self._syncing = False
        self._sync_spins()

    def reset_layout(self):
        self.canvas.set_layout(DEFAULT_LARGE_LAYOUT)
        self._sync_spins()

    def save_layout(self):
        self.set.window["large_layout"] = self.canvas.ratios()
        self.set.save()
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
