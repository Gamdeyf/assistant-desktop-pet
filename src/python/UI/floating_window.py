import ctypes
import json
import math
import os
import sys
from pathlib import Path

# 支持直接从 UI 目录运行:把包根(src/python)加入 sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QPointF, QRect, QRectF, QTimer, Qt
from PySide6.QtGui import (
    QColor,
    QCursor,
    QFont,
    QIcon,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QTextCursor,
)
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QTextEdit,
    QWidget,
)

from Modules.ManualError import AssistantError
from Modules.Stream import Config, Module
from Services.service import Elf, Status
from Modules.Stdio import stdio
from UI.base_window import DraggableWindow
from UI.layout_editor import merged_layout
from UI.style import load_style

stdio()
module = Module("FloatingWindow")


class SpeechBubble(QWidget):
    """漫画式椭圆气泡:半透明背景 + 指向人物的尖角。"""

    _INSET = 10.0       # 椭圆到控件边缘的留白,给尖角留空间
    _TAIL_HALF = 8.0    # 尖角根部相对椭圆的半角(度)
    _TAIL_LEN = 16.0    # 尖角伸出长度

    def __init__(self, parent=None):
        super().__init__(parent)
        self._target = QPointF()
        self._fill = QColor(28, 28, 42, 235)
        self._border = QColor(137, 180, 250, 200)

        self.edit = QTextEdit(self)
        self.edit.setObjectName("speechText")
        self.edit.setReadOnly(True)
        self.edit.setFrameShape(QFrame.Shape.NoFrame)
        self.edit.viewport().setAutoFillBackground(False)

        self.apply_config()

    def apply_config(self):
        """从配置读取气泡颜色、透明度与字号并应用。"""
        bubble = Config().bubble
        fill = QColor(bubble.get("bg_color", "#1c1c2a"))
        fill.setAlpha(min(255, max(0, int(bubble.get("bg_alpha", 235)))))
        border = QColor(bubble.get("border_color", "#89b4fa"))
        border.setAlpha(min(255, max(0, int(bubble.get("border_alpha", 200)))))
        self._fill, self._border = fill, border

        css = ("QTextEdit#speechText { background: transparent; border: none;"
               " color: #e6e6e6; padding: 4px 8px;")
        try:
            font_size = int(bubble.get("font_size", 0) or 0)
        except (TypeError, ValueError):
            font_size = 0
        if font_size > 0:
            css += f" font-size: {font_size}px;"
        self.edit.setStyleSheet(css + " }")
        self.update()

    # 供 FloatingWindow 逐字写入 / 读取
    def append(self, text: str):
        self.edit.append(text)

    def toPlainText(self) -> str:
        return self.edit.toPlainText()

    def textCursor(self):
        return self.edit.textCursor()

    def setTextCursor(self, cursor):
        self.edit.setTextCursor(cursor)

    def ensureCursorVisible(self):
        self.edit.ensureCursorVisible()

    def clear(self):
        self.edit.clear()

    def set_target(self, point):
        """设置尖角指向的位置(气泡内部坐标)。"""
        if isinstance(point, (tuple, list)):
            point = QPointF(float(point[0]), float(point[1]))
        else:
            point = QPointF(point)
        self._target = point
        self.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._layout_edit()

    def _body_rect(self) -> QRectF:
        m = self._INSET
        return QRectF(self.rect()).adjusted(m, m, -m, -m)

    def _layout_edit(self):
        """把文本框放在椭圆内接矩形里,避免文字越过弧线。"""
        body = self._body_rect()
        if body.width() <= 8 or body.height() <= 8:
            return
        w = max(1, int(body.width() * 0.72))
        h = max(1, int(body.height() * 0.72))
        center = body.center()
        self.edit.setGeometry(
            int(center.x() - w / 2),
            int(center.y() - h / 2),
            w,
            h,
        )

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        body = self._body_rect()
        if body.width() <= 8 or body.height() <= 8:
            return

        a = body.width() / 2
        b = body.height() / 2
        center = body.center()

        if self._target.isNull():
            dx, dy = 0.0, b
        else:
            dx = self._target.x() - center.x()
            dy = self._target.y() - center.y()
        if abs(dx) < 1e-6 and abs(dy) < 1e-6:
            dx, dy = 0.0, b

        # 尖角在椭圆上的方向(Qt 角度:0 在右侧,逆时针为正)
        angle = math.degrees(math.atan2(-dy / b, dx / a))
        start = angle + self._TAIL_HALF
        sweep = 360.0 - 2 * self._TAIL_HALF

        # 尖角朝目标方向,并限制在控件内
        length = math.hypot(dx, dy)
        ux, uy = dx / length, dy / length
        rad = math.radians(angle)
        bx = center.x() + a * math.cos(rad)
        by = center.y() - b * math.sin(rad)
        bounds = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        tip = QPointF(
            min(max(bx + ux * self._TAIL_LEN, bounds.left()), bounds.right()),
            min(max(by + uy * self._TAIL_LEN, bounds.top()), bounds.bottom()),
        )

        # 用一条连续路径画椭圆 + 尖角,避免接缝
        path = QPainterPath()
        path.arcMoveTo(body, start)
        path.arcTo(body, start, sweep)
        path.lineTo(tip)
        path.closeSubpath()

        painter.setPen(QPen(self._border, 1.5))
        painter.setBrush(self._fill)
        painter.drawPath(path)


class FloatingWindow(DraggableWindow):
    """桌宠窗口:根据 size 切换小 / 中 / 大三种布局。"""

    def __init__(self, elf: Elf, agent=None, parent=None):
        super().__init__(parent)
        self.elf = elf
        self.agent = agent
        self.config = Config()
        icon_path = Path(self.config.data_path) / "ICO.png"
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))
        self._hover = False
        self._mouse_over = False
        self._mode = "medium"
        self._transparent = False
        self._has_reply = False

        # 从配置恢复位置和大小
        win = self.config.window
        self.setFixedSize(*self.elf.size)
        screen = QApplication.primaryScreen().availableGeometry()
        rx = win.get("x_ratio", 0.1)
        ry = win.get("y_ratio", 0.1)
        self.move(
            int(screen.x() + rx * (screen.width() - self.width())),
            int(screen.y() + ry * (screen.height() - self.height())),
        )
        self._apply_window_layer()

        # 页面布局由大窗口编辑窗口配置,这里手动摆放各组件
        self._margin = 6
        self._spacing = 4

        # 桌宠显示区(占位绘制,后续可换成精灵图)
        self.pet_label = QLabel(self)
        self.pet_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        # 让鼠标事件穿到窗口,便于拖动
        self.pet_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

        # 输入区:中窗口鼠标经过显示,小窗口隐藏,大窗口常驻
        self.input_widget = QWidget(self)
        input_row = QHBoxLayout(self.input_widget)
        input_row.setContentsMargins(0, 0, 0, 0)
        self.input_box = QLineEdit()
        self.input_box.setPlaceholderText("和我说点什么...")
        input_row.addWidget(self.input_box)

        # 回复区:漫画气泡样式,大窗口且收到回复后显示
        self.display = SpeechBubble(self)
        self.display.setVisible(False)

        self.input_box.returnPressed.connect(self.on_send)

        # 桌宠透明序列帧:待机和行走各一套，左向在缓存阶段水平镜像。
        root = Path(self.config.data_path)
        sprite_root = root / "sprites"
        self._sprite_sets = {
            "idle": sprite_root / "pet_idle_boc4",
            "walk": sprite_root / "pet_walk_boc4",
        }
        if not any(self._sprite_sets["idle"].glob("frame_*.png")):
            self._sprite_sets["idle"] = sprite_root / "pet_idle"
        self._anim_name = "idle"
        self._facing = "right"
        self._sprite_paths = sorted(self._sprite_sets["idle"].glob("frame_*.png"))
        self._sprite_fps = self._read_sprite_fps(self._sprite_sets["idle"])
        self._update_pet_ratio()
        self._sprite_cache = []
        self._sprite_cache_size = None
        self._sprite_caches = {}
        self._sprite_index = 0
        module.log_write(
            f"初始化桌宠 动作={self._anim_name} 帧={len(self._sprite_paths)} 朝向={self._facing}"
        )

        load_style(self)
        self._apply_layout()

        self._sprite_timer = QTimer(self)
        self._sprite_timer.timeout.connect(self._next_sprite)
        if self._sprite_paths:
            self._sprite_timer.start(max(10, round(1000 / self._sprite_fps)))
            # 空闲时预热四个动作缓存，避免第一次切换时卡顿。
            QTimer.singleShot(150, self._prewarm_sprite_cache)

        # 桌宠随机走动
        self.elf.location = [self.x(), self.y()]
        self._status_timer = QTimer(self)
        self._status_timer.timeout.connect(self.elf.random_status)
        self._status_timer.start(self._status_interval_ms())

        self._move_timer = QTimer(self)
        self._move_timer.timeout.connect(self._move_step)
        self._move_timer.start(20)

        # 全局鼠标检测:穿透后收不到 hover,只能轮询鼠标位置
        self._hover_timer = QTimer(self)
        self._hover_timer.timeout.connect(self._update_hover)
        self._hover_timer.start(50)

        # 回复完成后自动隐藏气泡
        self._bubble_timer = QTimer(self)
        self._bubble_timer.setSingleShot(True)
        self._bubble_timer.timeout.connect(self._hide_bubble)

    def _status_interval_ms(self) -> int:
        """状态轮询间隔,来自设置(秒),非法时退回 3 秒。"""
        try:
            return max(1, int(self.config.pet.get("status_interval", 3))) * 1000
        except (TypeError, ValueError):
            return 3000

    def _hide_ms(self, key: str, default_s: float) -> int:
        """气泡停留时长(配置为秒,转成毫秒),非法时退回默认。"""
        try:
            return max(1000, int(float(self.config.bubble.get(key, default_s)) * 1000))
        except (TypeError, ValueError):
            return int(default_s * 1000)

    # ------------------------------------------------------------------
    # 布局:小 / 中 / 大
    # ------------------------------------------------------------------
    def _apply_layout(self):
        # 模式由 Elf 统一维护(配置优先,缺省按宽度推断),这里只取结果
        self._mode = getattr(self.elf, "mode", None) or Elf.infer_mode(
            self.config.window.get("size", 200)
        )

        self.pet_label.setVisible(True)
        # 输入框统一由鼠标悬停控制,初始隐藏
        self.input_widget.setVisible(False)
        # 回复框有内容后才显示
        self._update_display_visible()

        self._relayout()

    def _update_display_visible(self):
        """只有大窗口且已有回复时才显示回复框。"""
        self.display.setVisible(self._mode == "large" and self._has_reply)

    def _hide_bubble(self):
        """自动隐藏回复气泡,下次回复时再显示。"""
        self._has_reply = False
        self._update_display_visible()

    def _relayout(self):
        """按当前模式摆放页面组件;大窗口读取编辑窗口保存的布局。"""
        if not hasattr(self, "pet_label"):
            return

        w, h = self.width(), self.height()
        m, gap = self._margin, self._spacing
        inner_w = max(1, w - 2 * m)

        if self._mode == "large":
            rects = self._large_rects(w, h)
            rects["pet"] = self._fit_pet_rect(rects["pet"], w, h)
        else:
            inner_h = max(1, h - 2 * m)
            pet_h = inner_h if self._mode == "small" else int(inner_h * 0.65)
            pet = QRect(m, m, inner_w, pet_h)
            input_h = max(36, self.input_widget.sizeHint().height())
            input_rect = QRect(
                m,
                min(h - m, pet.y() + pet.height() + gap),
                min(360, inner_w),
                input_h,
            )
            display_y = input_rect.y() + input_rect.height() + gap
            display = QRect(m, display_y, inner_w, max(0, h - m - display_y))
            rects = {"pet": pet, "input": input_rect, "display": display}

        self.pet_label.setGeometry(rects["pet"])
        self.input_widget.setGeometry(rects["input"])
        self.display.setGeometry(rects["display"])
        if self._mode == "large":
            self.display.set_target(
                rects["pet"].center() - rects["display"].topLeft()
            )

        if hasattr(self, "_sprite_paths"):
            self._update_pet()

    def _update_pet_ratio(self):
        """读取首帧尺寸,作为人物固定的长宽比(宽 / 高)。"""
        self._pet_ratio = 1.0
        if self._sprite_paths:
            image = QImage(str(self._sprite_paths[0]))
            if not image.isNull() and image.height():
                self._pet_ratio = image.width() / image.height()

    def _fit_pet_rect(self, rect: QRect, w: int, h: int) -> QRect:
        """把人物区域调整到固定长宽比,保持可见大小与中心不变。"""
        ratio = getattr(self, "_pet_ratio", 1.0) or 1.0
        current = rect.width() / max(1, rect.height())
        if current > ratio:
            # 区域偏宽,高度是限制边
            new_h = max(1, rect.height())
            new_w = max(1, round(new_h * ratio))
        else:
            new_w = max(1, rect.width())
            new_h = max(1, round(new_w / ratio))

        x = rect.center().x() - new_w // 2
        y = rect.center().y() - new_h // 2
        x = max(0, min(x, max(0, w - new_w)))
        y = max(0, min(y, max(0, h - new_h)))
        return QRect(x, y, new_w, new_h)

    def _large_rects(self, w: int, h: int) -> dict:
        """把配置里的比例换算成大窗口下的实际矩形。"""
        layout = merged_layout(self.config.window.get("large_layout"))
        rects = {}
        for name, (x, y, rw, rh) in layout.items():
            rects[name] = QRect(
                round(x * w),
                round(y * h),
                max(1, round(rw * w)),
                max(1, round(rh * h)),
            )
        return rects

    def _update_pet(self):
        """按桌宠区域大小重绘。"""
        w = max(20, self.pet_label.width())
        h = max(20, self.pet_label.height())

        if self._sprite_paths:
            self._build_sprite_cache(w, h)
            if self._sprite_cache:
                self._sprite_index %= len(self._sprite_cache)
                self.pet_label.setPixmap(self._sprite_cache[self._sprite_index])
                return
        self.pet_label.setPixmap(self._draw_pet(w, h))

    @staticmethod
    def _read_sprite_fps(sprite_dir: Path) -> float:
        """读取序列帧目录的帧率，缺省使用 30 FPS。"""
        meta_path = sprite_dir / "meta.json"
        if meta_path.exists():
            try:
                return float(json.loads(meta_path.read_text(encoding="utf-8"))["fps"])
            except Exception:
                pass
        return 30.0

    def _compose_sprite_cache(self, paths, w: int, h: int, facing: str):
        """生成一组缩放/镜像后的帧，供缓存复用。"""
        cache = []
        for path in paths:
            pix = QPixmap(str(path))
            if pix.isNull():
                continue
            pix = pix.scaled(
                w,
                h,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            # 模型原图朝左，所以右向使用水平镜像。
            if facing == "right":
                pix = QPixmap.fromImage(pix.toImage().mirrored(True, False))
            cache.append(pix)
        return cache

    def _build_sprite_cache(self, w: int, h: int):
        """按当前尺寸、动作和朝向取缓存，避免切换时重复缩放。"""
        key = (w, h, self._anim_name, self._facing)
        if self._sprite_cache_size == key:
            return
        cache = self._sprite_caches.get(key)
        if cache is None:
            cache = self._compose_sprite_cache(
                self._sprite_paths, w, h, self._facing
            )
            self._sprite_caches[key] = cache
        self._sprite_cache_size = key
        self._sprite_cache = cache

    def _prewarm_sprite_cache(self):
        """窗口显示后预热待机/行走、左右四个方向的帧缓存。"""
        if not self._sprite_paths or not self.pet_label:
            return
        w, h = self.pet_label.width(), self.pet_label.height()
        for anim_name, sprite_dir in self._sprite_sets.items():
            paths = sorted(sprite_dir.glob("frame_*.png"))
            if not paths:
                continue
            for facing in ("left", "right"):
                key = (w, h, anim_name, facing)
                if key not in self._sprite_caches:
                    self._sprite_caches[key] = self._compose_sprite_cache(
                        paths, w, h, facing
                    )

    def _next_sprite(self):
        if not self._sprite_cache or not self.isVisible():
            return
        self._sprite_index = (self._sprite_index + 1) % len(self._sprite_cache)
        self.pet_label.setPixmap(self._sprite_cache[self._sprite_index])

    def _set_anim(self, name: str):
        """切换待机/走路动作，并按新动作的帧率刷新缓存。"""
        if name == self._anim_name:
            return
        sprite_dir = self._sprite_sets.get(name)
        if sprite_dir is None:
            return
        paths = sorted(sprite_dir.glob("frame_*.png"))
        if not paths:
            return

        self._anim_name = name
        self._sprite_paths = paths
        self._sprite_fps = self._read_sprite_fps(sprite_dir)
        self._update_pet_ratio()
        self._sprite_index = 0
        self._sprite_cache = []
        self._sprite_cache_size = None
        if hasattr(self, "_sprite_timer"):
            interval = max(10, round(1000 / self._sprite_fps))
            if self._sprite_timer.interval() != interval:
                self._sprite_timer.setInterval(interval)
        self._update_pet()

    def _set_facing(self, direction: str):
        """切换左右朝向；左向在缓存阶段镜像，不额外保存帧文件。"""
        if direction not in ("left", "right") or direction == self._facing:
            return
        self._facing = direction
        self._sprite_cache = []
        self._sprite_cache_size = None
        self._update_pet()

    def _draw_pet(self, w: int, h: int) -> QPixmap:
        """用 QPainter 画一个占位桌宠(后续可换成精灵图)。"""
        pix = QPixmap(w, h)
        pix.fill(Qt.GlobalColor.transparent)

        painter = QPainter(pix)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        d = min(w, h)
        margin = d // 10
        painter.setBrush(QColor(255, 150, 150))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(margin, margin, d - 2 * margin, d - 2 * margin)

        painter.setPen(QColor(80, 80, 80))
        painter.setFont(QFont("Arial", max(8, d // 6)))
        painter.drawText(pix.rect(), Qt.AlignmentFlag.AlignCenter, "^^")
        painter.end()
        return pix

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._relayout()

    # ------------------------------------------------------------------
    # 中窗口:鼠标经过显示输入框
    # ------------------------------------------------------------------
    def _hover_rect(self) -> QRect:
        """桌宠、输入框、回复区拼成一个可交互区域(窗口坐标)。"""
        pet = self.pet_label.geometry()
        if self._mode == "small":
            return pet

        rect = pet.united(self.input_widget.geometry())
        if self.display.isVisible():
            rect = rect.united(self.display.geometry())
        return rect

    def _update_hover(self):
        """轮询全局鼠标:鼠标在内容区域内时显示输入框,区域外穿透。"""
        if not self.isVisible():
            self._mouse_over = False
            return

        rect = self._hover_rect()
        global_rect = QRect(self.mapToGlobal(rect.topLeft()), rect.size())
        over_content = global_rect.contains(QCursor.pos())
        self._mouse_over = over_content

        # 输入框只在桌宠/输入框区域出现,悬停回复区不会被挡住
        input_rect = self.pet_label.geometry().united(self.input_widget.geometry())
        input_global = QRect(self.mapToGlobal(input_rect.topLeft()), input_rect.size())
        over_input = input_global.contains(QCursor.pos())

        if self._mode == "small":
            self.input_widget.setVisible(False)
        else:
            self.input_widget.setVisible(over_input)
            if not over_input:
                self.input_box.clearFocus()

        # 这个合并区域不穿透;区域外(透明空白)穿透
        self._set_transparent(not over_content)

    def _set_transparent(self, value: bool):
        if value == self._transparent:
            return
        self._transparent = value
        self._apply_click_through(value)

    def _apply_click_through(self, enabled: bool):
        """Windows 下直接改 WS_EX_TRANSPARENT,避免 setWindowFlags 造成闪烁。"""
        if sys.platform != "win32" or not self.isVisible():
            return

        try:
            hwnd = int(self.winId())
            user32 = ctypes.windll.user32
            GWL_EXSTYLE = -20
            WS_EX_LAYERED = 0x00080000
            WS_EX_TRANSPARENT = 0x00000020

            style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            if enabled:
                style |= WS_EX_LAYERED | WS_EX_TRANSPARENT
            else:
                style &= ~WS_EX_TRANSPARENT
            user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)

            # 刷新窗口样式,不移动、不改变大小/层级
            user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x0037)
        except Exception:
            pass

    # ------------------------------------------------------------------
    # 随机走动
    # ------------------------------------------------------------------
    def _move_step(self):
        """Walking 时朝目标位置移动，并按水平方向切换左右动作。"""
        # 关闭走动后直接回到待机
        if not getattr(self.elf, "walk_enabled", True):
            if self.elf.status == Status.Walking:
                self.elf.status = Status.Idle
            self._set_anim("idle")
            return

        # 鼠标经过悬浮窗时停下
        if self._mouse_over:
            if self.elf.status == Status.Walking:
                self.elf.status = Status.Idle
            self._set_anim("idle")
            return

        if self.elf.status != Status.Walking:
            self._set_anim("idle")
            return

        tx, ty = self.elf.location
        x, y = self.x(), self.y()
        dx, dy = tx - x, ty - y
        distance = (dx * dx + dy * dy) ** 0.5

        # 水平方向决定朝向；纯上下移动时保持上一次朝向。
        if dx < 0:
            self._set_facing("left")
        elif dx > 0:
            self._set_facing("right")

        if distance < self.elf.speed:
            self.move(tx, ty)
            self.elf.status = Status.Idle
            self._set_anim("idle")
            return

        self._set_anim("walk")
        self.move(
            x + int(self.elf.speed * dx / distance),
            y + int(self.elf.speed * dy / distance),
        )

    # ------------------------------------------------------------------
    # 对话
    # ------------------------------------------------------------------
    def on_send(self):
        text = self.input_box.text().strip()
        if not text:
            return
        self.input_box.clear()
        self._bubble_timer.stop()
        # 气泡只显示最近一轮对话
        self.display.clear()
        self.display.append(f"你:{text}")

        if self.agent is None:
            return

        self.input_box.setEnabled(False)
        self.display.append(f"{self.elf.name}:")

        try:
            if self.agent.stream:
                for piece in self.agent.chat_stream(text):
                    if piece:
                        self._has_reply = True
                        self._update_display_visible()
                    cursor = self.display.textCursor()
                    cursor.movePosition(QTextCursor.MoveOperation.End)
                    cursor.insertText(piece)
                    self.display.setTextCursor(cursor)
                    self.display.ensureCursorVisible()
                    QApplication.processEvents()
                self._bubble_timer.start(self._hide_ms("stream_hide_s", 10))
            else:
                result = self.agent.chat(text)
                cursor = self.display.textCursor()
                cursor.movePosition(QTextCursor.MoveOperation.End)
                cursor.insertText(result["text"])
                self.display.setTextCursor(cursor)
                self.display.ensureCursorVisible()
                if result["text"].strip():
                    self._has_reply = True
                    self._update_display_visible()
                self._bubble_timer.start(self._hide_ms("reply_hide_s", 30))
        except AssistantError as e:
            module.log_write(f"对话失败[{e.ERROR_CODE}]: {e}")
            self._has_reply = True
            self._update_display_visible()
            self.display.append(f"\n[错误 {e.ERROR_CODE}] {e}")
            self._bubble_timer.start(self._hide_ms("reply_hide_s", 30))
        except Exception as e:
            module.log_write(f"未预期的对话错误: {e}")
            self._has_reply = True
            self._update_display_visible()
            self.display.append(f"\n[错误] {e}")
            self._bubble_timer.start(self._hide_ms("reply_hide_s", 30))
        finally:
            self.input_box.setEnabled(True)

    # ------------------------------------------------------------------
    # 窗口层级 / 刷新 / 几何保存
    # ------------------------------------------------------------------
    def _apply_window_layer(self):
        """按配置设置窗口层级;穿透由 _apply_click_through 单独处理。"""
        layer = self.config.window_layer
        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
        if layer == "top":
            flags |= Qt.WindowType.WindowStaysOnTopHint
        elif layer == "bottom":
            flags |= Qt.WindowType.WindowStaysOnBottomHint

        # setWindowFlags 会隐藏窗口,必须先记住原来的可见状态
        was_visible = self.isVisible()
        self.setWindowFlags(flags)
        if was_visible:
            self.show()

    def refresh(self):
        """设置保存后刷新名字、尺寸、布局、层级和气泡样式。"""
        self.setWindowTitle(self.elf.name)
        self.setFixedSize(*self.elf.size)
        self._apply_layout()
        self._apply_window_layer()
        self._status_timer.setInterval(self._status_interval_ms())
        self.display.apply_config()
        if self.isVisible():
            self.show()

    def mouseReleaseEvent(self, event):
        """拖动结束后保存位置比例,并同步给 Elf。"""
        super().mouseReleaseEvent(event)

        screen = QApplication.primaryScreen().availableGeometry()
        max_x = max(1, screen.width() - self.width())
        max_y = max(1, screen.height() - self.height())

        win = self.config.window
        win["x_ratio"] = min(1.0, max(0.0, (self.x() - screen.x()) / max_x))
        win["y_ratio"] = min(1.0, max(0.0, (self.y() - screen.y()) / max_y))
        self.config.save()

        self.elf.location = [self.x(), self.y()]

    def closeEvent(self, event):
        """关闭时只保存宽度;高度由 Elf 决定。"""
        self.config.window["size"] = self.width()
        self.config.save()
        super().closeEvent(event)


if __name__ == "__main__":
    from Modules.Stream import init
    from Services.service import Agent
    from UI.tray import TrayManager

    init()

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)  # 关闭窗口后仍驻留托盘

    window = FloatingWindow(Elf(), Agent())
    tray = TrayManager(window)
    window.show()
    sys.exit(app.exec())
