"""Assistant 桌面助手主程序。"""
import sys

from PySide6.QtWidgets import QApplication

from Modules import Stream
from Services.service import Agent, Elf
from UI.floating_window import FloatingWindow
from UI.tray import TrayManager

__version__ = "0.2.0"


def main():
    # 1. 初始化:检查文件、加载配置(必须在创建业务对象前)
    Stream.init()

    # 2. 创建 Qt 应用
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)  # 关闭窗口后驻留托盘

    # 3. 业务对象 + 模型代理,并自动注册 Tools 包里的工具
    elf = Elf()
    agent = Agent()
    agent.register_tools_from_package("Tools")

    # 4. 创建主窗口和系统托盘
    window = FloatingWindow(elf, agent)
    tray = TrayManager(window)
    window.show()

    # 5. 进入事件循环
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
