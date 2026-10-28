import sys
from PySide6.QtWidgets import (
    QApplication,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


class MainWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("QMessageBox 示例")
        self.resize(420, 340)

        layout = QVBoxLayout(self)

        self.log = QLabel("点击下面的按钮查看不同类型的消息框")
        self.log.setWordWrap(True)
        layout.addWidget(self.log)

        # 信息提示框
        btn_info = QPushButton("信息提示 information")
        btn_info.clicked.connect(self.show_information)
        layout.addWidget(btn_info)

        # 警告框
        btn_warning = QPushButton("警告 warning")
        btn_warning.clicked.connect(self.show_warning)
        layout.addWidget(btn_warning)

        # 错误框
        btn_critical = QPushButton("错误 critical")
        btn_critical.clicked.connect(self.show_critical)
        layout.addWidget(btn_critical)

        # 询问框(是 / 否)
        btn_question = QPushButton("询问 question")
        btn_question.clicked.connect(self.show_question)
        layout.addWidget(btn_question)

        # 自定义按钮
        btn_custom = QPushButton("自定义按钮")
        btn_custom.clicked.connect(self.show_custom)
        layout.addWidget(btn_custom)

    def show_information(self):
        # 只有"确定"按钮的信息框
        QMessageBox.information(self, "提示", "操作成功!")
        self.log.setText("information 已关闭")

    def show_warning(self):
        QMessageBox.warning(self, "警告", "磁盘空间不足!")
        self.log.setText("warning 已关闭")

    def show_critical(self):
        QMessageBox.critical(self, "错误", "无法保存文件!")
        self.log.setText("critical 已关闭")

    def show_question(self):
        # question 返回用户点击的按钮;默认选中"否"防止误操作
        ret = QMessageBox.question(
            self,
            "确认",
            "确定要删除吗?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if ret == QMessageBox.StandardButton.Yes:
            self.log.setText("询问结果:用户点了 是")
        else:
            self.log.setText("询问结果:用户点了 否")

    def show_custom(self):
        # 自己添加按钮,并用 clickedButton() 判断点了哪个
        box = QMessageBox(self)
        box.setWindowTitle("自定义")
        box.setText("请选择一个操作")
        box.setIcon(QMessageBox.Icon.Question)
        yes_btn = box.addButton("确定", QMessageBox.ButtonRole.YesRole)
        box.addButton("取消", QMessageBox.ButtonRole.NoRole)
        box.exec()

        if box.clickedButton() is yes_btn:
            self.log.setText("自定义框:点了 确定")
        else:
            self.log.setText("自定义框:点了 取消")


def main():
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
