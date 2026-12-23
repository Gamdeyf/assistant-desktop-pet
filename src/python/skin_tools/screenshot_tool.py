"""F12 控制 60FPS 截屏工具

运行:
    python src/python/screenshot_tool.py

操作:
    F12   开始 / 停止截屏(全局,不需要窗口焦点)
    Ctrl+C 退出

保存:
    data/screenshots/<时间戳>/frame_000000.png
"""
import ctypes
import signal
import sys
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QObject, QTimer
from PySide6.QtWidgets import QApplication

# 兼容从任意工作目录运行:把包根(src/python)加入模块搜索路径
import sys as _sys, pathlib as _pathlib
_PKG_ROOT = str(_pathlib.Path(__file__).resolve().parents[1])
if _PKG_ROOT not in _sys.path:
    _sys.path.insert(0, _PKG_ROOT)

from Modules.Stream import Module

module = Module("screenshot_tool")
module.log_write("module loaded")

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

F12_VK = 0x7B
FPS = 60
INTERVAL_MS = max(1, int(1000 / FPS))

# src/python -> src -> 项目根
PROJECT_ROOT = Path(__file__).resolve().parents[3]
OUTPUT_DIR = PROJECT_ROOT / "data" / "screenshots"


class ScreenRecorder(QObject):
    def __init__(self):
        super().__init__()
        self.recording = False
        self.frame_index = 0
        self.session_dir = None
        self._f12_was_down = False

        # 轮询 F12 状态(全局生效,穿透后也能检测)
        self._key_timer = QTimer(self)
        self._key_timer.setInterval(80)
        self._key_timer.timeout.connect(self._poll_f12)
        self._key_timer.start()

        # 60FPS 截屏定时器
        self._shot_timer = QTimer(self)
        self._shot_timer.setInterval(INTERVAL_MS)
        self._shot_timer.timeout.connect(self._grab_frame)

    def _poll_f12(self):
        down = bool(ctypes.windll.user32.GetAsyncKeyState(F12_VK) & 0x8000)
        if down and not self._f12_was_down:
            self.toggle()
        self._f12_was_down = down

    def toggle(self):
        if self.recording:
            self.stop()
        else:
            self.start()

    def start(self):
        self.session_dir = OUTPUT_DIR / datetime.now().strftime("%Y%m%d_%H%M%S")
        self.session_dir.mkdir(parents=True, exist_ok=True)
        self.frame_index = 0
        self.recording = True
        self._shot_timer.start()
        print(f"开始截屏({FPS} FPS)-> {self.session_dir}")

    def stop(self):
        self.recording = False
        self._shot_timer.stop()
        print(f"停止截屏,共保存 {self.frame_index} 帧")

    def _grab_frame(self):
        screen = QApplication.primaryScreen()
        if screen is None:
            return

        pixmap = screen.grabWindow(0)
        path = self.session_dir / f"frame_{self.frame_index:06d}.png"
        pixmap.save(str(path))
        self.frame_index += 1

        if self.frame_index % FPS == 0:
            print(f"已保存 {self.frame_index} 帧")


def main():
    if sys.platform != "win32":
        print("该工具使用 Windows 全局热键,仅支持 Windows")
        return

    app = QApplication(sys.argv)
    recorder = ScreenRecorder()

    # 让 Ctrl+C 能退出 Qt 事件循环
    signal.signal(signal.SIGINT, lambda *args: app.quit())
    tick = QTimer()
    tick.timeout.connect(lambda: None)
    tick.start(200)

    print("按 F12 开始/停止截屏,Ctrl+C 退出")
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
