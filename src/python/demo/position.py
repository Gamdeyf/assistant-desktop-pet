import sys
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QWidget


class PositionDemo(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("坐标定位示例")
        # 固定窗口大小,避免缩放时坐标错位
        self.setFixedSize(400, 300)

        # move(x, y):只设置位置,控件大小保持默认
        label = QLabel("我用 move(20, 20) 定位", self)
        label.move(20, 20)

        # setGeometry(x, y, w, h):一次设置位置和宽高
        btn = QPushButton("setGeometry(20, 60, 220, 40)", self)
        btn.setGeometry(20, 60, 220, 40)

        # 坐标原点在父控件左上角 (0, 0),x 向右、y 向下
        tip = QLabel("父控件左上角是原点 (0, 0)", self)
        tip.setGeometry(20, 120, 300, 30)

        # 放在右下角附近,直观感受坐标系方向
        corner = QLabel("这是 (250, 250) 附近", self)
        corner.setGeometry(250, 250, 130, 30)


def main():
    app = QApplication(sys.argv)
    window = PositionDemo()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
