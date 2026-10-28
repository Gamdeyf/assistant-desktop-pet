import os
import sys

# 支持直接从 UI 目录运行:把包根(src/python)加入 sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from Modules.Stream import Config
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QApplication,
    QWidget,
    QHBoxLayout,
    QVBoxLayout,
    QPushButton,
    QLineEdit,
    QCheckBox,
    QComboBox,
    QSlider,
    QScrollArea,
    QLabel,
    QFrame,
    QFileDialog
)

from UI.style import load_style


class ModelSection(QWidget):
    """模型设置区块:是否本地、模型名、URL、Key,自动联动显隐。"""

    def __init__(self, model: dict, parent=None):
        super().__init__(parent)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.local = QCheckBox("是否是ollama本地模型")
        self.local.setChecked(model.get("local", model.get("url") == "local"))
        layout.addWidget(self.local)

        self.tip = QLabel()
        self.tip.setWordWrap(True)
        self.tip.setStyleSheet("color: #888888;")
        layout.addWidget(self.tip)

        layout.addWidget(QLabel("模型名称："))
        self.name_line = QLineEdit(model.get("name", ""))
        layout.addWidget(self.name_line)

        self.url_label = QLabel("API地址：")
        layout.addWidget(self.url_label)
        self.url_line = QLineEdit()
        self.url_line.setPlaceholderText("如 http://127.0.0.1:8000/v1")
        layout.addWidget(self.url_line)

        self.key_label = QLabel("API key：")
        layout.addWidget(self.key_label)
        self.key_line = QLineEdit()
        self.key_line.setPlaceholderText("远程模型的 API Key")
        layout.addWidget(self.key_line)

        # 有值就显示(过滤旧版占位 local/ollama);本地时也保留值,避免保存时覆盖
        url = model.get("url", "")
        key = model.get("api_key", "")
        if url and url != "local":
            self.url_line.setText(url)
        if key and key != "ollama":
            self.key_line.setText(key)

        self.local.toggled.connect(self._update)
        self._update(self.local.isChecked())

    def _update(self, is_local: bool):
        visible = not is_local
        for w in (self.url_label, self.url_line, self.key_label, self.key_line):
            w.setVisible(visible)
        self.tip.setText(
            "本地模型:无需填写 API 地址和 Key"
            if is_local
            else "远程模型:请填写 API 地址和 Key"
        )

    def value(self) -> dict:
        """导出为配置里的 model 字典;本地时也保留地址/Key,避免覆盖。"""
        return {
            "local": self.local.isChecked(),
            "url": self.url_line.text().strip(),
            "api_key": self.key_line.text().strip(),
            "name": self.name_line.text().strip(),
        }


class SettingWindow(QWidget):
    # 保存后发出,主程序可据此刷新配置
    saved = Signal()

    def __init__(self, config: Config | None = None, parent=None):
        super().__init__(parent)

        self.set = config or Config()
        self.setObjectName("settingWindow")
        self._drag_pos = None

        # 窗口:普通窗口 + 置顶(有标题栏和关闭按钮)
        self.setWindowFlags(
            Qt.WindowType.Window
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, True)
        # 普通窗口无需半透明,开启 QSS 背景绘制
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setWindowTitle("设置")
        self.resize(800, 600)

        # 外层透明,内部面板负责背景和圆角
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        self.panel = QWidget()
        self.panel.setObjectName("settingPanel")
        self.panel.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        outer.addWidget(self.panel)

        panel_layout = QVBoxLayout(self.panel)
        panel_layout.setContentsMargins(0, 0, 0, 0)
        panel_layout.setSpacing(0)

        # 页面布局
        top = QHBoxLayout()
        top.setContentsMargins(6, 6, 6, 6)
        panel_layout.addLayout(top)

        tab = QVBoxLayout()
        tabs = ["set", "text"]

        # 左侧引导按键
        for t in tabs:
            button = QPushButton(t)
            tab.addWidget(button)
        tab.addStretch()          # 按钮靠上排列
        top.addLayout(tab)

        box = QScrollArea()
        box.setFrameShape(QFrame.Shape.NoFrame)
        box.viewport().setAutoFillBackground(False)
        top.addWidget(box, 1)

        inner = QWidget()
        inner.setAutoFillBackground(False)
        layout = QVBoxLayout(inner)
        box.setWidget(inner)
        box.setWidgetResizable(True)

        # 悬浮窗设置
        layout.addWidget(QLabel("悬浮窗设置"))
        layout.addWidget(QLabel(""))

        layout.addWidget(QLabel("助手名字："))
        self.name_line = QLineEdit(self.set.elf_name)
        layout.addWidget(self.name_line)

        layout.addWidget(QLabel("悬浮窗层级："))
        self.layer_combo = QComboBox()
        self.layer_combo.addItem("置顶", "top")
        self.layer_combo.addItem("置底", "bottom")
        self.layer_combo.addItem("正常", "normal")
        idx = self.layer_combo.findData(self.set.window_layer)
        self.layer_combo.setCurrentIndex(idx if idx >= 0 else 0)
        layout.addWidget(self.layer_combo)

        layout.addWidget(QLabel("窗口大小："))
        size_row = QHBoxLayout()
        self.size_slider = QSlider(Qt.Orientation.Horizontal)
        self.size_slider.setRange(50, 500)
        self.size_slider.setValue(int(self.set.window.get("size", 200)))
        size_row.addWidget(self.size_slider)

        self.size_label = QLabel(str(self.size_slider.value()))
        size_row.addWidget(self.size_label)
        layout.addLayout(size_row)

        self.size_slider.valueChanged.connect(
            lambda value: self.size_label.setText(str(value))
        )

        # 程序设置
        layout.addWidget(QLabel(""))
        layout.addWidget(QLabel("程序设置"))
        layout.addWidget(QLabel(""))

        layout.addWidget(QLabel("文件保存位置："))
        self.path = QPushButton("点击选择文件夹")
        self.path.pressed.connect(self.choose_path)
        layout.addWidget(self.path)

        # 智能体设置
        layout.addWidget(QLabel(""))
        layout.addWidget(QLabel("智能体设置"))
        layout.addWidget(QLabel(""))

        self.memory_check = QCheckBox("允许智能体记住你的习惯、物品等个人信息")
        self.memory_check.setChecked(self.set.enable_user_memory)
        layout.addWidget(self.memory_check)

        self.stream_check = QCheckBox("使用流式输出(边生成边显示)")
        self.stream_check.setChecked(self.set.stream)
        layout.addWidget(self.stream_check)

        layout.addWidget(QLabel("思考等级："))
        self.effort_combo = QComboBox()
        for text, value in [
            ("无", "none"),
            ("最低", "minimal"),
            ("低", "low"),
            ("中", "medium"),
            ("高", "high"),
        ]:
            self.effort_combo.addItem(text, value)
        idx = self.effort_combo.findData(self.set.reasoning_effort)
        self.effort_combo.setCurrentIndex(idx if idx >= 0 else 2)
        layout.addWidget(self.effort_combo)

        # Agent 模型
        layout.addWidget(QLabel(""))
        layout.addWidget(QLabel("Agent模型："))
        self.agent_section = ModelSection(self.set.agent_model)
        layout.addWidget(self.agent_section)

        # RAG 模型(与 Agent 完全相同的设置结构)
        layout.addWidget(QLabel(""))
        layout.addWidget(QLabel("RAG模型："))
        self.rag_section = ModelSection(self.set.rag_model)
        layout.addWidget(self.rag_section)

        # 保存按钮
        self.save_btn = QPushButton("保存")
        self.save_btn.clicked.connect(self.save_settings)
        layout.addWidget(self.save_btn)

        load_style(self)

    def save_settings(self):
        """把界面设置写回配置文件。"""
        self.set.elf_name = self.name_line.text().strip() or self.set.elf_name
        self.set.enable_user_memory = self.memory_check.isChecked()
        self.set.stream = self.stream_check.isChecked()
        self.set.window_layer = self.layer_combo.currentData()
        self.set.reasoning_effort = self.effort_combo.currentData()
        self.set.window["size"] = self.size_slider.value()
        self.set.agent_model = self.agent_section.value()
        self.set.rag_model = self.rag_section.value()
        self.set.save()
        self.saved.emit()

    def closeEvent(self, event):
        """退出时自动保存设置。"""
        self.save_settings()
        event.accept()

    # ----- 拖动窗口(按住空白处) -----
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = (
                event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            )
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag_pos is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def hideEvent(self, event):
        """Popup 失焦隐藏时也保存一次(避免只靠 closeEvent)。"""
        self.save_settings()
        super().hideEvent(event)

    def mouseReleaseEvent(self, event):
        self._drag_pos = None
        super().mouseReleaseEvent(event)

    def move_center(self):
        screen = QApplication.primaryScreen().geometry()
        size = self.geometry()
        x = (screen.width() - size.width()) / 2
        y = (screen.height() - size.height()) / 2
        self.move(x, y)

    def choose_path(self):
        path = QFileDialog.getExistingDirectory(self, "选择文件夹", "./")


def open_settings(parent=None) -> SettingWindow:
    """打开设置窗口并返回实例(调用方需要保存引用,防止被回收)。"""
    window = SettingWindow(Config(), parent)
    window.move_center()
    window.show()
    return window


def main_loop():
    # 独立运行时先加载已有配置,否则会用默认值覆盖
    Config().load()

    app = QApplication(sys.argv)

    window = SettingWindow()
    window.move_center()
    window.show()

    code = app.exec()

    sys.exit(code)


if __name__ == "__main__":
    main_loop()
