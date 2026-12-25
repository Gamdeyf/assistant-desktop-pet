"""Assistant 桌面助手主程序。"""
import sys

from PySide6.QtWidgets import QApplication, QMessageBox

from Modules import Stream
from Modules.ManualError import AssistantError
from Modules.Stream import Module
from Services.service import Agent, Elf
from UI.floating_window import FloatingWindow
from UI.tray import TrayManager

__version__ = "0.6.3"
module = Module("Assistant")


def main():
    # 1. 初始化:检查文件、加载配置(必须在创建业务对象前)
    module.log_write(f"启动 Assistant {__version__}")
    Stream.init()
    module.log_write("配置和资源检查完成")

    # 2. 创建 Qt 应用
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)  # 关闭窗口后驻留托盘

    # 3. 业务对象 + 模型代理,并自动注册 Tools 包里的工具
    try:
        elf = Elf()
        agent = Agent()
        agent.register_tools_from_package("Tools")
    except AssistantError as e:
        module.log_write(f"初始化失败[{e.ERROR_CODE}]: {e}")
        QMessageBox.critical(None, "启动失败", f"初始化失败: {e}")
        sys.exit(e.ERROR_CODE or 1)

    # 4. 创建主窗口和系统托盘
    window = FloatingWindow(elf, agent)
    tray = TrayManager(window)
    window.show()
    module.log_write("主窗口和系统托盘已创建")

    # 5. 退出时清理内置 llama-server 子进程
    from Services.llama_server import get_manager
    app.aboutToQuit.connect(get_manager().shutdown)

    # 6. 进入事件循环
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
