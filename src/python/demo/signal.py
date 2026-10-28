import sys
from PySide6.QtWidgets import (
    QApplication,
    QWidget,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QCheckBox,
)


class Form(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("表单示例")

        layout = QVBoxLayout(self)  # 垂直布局,见第 6 章

        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("请输入姓名")
        layout.addWidget(self.name_edit)

        self.agree_check = QCheckBox("我同意用户协议")
        layout.addWidget(self.agree_check)

        self.submit_btn = QPushButton("提交")
        self.submit_btn.clicked.connect(self.on_submit)
        layout.addWidget(self.submit_btn)

        self.result_label = QLabel("等待提交…")
        layout.addWidget(self.result_label)

    def on_submit(self):
        name = self.name_edit.text()
        if not name:
            self.result_label.setText("姓名不能为空")
            return
        if not self.agree_check.isChecked():
            self.result_label.setText("请先同意用户协议")
            return
        self.result_label.setText(f"提交成功:欢迎 {name}")


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = Form()
    window.show()
    sys.exit(app.exec())
