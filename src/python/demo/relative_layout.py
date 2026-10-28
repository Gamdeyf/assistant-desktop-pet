import sys
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


class RelativeDemo(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("布局中的相对定位")
        self.resize(520, 380)

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 20)  # 内边距
        root.setSpacing(12)                       # 子布局之间的间距

        # 顶部靠左:alignment 控制它在可用空间里的对齐方式
        top = QLabel("顶部靠左")
        top.setStyleSheet("background:#cfe8ff; padding:6px;")
        root.addWidget(top, alignment=Qt.AlignmentFlag.AlignLeft)

        # 中间左右两栏:stretch 系数 2 : 1,按比例分宽度
        middle = QHBoxLayout()
        left = QLabel("左栏 stretch=2")
        left.setStyleSheet("background:#cfe8ff; padding:20px;")
        right = QLabel("右栏 stretch=1")
        right.setStyleSheet("background:#ffe0b2; padding:20px;")
        middle.addWidget(left, 2)
        middle.addWidget(right, 1)
        root.addLayout(middle)

        # 顶部靠右:用弹性空隙把标签推到右侧
        top_right_row = QHBoxLayout()
        top_right_row.addStretch()
        top_right = QLabel("右上角靠右")
        top_right.setStyleSheet("background:#d1c4e9; padding:6px;")
        top_right_row.addWidget(top_right)
        root.addLayout(top_right_row)

        # 底部靠右:同样用 addStretch 把按钮推过去
        bottom = QHBoxLayout()
        bottom.addStretch()  # 左侧弹性空隙
        bottom.addWidget(QPushButton("底部靠右的按钮"))
        root.addLayout(bottom)


def main():
    app = QApplication(sys.argv)
    window = RelativeDemo()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
