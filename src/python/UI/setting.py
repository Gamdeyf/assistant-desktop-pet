import os
import sys

# 支持直接从 UI 目录运行:把包根(src/python)加入 sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from Modules.ManualError import ConfigError
from Modules.Stream import Config, Module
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
    QFileDialog,
    QMessageBox,
)

from UI.style import load_style

module = Module("Settings")


class ModelSection(QWidget):
    """模型设置区块:是否本地、模型名、URL、Key,自动联动显隐。

    with_cloud=True 时,选择本地模型后会多出"配合云端模型"选项及云端设置。
    """

    def __init__(self, model: dict, with_cloud: bool = False, parent=None):
        super().__init__(parent)

        self.with_cloud = with_cloud
        cloud = model.get("cloud", {}) or {}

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

        # 本地模型配合云端:云端模型的名称、地址、Key
        self.cloud_check = QCheckBox("配合云端模型(本地模型无法完成时向云端求助)")
        self.cloud_check.setChecked(bool(cloud.get("enabled", False)))
        layout.addWidget(self.cloud_check)

        self.cloud_name_label = QLabel("云端模型名称：")
        layout.addWidget(self.cloud_name_label)
        self.cloud_name_line = QLineEdit(cloud.get("name", ""))
        self.cloud_name_line.setPlaceholderText("如 gpt-4o-mini")
        layout.addWidget(self.cloud_name_line)

        self.cloud_url_label = QLabel("云端API地址：")
        layout.addWidget(self.cloud_url_label)
        self.cloud_url_line = QLineEdit(cloud.get("url", ""))
        self.cloud_url_line.setPlaceholderText("如 https://api.openai.com/v1")
        layout.addWidget(self.cloud_url_line)

        self.cloud_key_label = QLabel("云端API key：")
        layout.addWidget(self.cloud_key_label)
        self.cloud_key_line = QLineEdit(cloud.get("api_key", ""))
        self.cloud_key_line.setPlaceholderText("云端模型的 API Key")
        layout.addWidget(self.cloud_key_line)

        # 有值就显示(过滤旧版占位 local/ollama);本地时也保留值,避免保存时覆盖
        url = model.get("url", "")
        key = model.get("api_key", "")
        if url and url != "local":
            self.url_line.setText(url)
        if key and key != "ollama":
            self.key_line.setText(key)

        self.local.toggled.connect(self._update)
        self.cloud_check.toggled.connect(self._update_cloud)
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
        # 只有允许配合云端且选择了本地模型时才出现云端选项
        self.cloud_check.setVisible(self.with_cloud and is_local)
        self._update_cloud(self.cloud_check.isChecked())

    def _update_cloud(self, enabled: bool):
        visible = self.with_cloud and self.local.isChecked() and enabled
        for w in (
            self.cloud_name_label,
            self.cloud_name_line,
            self.cloud_url_label,
            self.cloud_url_line,
            self.cloud_key_label,
            self.cloud_key_line,
        ):
            w.setVisible(visible)

    def value(self) -> dict:
        """导出为配置里的 model 字典;本地时也保留地址/Key,避免覆盖。"""
        data = {
            "local": self.local.isChecked(),
            "url": self.url_line.text().strip(),
            "api_key": self.key_line.text().strip(),
            "name": self.name_line.text().strip(),
        }
        if self.with_cloud:
            data["cloud"] = {
                "enabled": self.cloud_check.isChecked(),
                "url": self.cloud_url_line.text().strip(),
                "api_key": self.cloud_key_line.text().strip(),
                "name": self.cloud_name_line.text().strip(),
            }
        return data


class SettingWindow(QWidget):
    # 保存后发出,主程序可据此刷新配置
    saved = Signal()

    def __init__(self, config: Config | None = None, parent=None):
        super().__init__(parent)

        self.set = config or Config()
        self.setObjectName("settingWindow")
        self._drag_pos = None
        self._layout_editor = None
        self._history_window = None

        # 窗口:无边框 + 半透明 + 置顶(自定义关闭按钮和拖动)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, True)
        # 半透明窗口:面板负责深色背景与圆角
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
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

        self.close_btn = QPushButton("×")
        self.close_btn.setObjectName("closeBtn")
        self.close_btn.setFixedSize(24, 24)
        self.close_btn.clicked.connect(self.close)
        top.addWidget(self.close_btn, 0, Qt.AlignmentFlag.AlignTop)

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

        layout.addWidget(QLabel("大窗口页面布局："))
        self.layout_btn = QPushButton("编辑大窗口页面布局")
        self.layout_btn.clicked.connect(self.open_layout_editor)
        layout.addWidget(self.layout_btn)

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

        layout.addWidget(QLabel("历史消息："))
        self.history_btn = QPushButton("查看历史消息")
        self.history_btn.clicked.connect(self.open_history)
        layout.addWidget(self.history_btn)

        # Agent 模型
        layout.addWidget(QLabel(""))
        layout.addWidget(QLabel("Agent模型："))
        self.agent_section = ModelSection(self.set.agent_model, with_cloud=True)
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
        try:
            self.set.save()
        except ConfigError as e:
            module.log_write(f"保存设置失败: {e}")
            QMessageBox.warning(self, "保存失败", str(e))
            return
        module.log_write("保存设置")
        self.saved.emit()

    def open_history(self):
        """打开历史消息查看窗口。"""
        from UI.history_view import HistoryWindow

        if self._history_window is None:
            self._history_window = HistoryWindow(self.set, self)
        self._history_window.load()
        self._history_window.move_center()
        self._history_window.show()
        self._history_window.raise_()

    def open_layout_editor(self):
        """打开独立的大窗口页面布局编辑窗口。"""
        from UI.layout_editor import LayoutEditor

        # 让编辑窗口参考尺寸跟随当前滑块,而不是上次保存的值
        self.set.window["size"] = self.size_slider.value()
        if self._layout_editor is None:
            self._layout_editor = LayoutEditor(self.set, self)
            self._layout_editor.saved.connect(self.saved.emit)
        self._layout_editor.refresh_reference()
        self._layout_editor.move_center()
        self._layout_editor.show()
        self._layout_editor.raise_()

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
