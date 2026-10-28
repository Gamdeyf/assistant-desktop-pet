import sys
from PySide6.QtWidgets import QApplication, QWidget, QLabel

def main():
    # 创建窗口实例
    app = QApplication(sys.argv)

    # 创建窗口
    window = QWidget()
    window.setWindowTitle("A window")
    window.resize(800, 600)

    # 在窗口上放一个标签
    label = QLabel("A lable", window)
    label.move(300,260)

    # 显示窗口
    window.show()

    # 进入程序的主循环，并通过exit函数确保主循环安全结束
    sys.exit(app.exec())

if __name__ == "__main__":
    main()
