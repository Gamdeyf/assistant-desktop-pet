import sys
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

# 深色主题:QSS 语法与 CSS 类似,支持选择器、伪状态、子控件
DARK_QSS = """
QWidget {
    background-color: #2b2b2b;
    color: #e6e6e6;
    font-size: 14px;
}
/* 用 objectName 精确选中某个控件 */
QLabel#title {
    font-size: 20px;
    font-weight: bold;
    color: #4fc3f7;
    padding-bottom: 8px;
}
QLineEdit {
    background-color: #3c3c3c;
    border: 1px solid #555555;
    border-radius: 4px;
    padding: 6px;
}
/* :focus 是伪状态,获得焦点时生效 */
QLineEdit:focus {
    border: 1px solid #4fc3f7;
}
QPushButton {
    background-color: #3c6e71;
    border: none;
    border-radius: 4px;
    padding: 8px 16px;
}
QPushButton:hover {
    background-color: #4f8f93;
}
QPushButton:pressed {
    background-color: #2b4f51;
}
QPushButton#primaryButton {
    background-color: #1976d2;
    color: #ffffff;
}
QPushButton#primaryButton:hover {
    background-color: #2196f3;
}
/* 属性选择器:danger="true" 的按钮单独上色 */
QPushButton[danger="true"] {
    background-color: #b71c1c;
    color: #ffffff;
}
QPushButton[danger="true"]:hover {
    background-color: #d32f2f;
}
QCheckBox {
    spacing: 8px;
}
QProgressBar {
    border: 1px solid #555555;
    border-radius: 4px;
    text-align: center;
    height: 18px;
}
/* ::chunk 是进度条的填充部分 */
QProgressBar::chunk {
    background-color: #4fc3f7;
    border-radius: 3px;
}
QSlider::groove:horizontal {
    height: 6px;
    background: #3c3c3c;
    border-radius: 3px;
}
QSlider::handle:horizontal {
    background: #4fc3f7;
    width: 14px;
    margin: -5px 0;
    border-radius: 7px;
}
"""

# 浅色主题:同一套控件换一套配色
LIGHT_QSS = """
QWidget {
    background-color: #f5f5f5;
    color: #222222;
    font-size: 14px;
}
QLabel#title {
    font-size: 20px;
    font-weight: bold;
    color: #1565c0;
    padding-bottom: 8px;
}
QLineEdit {
    background-color: #ffffff;
    border: 1px solid #cccccc;
    border-radius: 4px;
    padding: 6px;
}
QLineEdit:focus {
    border: 1px solid #1565c0;
}
QPushButton {
    background-color: #e0e0e0;
    border: none;
    border-radius: 4px;
    padding: 8px 16px;
}
QPushButton:hover {
    background-color: #d5d5d5;
}
QPushButton:pressed {
    background-color: #c8c8c8;
}
QPushButton#primaryButton {
    background-color: #1976d2;
    color: #ffffff;
}
QPushButton#primaryButton:hover {
    background-color: #1e88e5;
}
QPushButton[danger="true"] {
    background-color: #d32f2f;
    color: #ffffff;
}
QPushButton[danger="true"]:hover {
    background-color: #e53935;
}
QCheckBox {
    spacing: 8px;
}
QProgressBar {
    border: 1px solid #cccccc;
    border-radius: 4px;
    text-align: center;
    height: 18px;
}
QProgressBar::chunk {
    background-color: #1976d2;
    border-radius: 3px;
}
QSlider::groove:horizontal {
    height: 6px;
    background: #dddddd;
    border-radius: 3px;
}
QSlider::handle:horizontal {
    background: #1976d2;
    width: 14px;
    margin: -5px 0;
    border-radius: 7px;
}
"""


class MainWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("QSS 样式表示例")
        self.resize(460, 480)
        self.dark = True

        layout = QVBoxLayout(self)

        self.title = QLabel("QSS 样式演示")
        self.title.setObjectName("title")
        layout.addWidget(self.title)

        self.edit = QLineEdit()
        self.edit.setPlaceholderText("输入一些文字")
        layout.addWidget(self.edit)

        self.primary_btn = QPushButton("主要按钮")
        self.primary_btn.setObjectName("primaryButton")
        layout.addWidget(self.primary_btn)

        # 通过自定义属性 + 属性选择器给"危险按钮"上色
        self.danger_btn = QPushButton("危险操作")
        self.danger_btn.setProperty("danger", "true")
        layout.addWidget(self.danger_btn)

        self.check = QCheckBox("记住我")
        layout.addWidget(self.check)

        row = QHBoxLayout()
        self.progress = QProgressBar()
        self.progress.setValue(60)
        row.addWidget(self.progress)
        layout.addLayout(row)

        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, 100)
        self.slider.setValue(60)
        self.slider.valueChanged.connect(self.progress.setValue)
        layout.addWidget(self.slider)

        self.theme_btn = QPushButton("切换主题(深色 / 浅色)")
        self.theme_btn.clicked.connect(self.toggle_theme)
        layout.addWidget(self.theme_btn)

        self.apply_theme()

    def apply_theme(self):
        # setStyleSheet 会把样式应用到当前窗口及其所有子控件
        self.setStyleSheet(DARK_QSS if self.dark else LIGHT_QSS)

    def toggle_theme(self):
        self.dark = not self.dark
        self.apply_theme()


def main():
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
