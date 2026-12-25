import ctypes
import json
import math
import os
import sys
import threading
import time
from pathlib import Path

# 支持直接从 UI 目录运行:把包根(src/python)加入 sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QPointF, QRect, QRectF, QThread, QTimer, Qt, Signal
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
from Services.skin import discover_skins
from Modules.Stdio import stdio
from UI.base_window import DraggableWindow
from UI.bubble import SpeechBubble
from UI.layout_editor import normalize_layout
from UI.style import load_style

stdio()
module = Module("FloatingWindow")


class ChatWorker(QThread):
    """对话工作线程:模型请求/工具执行全部离开 GUI 主线程,避免卡顿。"""

    chunk = Signal(str)          # 流式文本块
    done = Signal(object)        # 完成,附结果 dict(非流式含 text)
    failed = Signal(str)         # 错误信息
    ask_requested = Signal(str, str)  # (问题, 默认值) → 主线程弹输入框

    def __init__(self, agent, text: str):
        super().__init__()
        self.agent = agent
        self.text = text
        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._answer = None

    def run(self):
        try:
            if self.agent.stream:
                for piece in self.agent.chat_stream(self.text):
                    if piece:
                        self.chunk.emit(piece)
                self.done.emit(None)
            else:
                self.done.emit(self.agent.chat(self.text))
        except AssistantError as e:
            self.failed.emit(f"[错误 {e.ERROR_CODE}] {e}")
        except Exception as e:
            self.failed.emit(f"[错误] {e}")
        finally:
            # 防止悬挂等待中的 ask
            with self._cond:
                self._answer = ""
                self._cond.notify_all()

    def ask(self, question: str, default: str = "") -> str:
        """供 Ask_user 钩子调用:从工作线程请求主线程弹窗并阻塞等待答案。"""
        with self._cond:
            self._answer = None
            self.ask_requested.emit(question, default)
            while self._answer is None:
                self._cond.wait()
            return self._answer

    def provide_answer(self, answer: str):
        with self._cond:
            self._answer = answer
            self._cond.notify_all()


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
        self._worker = None
        self._mode = "medium"
        self._transparent = False
        self._has_reply = False
        self._thinking = False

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

        # 回复区:漫画气泡,数量与位置由布局配置决定(可在布局编辑器增删)
        self._bubbles = {}
        self.display = self._make_bubble("display")

        self.input_box.returnPressed.connect(self.on_send)

        # 桌宠皮肤:目录自动扫描,帧缓存由 SpriteSkin 按 动作×朝向×尺寸 管理
        self._skins = discover_skins(self.config.data_path)
        self._skin = None
        self._anim_name = "idle"
        self._facing = "right"
        self._sprite_cache = []
        self._sprite_index = 0
        self._pet_ratio = 1.0
        skin = None
        if isinstance(self.config.pet, dict):
            skin = self.config.pet.get("skin")
        self.set_skin(skin)

        load_style(self)
        self._apply_layout()

        self._sprite_timer = QTimer(self)
        self._sprite_timer.timeout.connect(self._next_sprite)
        if self._skin and self._skin.frames("idle"):
            self._sprite_timer.start(max(10, round(1000 / self._skin.fps)))
            # 空闲时预热四个组合缓存,避免第一次切换时卡顿。
            QTimer.singleShot(150, self._prewarm_sprite_cache)

        # 桌宠随机走动
        self.elf.location = [self.x(), self.y()]
        self._idle_anim = "idle"
        self._last_active = time.monotonic()
        self._press_drag = False
        self._status_timer = QTimer(self)
        self._status_timer.timeout.connect(self._on_random_status)
        self._status_timer.start(self._status_interval_ms())

        # 闲置入睡计时(拖动/对话唤醒)
        self._sleep_timer = QTimer(self)
        self._sleep_timer.timeout.connect(self._check_sleep)
        self._sleep_timer.start(1000)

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
        """只有大窗口且已有回复时才显示气泡(所有对话泡同步)。"""
        visible = self._mode == "large" and self._has_reply
        for bubble in self._bubbles.values():
            bubble.setVisible(visible)

    def _hide_bubble(self):
        """自动隐藏回复气泡,下次回复时再显示。"""
        self._has_reply = False
        self._update_display_visible()

    def _make_bubble(self, name: str) -> SpeechBubble:
        bubble = SpeechBubble(self)
        bubble.setVisible(False)
        self._bubbles[name] = bubble
        return bubble

    def _sync_bubbles(self, rects: dict):
        """按布局创建/销毁对话泡实例,主泡(键序第一个)承接回复。"""
        wanted = [k for k in rects if k.startswith("display")]
        for name in wanted:
            bubble = self._bubbles.get(name) or self._make_bubble(name)
            bubble.setGeometry(rects[name])
            bubble.set_target(rects["pet"].center() - rects[name].topLeft())
        for name in [k for k in self._bubbles if k not in wanted]:
            bubble = self._bubbles.pop(name)
            bubble.deleteLater()
        if wanted:
            self.display = self._bubbles.get("display") or self._bubbles[wanted[0]]
        else:
            self.display = None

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
            self.pet_label.setGeometry(rects["pet"])
            if "input" in rects:
                self.input_widget.setGeometry(rects["input"])
            self._sync_bubbles(rects)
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
            self.pet_label.setGeometry(pet)
            self.input_widget.setGeometry(input_rect)
            # 非大窗口固定使用单个默认对话泡
            if "display" not in self._bubbles:
                self._make_bubble("display")
            for name in [k for k in self._bubbles if k != "display"]:
                self._bubbles.pop(name).deleteLater()
            self.display = self._bubbles["display"]
            self.display.setGeometry(display)
            self.display.set_target(pet.center() - display.topLeft())

        self._update_display_visible()
        if hasattr(self, "_skin"):
            self._update_pet()

    def _fit_pet_rect(self, rect: QRect, w: int, h: int) -> QRect:
        """把人物区域调整到当前动作画布的长宽比,保持可见大小与中心不变。"""
        ratio = getattr(self, "_pet_ratio", 1.0) or 1.0
        # 各动作画布比例不同(sleep 为横构图),按当前动作适配,
        # 否则横图塞进竖框会被限宽缩得很小
        skin = getattr(self, "_skin", None)
        if skin is not None:
            ratio = skin.anim_ratio(getattr(self, "_anim_name", "idle")) or ratio
        current = rect.width() / max(1, rect.height())
        if current > ratio:
            # 区域偏宽,高度是限制边
            new_h = max(1, rect.height())
            new_w = max(1, round(new_h * ratio))
        else:
            # 宽度受限:横构图(ratio>1,如 sleep)按"与站立同比例"扩展——
            # 先算站立时的显示宽,再按画布像素宽之比放大,角色躺下不变大小,
            # 且不超过窗口宽度
            if ratio > 1.0 and skin is not None:
                idle_ratio = skin.anim_ratio("idle") or 1.0
                if current > idle_ratio:
                    idle_w = round(rect.height() * idle_ratio)
                else:
                    idle_w = rect.width()
                s_w = (skin.size_of(getattr(self, "_anim_name", "idle")) or (0, 0))[0]
                i_w = (skin.size_of("idle") or (0, 0))[0]
                if s_w and i_w:
                    base_w = min(w, max(rect.width(), round(idle_w * s_w / i_w)))
                else:
                    base_w = min(w, int(rect.width() * 1.5))
            else:
                base_w = rect.width()
            new_w = max(1, min(base_w, round(rect.height() * ratio)))
            new_h = max(1, round(new_w / ratio))

        x = rect.center().x() - new_w // 2
        y = rect.center().y() - new_h // 2
        x = max(0, min(x, max(0, w - new_w)))
        y = max(0, min(y, max(0, h - new_h)))
        return QRect(x, y, new_w, new_h)

    def _large_rects(self, w: int, h: int) -> dict:
        """把配置里的比例换算成大窗口下的实际矩形(支持动态组件键)。"""
        layout = normalize_layout(self.config.window.get("large_layout"))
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
        """按桌宠区域大小重绘,帧由当前皮肤实例提供。"""
        w = max(20, self.pet_label.width())
        h = max(20, self.pet_label.height())

        if self._skin and self._skin.frames(self._anim_name):
            self._sprite_cache = self._skin.pixmaps(self._anim_name, self._facing, w, h)
            if self._sprite_cache:
                self._sprite_index %= len(self._sprite_cache)
                self.pet_label.setPixmap(self._sprite_cache[self._sprite_index])
                return
        self.pet_label.setPixmap(self._draw_pet(w, h))

    def set_skin(self, key) -> bool:
        """切换到指定皮肤(SpriteSkin);未知键回退 boc4/首个皮肤。"""
        if not self._skins:
            self._skin = None
            return False
        skin = self._skins.get(key)
        if skin is None:
            skin = self._skins.get("boc4") or next(iter(self._skins.values()))
        self._skin = skin
        self._pet_ratio = skin.ratio
        self._sprite_index = 0
        self._sprite_cache = []
        if hasattr(self, "_sprite_timer") and self._sprite_timer.isActive():
            interval = max(10, round(1000 / skin.fps))
            if self._sprite_timer.interval() != interval:
                self._sprite_timer.setInterval(interval)
        if hasattr(self, "pet_label"):
            self._update_pet()
        # 按角色自动改精灵默认名字(设置里取消"使用默认名字"则不覆盖)
        auto = True
        if isinstance(self.config.pet, dict):
            auto = bool(self.config.pet.get("auto_name", True))
        if auto and skin.char_name and skin.char_name != self.config.elf_name:
            self.config.elf_name = skin.char_name
            self.elf.name = skin.char_name
            try:
                self.config.save()
            except Exception:
                pass
            self.setWindowTitle(skin.char_name)
            module.log_write(f"皮肤角色名生效: {skin.char_name}")
        module.log_write(f"切换皮肤 {skin}")
        return True

    def _prewarm_sprite_cache(self):
        """窗口显示后预热当前皮肤的动作×朝向缓存。"""
        if self._skin and self.pet_label:
            self._skin.prewarm(self.pet_label.width(), self.pet_label.height())

    def _next_sprite(self):
        if not self._sprite_cache or not self.isVisible():
            return
        self._sprite_index = (self._sprite_index + 1) % len(self._sprite_cache)
        self.pet_label.setPixmap(self._sprite_cache[self._sprite_index])

    def _set_anim(self, name: str):
        """切换待机/走路动作;帧与缓存由皮肤实例按动作名提供。"""
        if name == self._anim_name or not self._skin:
            return
        if not self._skin.frames(name):
            return
        self._anim_name = name
        self._sprite_index = 0
        if hasattr(self, "_sprite_timer"):
            interval = max(10, round(1000 / self._skin.fps))
            if self._sprite_timer.interval() != interval:
                self._sprite_timer.setInterval(interval)
        # 大窗口下 label 需按新动作的画布比例重新 fit
        if self._mode == "large" and hasattr(self, "pet_label"):
            w, h = self.width(), self.height()
            pet = self._large_rects(w, h)["pet"]
            self.pet_label.setGeometry(self._fit_pet_rect(pet, w, h))
        self._update_pet()

    def _set_facing(self, direction: str):
        """切换左右朝向;与皮肤原生朝向不同时由缓存阶段镜像,不额外保存帧文件。"""
        if direction not in ("left", "right") or direction == self._facing:
            return
        self._facing = direction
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
        for bubble in self._bubbles.values():
            if bubble.isVisible():
                rect = rect.united(bubble.geometry())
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
    def _on_random_status(self):
        """轮询随机状态(仅活跃状态期间);待机固定用 Relax(idle)。"""
        if self.elf.status == Status.Sleeping:
            return
        self.elf.random_status()

    def _sleep_after_s(self) -> int:
        """闲置多少秒后入睡,0 表示不自动睡。"""
        try:
            return max(0, int(self.config.pet.get("sleep_after_s", 300)))
        except (AttributeError, TypeError, ValueError):
            return 300

    def _check_sleep(self):
        """闲置超过阈值时进入睡眠;鼠标悬停不算操作。"""
        after = self._sleep_after_s()
        if after <= 0 or self.elf.status == Status.Sleeping:
            return
        if time.monotonic() - self._last_active >= after:
            self.elf.status = Status.Sleeping
            module.log_write(f"闲置超过 {after}s,进入睡眠")

    def _mark_active(self, reason: str = ""):
        """记录一次有效交互(拖动/对话);睡眠中被唤醒回到活跃状态。"""
        self._last_active = time.monotonic()
        if self.elf.status != Status.Sleeping:
            return
        self.elf.status = Status.Idle
        self._idle_anim = "idle"
        module.log_write(f"已唤醒({reason})")

    def _current_anim(self) -> str:
        """按角色状态解析应播放的动作,缺失帧自动回退。"""
        skin = self._skin
        if skin is None:
            return "idle"
        if self.elf.status == Status.Walking:
            return "walk"
        if self.elf.status == Status.Sleeping:
            return "sleep" if skin.has("sleep") else "idle"
        chosen = getattr(self, "_idle_anim", "idle")
        return chosen if skin.has(chosen) else "idle"

    def _move_step(self):
        """Walking 时朝目标位置移动，并按水平方向切换左右动作。"""
        # 关闭走动后回到待机/睡眠动作(睡眠状态保持睡眠)
        if not getattr(self.elf, "walk_enabled", True):
            if self.elf.status == Status.Walking:
                self.elf.status = Status.Idle
            self._set_anim(self._current_anim())
            return

        # 鼠标经过悬浮窗时停下(睡觉状态保持睡觉动作)
        if self._mouse_over:
            if self.elf.status == Status.Walking:
                self.elf.status = Status.Idle
            self._set_anim(self._current_anim())
            return

        if self.elf.status != Status.Walking:
            self._set_anim(self._current_anim())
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
            self._set_anim(self._current_anim())
            return

        self._set_anim("walk")
        self.move(
            x + int(self.elf.speed * dx / distance),
            y + int(self.elf.speed * dy / distance),
        )

    # ------------------------------------------------------------------
    # 对话(工作线程执行,主线程只做界面更新)
    # ------------------------------------------------------------------
    def on_send(self):
        module.log_write(
            f"发送: text={self.input_box.text().strip()[:20]!r} "
            f"enabled={self.input_box.isEnabled()} "
            f"worker={'运行中' if self._worker is not None and self._worker.isRunning() else '无'} "
            f"agent={'有' if self.agent else '无'}")
        self._mark_active("对话")
        text = self.input_box.text().strip()
        if not text:
            return
        if self._worker is not None and self._worker.isRunning():
            return  # 上一轮还没结束
        self.input_box.clear()
        self._bubble_timer.stop()
        # 气泡只显示最近一轮对话
        for bubble in self._bubbles.values():
            bubble.clear()
        if self.display:
            self.display.append(f"你:{text}")

        if self.agent is None:
            return

        self.input_box.setEnabled(False)
        if self.display:
            self.display.append(f"{self.elf.name}:")

        from Tools.tools import Ask_user

        try:
            worker = ChatWorker(self.agent, text)
            worker.chunk.connect(self._on_chat_chunk)
            worker.done.connect(self._on_chat_done)
            worker.failed.connect(self._on_chat_fail)
            worker.ask_requested.connect(self._do_ask_dialog)
            Ask_user._ask_hook = worker.ask
            self._worker = worker
            worker.start()
        except Exception as e:
            # 任何创建/启动失败都要恢复输入框,避免永久卡死
            Ask_user._ask_hook = None
            self.input_box.setEnabled(True)
            module.log_write(f"ChatWorker 启动失败: {e!r}")
            if self.display:
                self.display.append(f"\n[错误] 无法发起对话: {e}")
            return
        module.log_write("ChatWorker 已启动")
        # 首 token 前给出"思考中"占位,回复到达后替换
        self._thinking = True
        self._has_reply = True
        self._update_display_visible()
        self._append_reply("思考中…")

    _THINKING_TEXT = "思考中…"

    def _clear_thinking(self):
        """移除气泡末尾的"思考中"占位符(如果还在)。"""
        if not self._thinking:
            return
        self._thinking = False
        for bubble in self._bubbles.values():
            cursor = bubble.textCursor()
            cursor.movePosition(QTextCursor.MoveOperation.End)
            cursor.movePosition(
                QTextCursor.MoveOperation.PreviousCharacter,
                QTextCursor.MoveMode.KeepAnchor,
                len(self._THINKING_TEXT),
            )
            if cursor.selectedText().endswith(self._THINKING_TEXT):
                cursor.removeSelectedText()
            bubble.setTextCursor(cursor)

    def _append_reply(self, piece: str):
        """把回复文本追加到所有对话泡(内容同步)。"""
        for bubble in self._bubbles.values():
            cursor = bubble.textCursor()
            cursor.movePosition(QTextCursor.MoveOperation.End)
            cursor.insertText(piece)
            bubble.setTextCursor(cursor)
            bubble.ensureCursorVisible()

    def _on_chat_chunk(self, piece: str):
        if piece:
            self._clear_thinking()
            self._has_reply = True
            self._update_display_visible()
            self._append_reply(piece)

    def _on_chat_done(self, result):
        from Tools.tools import Ask_user

        Ask_user._ask_hook = None
        self._clear_thinking()
        if result:  # 非流式:一次性插入完整回复
            text = result.get("text", "")
            self._append_reply(text)
            if text.strip():
                self._has_reply = True
                self._update_display_visible()
            self._bubble_timer.start(self._hide_ms("reply_hide_s", 30))
        else:  # 流式:已逐块输出
            self._bubble_timer.start(self._hide_ms("stream_hide_s", 10))
        self.input_box.setEnabled(True)

    def _on_chat_fail(self, message: str):
        from Tools.tools import Ask_user

        Ask_user._ask_hook = None
        self._clear_thinking()
        module.log_write(f"对话失败: {message}")
        self._has_reply = True
        self._update_display_visible()
        if self.display:
            self.display.append(f"\n{message}")
        self._bubble_timer.start(self._hide_ms("reply_hide_s", 30))
        self.input_box.setEnabled(True)

    def _do_ask_dialog(self, question: str, default: str):
        """主线程槽:模型 ask_user 工具弹窗,结果回传给工作线程。"""
        from PySide6.QtWidgets import QInputDialog

        text, ok = QInputDialog.getText(self, "助手询问", question, default=default)
        if self._worker is not None:
            self._worker.provide_answer(text.strip() if ok else "用户取消了回答")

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
        """设置保存后刷新名字、尺寸、布局、层级、皮肤和气泡样式。"""
        self.setWindowTitle(self.elf.name)
        self.setFixedSize(*self.elf.size)
        self._apply_layout()
        self._apply_window_layer()
        self._status_timer.setInterval(self._status_interval_ms())
        for bubble in self._bubbles.values():
            bubble.apply_config()
        skin = None
        if isinstance(self.config.pet, dict):
            skin = self.config.pet.get("skin")
        if skin and (self._skin is None or skin != self._skin.key):
            self.set_skin(skin)
        if self.isVisible():
            self.show()

    def mousePressEvent(self, event):
        """左键按下(拖动开始)记为有效交互,睡眠中会被唤醒。"""
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_drag = True
            self._mark_active("按下/拖动")
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if getattr(self, "_press_drag", False) and event.buttons() & Qt.MouseButton.LeftButton:
            self._mark_active("拖动")
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        """拖动结束后保存位置比例,并同步给 Elf。"""
        self._press_drag = False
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
        """关闭时只保存宽度;高度由 Elf 决定;顺手回收对话线程。"""
        self.config.window["size"] = self.width()
        self.config.save()
        worker = self._worker
        if worker is not None and worker.isRunning():
            from Tools.tools import Ask_user

            Ask_user._ask_hook = None
            worker.provide_answer("")  # 解除可能存在的弹窗等待
            worker.requestInterruption()
            worker.wait(3000)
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
