import ctypes
import json
import os
import sys
from pathlib import Path

# 支持直接从 UI 目录运行:把包根(src/python)加入 sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QRect, QTimer, Qt
from PySide6.QtGui import QColor, QCursor, QFont, QIcon, QPainter, QPixmap, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from Modules.Stream import Config, Module
from Services.service import Elf, Status
from Modules.Stdio import stdio
from UI.base_window import DraggableWindow
from UI.style import load_style

stdio()


def init():
    Module("floating_window")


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
        self._mode = "medium"
        self._transparent = False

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

        outer = QVBoxLayout(self)
        outer.setContentsMargins(6, 6, 6, 6)
        outer.setSpacing(4)
        self._outer = outer

        # 桌宠显示区(占位绘制,后续可换成精灵图)
        self.pet_label = QLabel()
        self.pet_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        # 让鼠标事件穿到窗口,便于拖动
        self.pet_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        outer.addWidget(self.pet_label, 0, Qt.AlignmentFlag.AlignLeft)

        # 输入区:中窗口鼠标经过显示,小窗口隐藏,大窗口常驻
        self.input_widget = QWidget()
        input_row = QHBoxLayout(self.input_widget)
        input_row.setContentsMargins(0, 0, 0, 0)
        self.input_box = QLineEdit()
        self.input_box.setPlaceholderText("和我说点什么...")
        input_row.addWidget(self.input_box)

        self.send_btn = QPushButton("发送")
        input_row.addWidget(self.send_btn)
        self.input_widget.setMaximumWidth(360)
        outer.addWidget(self.input_widget, 0, Qt.AlignmentFlag.AlignLeft)

        # 回复区先保留但隐藏,不占布局空间
        self.display = QTextEdit()
        self.display.setReadOnly(True)
        self.display.setVisible(False)
        outer.addWidget(self.display, 1)

        outer.addStretch(1)

        self.input_box.returnPressed.connect(self.on_send)
        self.send_btn.clicked.connect(self.on_send)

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
        self._sprite_cache = []
        self._sprite_cache_size = None
        self._sprite_index = 0

        load_style(self)
        self._apply_layout()

        self._sprite_timer = QTimer(self)
        self._sprite_timer.timeout.connect(self._next_sprite)
        if self._sprite_paths:
            self._sprite_timer.start(max(10, round(1000 / self._sprite_fps)))

        # 桌宠随机走动
        self.elf.location = [self.x(), self.y()]
        self._status_timer = QTimer(self)
        self._status_timer.timeout.connect(self.elf.random_status)
        self._status_timer.start(3000)

        self._move_timer = QTimer(self)
        self._move_timer.timeout.connect(self._move_step)
        self._move_timer.start(20)

        # 全局鼠标检测:穿透后收不到 hover,只能轮询鼠标位置
        self._hover_timer = QTimer(self)
        self._hover_timer.timeout.connect(self._update_hover)
        self._hover_timer.start(50)

    # ------------------------------------------------------------------
    # 布局:小 / 中 / 大
    # ------------------------------------------------------------------
    def _apply_layout(self):
        size = self.config.window.get("size", 200)

        if size < 100:
            self._mode = "small"
        elif size < 300:
            self._mode = "medium"
        else:
            self._mode = "large"

        self.pet_label.setVisible(True)
        # 输入框统一由鼠标悬停控制,初始隐藏
        self.input_widget.setVisible(False)

        self._update_pet()

    def _update_pet(self):
        """根据模式计算桌宠尺寸并重绘。"""
        width = max(20, self.width() - 12)
        height = max(20, self.height() - 12)

        if self._mode == "small":
            w, h = width, height
        elif self._mode == "medium":
            w, h = width, int(height * 0.65)
        else:
            w, h = min(200, width), min(200, height)

        self.pet_label.setFixedSize(w, h)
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

    def _build_sprite_cache(self, w: int, h: int):
        """按当前尺寸、动作和朝向缓存缩放后的序列帧。"""
        key = (w, h, self._anim_name, self._facing)
        if self._sprite_cache_size == key:
            return
        self._sprite_cache_size = key
        self._sprite_cache = []
        for path in self._sprite_paths:
            pix = QPixmap(str(path))
            if pix.isNull():
                continue
            pix = pix.scaled(
                w,
                h,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            if self._facing == "left":
                pix = QPixmap.fromImage(pix.toImage().mirrored(True, False))
            self._sprite_cache.append(pix)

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
        self._sprite_index = 0
        self._sprite_cache = []
        self._sprite_cache_size = None
        if hasattr(self, "_sprite_timer"):
            self._sprite_timer.setInterval(max(10, round(1000 / self._sprite_fps)))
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
        if hasattr(self, "pet_label"):
            self._update_pet()

    # ------------------------------------------------------------------
    # 中窗口:鼠标经过显示输入框
    # ------------------------------------------------------------------
    def _hover_rect(self) -> QRect:
        """桌宠 + 输入框拼成一个区域(窗口坐标)。"""
        pet = self.pet_label.geometry()
        if self._mode == "small":
            return pet

        # 输入框隐藏时也预留它下方的区域,避免鼠标移动时闪
        height = max(36, self.input_widget.sizeHint().height())
        return pet.united(
            QRect(pet.left(), pet.bottom() + 4, pet.width(), height)
        )

    def _update_hover(self):
        """轮询全局鼠标:鼠标在 桌宠+输入框 区域内时显示输入框。"""
        if not self.isVisible():
            return

        rect = self._hover_rect()
        global_rect = QRect(self.mapToGlobal(rect.topLeft()), rect.size())
        over_content = global_rect.contains(QCursor.pos())

        if self._mode == "small":
            self.input_widget.setVisible(False)
        else:
            self.input_widget.setVisible(over_content)
            if not over_content:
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
        self.display.append(f"你:{text}")

        if self.agent is None:
            return

        self.send_btn.setEnabled(False)
        self.display.append(f"{self.elf.name}:")

        try:
            if self.agent.stream:
                for piece in self.agent.chat_stream(text):
                    cursor = self.display.textCursor()
                    cursor.movePosition(QTextCursor.MoveOperation.End)
                    cursor.insertText(piece)
                    self.display.setTextCursor(cursor)
                    self.display.ensureCursorVisible()
                    QApplication.processEvents()
            else:
                result = self.agent.chat(text)
                cursor = self.display.textCursor()
                cursor.movePosition(QTextCursor.MoveOperation.End)
                cursor.insertText(result["text"])
                self.display.setTextCursor(cursor)
                self.display.ensureCursorVisible()
        except Exception as e:
            self.display.append(f"\n[错误] {e}")
        finally:
            self.send_btn.setEnabled(True)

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
        """设置保存后刷新名字、尺寸、布局和层级。"""
        self.setWindowTitle(self.elf.name)
        self.setFixedSize(*self.elf.size)
        self._apply_layout()
        self._apply_window_layer()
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
