"""F9 控制 60FPS 录屏工具(录制 + 自动抽帧)

运行:
    python src/python/record_tool.py

操作:
    F9    开始 / 停止录屏(全局,不需要窗口焦点)
    Ctrl+C 退出

保存:
    data/recordings/<时间戳>/video.mp4
    data/recordings/<时间戳>/frames/frame_000001.png   (停止后自动抽取)
"""
import ctypes
import ctypes.wintypes
import signal
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QAbstractNativeEventFilter, QObject, QTimer
from PySide6.QtWidgets import QApplication

from imageio_ffmpeg import get_ffmpeg_exe

# 兼容从任意工作目录运行:把包根(src/python)加入模块搜索路径
import sys as _sys, pathlib as _pathlib
_PKG_ROOT = str(_pathlib.Path(__file__).resolve().parents[1])
if _PKG_ROOT not in _sys.path:
    _sys.path.insert(0, _PKG_ROOT)

from Modules.Stream import Module

module = Module("record_tool")
module.log_write("module loaded")

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

FFMPEG = get_ffmpeg_exe()
HOTKEY_ID = 1
WM_HOTKEY = 0x0312
MOD_NOREPEAT = 0x4000
FPS = 60
AUTO_EXTRACT = True  # 停止后自动把视频抽成逐帧图片

# 优先纯 F 键;被占用时依次往后试
HOTKEY_CANDIDATES = [
    ("F9", 0x78, 0x0000),
    ("F10", 0x79, 0x0000),
    ("F11", 0x7A, 0x0000),
    ("F8", 0x77, 0x0000),
    ("F12", 0x7B, 0x0000),
    ("Ctrl+F12", 0x7B, 0x0002),
]

# src/python -> src -> 项目根
PROJECT_ROOT = Path(__file__).resolve().parents[3]
OUTPUT_DIR = PROJECT_ROOT / "data" / "recordings"


class HotkeyFilter(QAbstractNativeEventFilter):
    """接收 RegisterHotKey 产生的 WM_HOTKEY。"""

    def __init__(self, callback):
        super().__init__()
        self.callback = callback

    def nativeEventFilter(self, eventType, message):
        if eventType in (b"windows_generic_MSG", "windows_generic_MSG"):
            msg = ctypes.wintypes.MSG.from_address(int(message))
            if msg.message == WM_HOTKEY and msg.wParam == HOTKEY_ID:
                self.callback()
                return True
        return False


class ScreenRecorder(QObject):
    def __init__(self):
        super().__init__()
        self.proc = None
        self.session_dir = None
        self._log = None
        self._hotkey_was_down = False

        # 优先注册系统级全局热键;F9 被占用时自动换其它键
        self._filter = HotkeyFilter(self.toggle)
        self._app = QApplication.instance()
        self._app.installNativeEventFilter(self._filter)

        self._hotkey_name = None
        for name, vk, mod in HOTKEY_CANDIDATES:
            if ctypes.windll.user32.RegisterHotKey(
                None, HOTKEY_ID, MOD_NOREPEAT | mod, vk
            ):
                self._hotkey_name = name
                break

        if self._hotkey_name:
            print(f"全局热键: {self._hotkey_name}")
            self._key_timer = None
        else:
            # 全被占用时退回轮询 F9
            print("全局热键都被占用,改用轮询 F9")
            self._key_timer = QTimer(self)
            self._key_timer.setInterval(80)
            self._key_timer.timeout.connect(self._poll_f9)
            self._key_timer.start()

    def _poll_f9(self):
        down = bool(ctypes.windll.user32.GetAsyncKeyState(0x78) & 0x8000)
        if down and not self._hotkey_was_down:
            self.toggle()
        self._hotkey_was_down = down

    def cleanup(self):
        """退出时停止录制并注销热键。"""
        self.stop()
        if self._hotkey_name:
            ctypes.windll.user32.UnregisterHotKey(None, HOTKEY_ID)
            self._hotkey_name = None

    def toggle(self):
        if self.proc is None:
            self.start()
        else:
            self.stop()

    def start(self):
        self.session_dir = OUTPUT_DIR / datetime.now().strftime("%Y%m%d_%H%M%S")
        self.session_dir.mkdir(parents=True, exist_ok=True)
        video = self.session_dir / "video.mp4"
        self._log = open(self.session_dir / "ffmpeg.log", "w", encoding="utf-8")

        cmd = [
            FFMPEG,
            "-y",
            "-loglevel", "error",
            "-f", "gdigrab",
            "-framerate", str(FPS),
            "-i", "desktop",
            "-c:v", "libx264",
            "-preset", "ultrafast",
            "-crf", "20",
            "-pix_fmt", "yuv420p",
            str(video),
        ]
        self.proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=self._log,
        )
        print(f"开始录屏({FPS} FPS)-> {video}")

        QTimer.singleShot(500, self._check_started)

    def _check_started(self):
        if self.proc is not None and self.proc.poll() is not None:
            print("录制进程启动失败,请查看 ffmpeg.log")
            self._close_log()
            self.proc = None

    def stop(self):
        proc = self.proc
        if proc is None:
            return
        self.proc = None

        # 让 ffmpeg 正常收尾(写完文件尾)
        try:
            if proc.stdin:
                proc.stdin.write(b"q")
                proc.stdin.flush()
        except Exception:
            pass

        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()

        self._close_log()
        print("停止录屏")

        if AUTO_EXTRACT:
            self.extract_frames()

    def _close_log(self):
        if self._log is not None:
            self._log.close()
            self._log = None

    def extract_frames(self):
        """把录制的视频按原始帧率抽成 PNG。"""
        if self.session_dir is None:
            return

        video = self.session_dir / "video.mp4"
        frames_dir = self.session_dir / "frames"
        frames_dir.mkdir(exist_ok=True)

        cmd = [
            FFMPEG,
            "-y",
            "-loglevel", "error",
            "-i", str(video),
            str(frames_dir / "frame_%06d.png"),
        ]
        print("正在抽帧...")
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        print(f"抽帧完成 -> {frames_dir}")


def main():
    if sys.platform != "win32":
        print("gdigrab 仅支持 Windows")
        return

    app = QApplication(sys.argv)
    recorder = ScreenRecorder()

    def on_quit(*_):
        recorder.cleanup()
        app.quit()

    signal.signal(signal.SIGINT, on_quit)
    app.aboutToQuit.connect(recorder.cleanup)

    # 让 Python 信号(SIGINT)能在 Qt 事件循环里被处理
    tick = QTimer()
    tick.timeout.connect(lambda: None)
    tick.start(200)

    if recorder._hotkey_name:
        print(f"按 {recorder._hotkey_name} 开始/停止录屏,Ctrl+C 退出")
    else:
        print("按 F9 开始/停止录屏(轮询),Ctrl+C 退出")
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
