from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QGridLayout,
    QPushButton,
)


class LayoutDemo(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("布局示例")
        self.resize(400, 300)

        # 外层垂直布局
        outer = QVBoxLayout(self)

        # 顶部水平布局:放两个按钮
        top = QHBoxLayout()
        top.addWidget(QPushButton("确定"))
        top.addWidget(QPushButton("取消"))
        top.addStretch()  # 弹性空隙,把按钮推到左边
        outer.addLayout(top)

        # 网格布局:3 行 2 列的按钮
        grid = QGridLayout()
        for row in range(3):
            for col in range(2):
                grid.addWidget(QPushButton(f"{row},{col}"), row, col)
        outer.addLayout(grid)


if __name__ == "__main__":
    import sys
    from PySide6.QtWidgets import QApplication

    app = QApplication(sys.argv)
    # 必须用变量保存窗口,否则临时对象会被回收,窗口一闪而过
    window = LayoutDemo()
    window.show()
    sys.exit(app.exec())
