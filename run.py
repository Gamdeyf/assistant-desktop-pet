"""桌面助手启动入口。

源码运行时从项目根目录启动；打包后从 exe 所在目录启动，
保证 data、config.json、sprites 等相对资源始终能被找到。
"""
import os
import sys
import tempfile
from pathlib import Path


def _app_root() -> Path:
    """返回程序根目录（源码模式为项目根目录，打包模式为 exe 目录）。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


ROOT = _app_root()
os.chdir(ROOT)

# 源码模式需要把 src/python 加入模块搜索路径；打包后模块已在 exe 内。
if not getattr(sys, "frozen", False):
    sys.path.insert(0, str(ROOT / "src" / "python"))

from Assistant import main as app_main
from Modules.Stream import Module

module = Module("Launcher")


def smoke_test() -> int:
    """无界面自检：验证配置、模型对象和桌宠帧都能加载。"""
    module.log_write("开始无界面自检")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

    from PySide6.QtWidgets import QApplication

    from Modules import Stream
    from Services.service import Agent, Elf
    from UI.floating_window import FloatingWindow

    Stream.init()
    app = QApplication([])
    window = FloatingWindow(Elf(), Agent())
    skin = window._skin
    result = (
        f"frames={len(skin.frames(window._anim_name)) if skin else 0};"
        f"fps={skin.fps if skin else 0};"
        f"cache={len(window._sprite_cache)}"
    )
    Path(tempfile.gettempdir(), "assistant_smoke_test.txt").write_text(
        result, encoding="utf-8"
    )
    module.log_write(f"自检完成 {result}")
    print(result)
    return 0


if __name__ == "__main__":
    if "--smoke-test" in sys.argv:
        raise SystemExit(smoke_test())
    if "--render-child" in sys.argv:
        # 皮肤导入的子进程渲染模式:QWebEngine 必须在独立进程主线程运行
        sys.argv = [sys.argv[0]] + sys.argv[sys.argv.index("--render-child") + 1:]
        from Services.spine_render import main as render_main
        render_main()
        raise SystemExit(0)
    module.log_write("启动主程序")
    app_main()
