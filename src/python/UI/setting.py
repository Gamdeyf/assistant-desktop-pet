import os
import sys

# 支持直接从 UI 目录运行:把包根(src/python)加入 sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from Modules.ManualError import ConfigError
from Modules.Stream import Config, Module
from Services.elf import Elf
from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QApplication,
    QWidget,
    QGridLayout,
    QHBoxLayout,
    QVBoxLayout,
    QPushButton,
    QLineEdit,
    QCheckBox,
    QScrollArea,
    QLabel,
    QFrame,
    QFileDialog,
    QMessageBox,
    QColorDialog,
)

from UI.nowheel import NoWheelComboBox, NoWheelDoubleSpinBox, NoWheelSlider
from UI.style import load_style

module = Module("Settings")


class ColorButton(QPushButton):
    """颜色选择按钮:显示当前色块,点击弹出系统调色板。"""

    def __init__(self, color: str = "#000000", parent=None):
        super().__init__(parent)
        self.color = color
        # qss 用 kind 属性匹配,统一形状与内边距
        self.setProperty("kind", "colorBtn")
        self.setFixedHeight(28)
        self.clicked.connect(self.pick)
        self._refresh()

    def pick(self):
        chosen = QColorDialog.getColor(QColor(self.color), self, "选择颜色")
        if chosen.isValid():
            self.color = chosen.name()
            self._refresh()

    def _refresh(self):
        # 深色底用浅色字,保证色块上的文字可读;形状交给 qss
        text_color = "#ffffff" if QColor(self.color).lightnessF() < 0.5 else "#000000"
        self.setText(self.color)
        self.setStyleSheet(
            f"background: {self.color}; color: {text_color};"
            " border: 1px solid rgba(255, 255, 255, 140);"
        )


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
        self._memory_window = None
        self._anchors: dict[str, QWidget] = {}   # 导航名 -> 分区标题控件
        self._nav: dict[str, QPushButton] = {}   # 导航名 -> 左侧按钮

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
        # 左侧快捷导航:(按钮文字, 分区锚点标题)
        for name, anchor in [
            ("悬浮窗", "悬浮窗设置"),
            ("桌宠行为", "桌宠行为"),
            ("回复气泡", "回复气泡"),
            ("程序设置", "程序设置"),
            ("智能体", "智能体设置"),
            ("模型设置", "模型设置"),
        ]:
            button = QPushButton(name)
            button.setProperty("kind", "navBtn")
            button.setCheckable(True)
            button.clicked.connect(
                lambda _checked, a=anchor: self._goto_section(a)
            )
            tab.addWidget(button)
            self._nav[anchor] = button
        tab.addStretch()          # 按钮靠上排列
        top.addLayout(tab)

        self._scroll = QScrollArea()
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.viewport().setAutoFillBackground(False)
        top.addWidget(self._scroll, 1)
        # 手动滚动时导航高亮跟随当前分区
        self._scroll.verticalScrollBar().valueChanged.connect(
            self._sync_nav_with_scroll
        )

        self.close_btn = QPushButton("×")
        self.close_btn.setObjectName("closeBtn")
        self.close_btn.setFixedSize(24, 24)
        self.close_btn.clicked.connect(self.close)
        top.addWidget(self.close_btn, 0, Qt.AlignmentFlag.AlignTop)

        inner = QWidget()
        inner.setAutoFillBackground(False)
        layout = QVBoxLayout(inner)
        self._scroll.setWidget(inner)
        self._scroll.setWidgetResizable(True)

        # 悬浮窗设置
        self._section(layout, "悬浮窗设置")

        layout.addWidget(QLabel("助手名字："))
        self.name_line = QLineEdit(self.set.elf_name)
        layout.addWidget(self.name_line)

        layout.addWidget(QLabel("悬浮窗层级："))
        self.layer_combo = NoWheelComboBox()
        self.layer_combo.addItem("置顶", "top")
        self.layer_combo.addItem("置底", "bottom")
        self.layer_combo.addItem("正常", "normal")
        idx = self.layer_combo.findData(self.set.window_layer)
        self.layer_combo.setCurrentIndex(idx if idx >= 0 else 0)
        layout.addWidget(self.layer_combo)

        layout.addWidget(QLabel("窗口模式："))
        self.mode_combo = NoWheelComboBox()
        for text, value in [
            ("小：仅桌宠", "small"),
            ("中：悬停显示输入框", "medium"),
            ("大：输入框 + 回复气泡 + 自定义布局", "large"),
        ]:
            self.mode_combo.addItem(text, value)
        init_mode = self.set.window.get("mode") or Elf.infer_mode(
            int(self.set.window.get("size", 200))
        )
        idx = self.mode_combo.findData(init_mode)
        self.mode_combo.setCurrentIndex(idx if idx >= 0 else 1)
        layout.addWidget(self.mode_combo)

        layout.addWidget(QLabel("窗口宽度："))
        size_row = QHBoxLayout()
        self.size_slider = NoWheelSlider(Qt.Orientation.Horizontal)
        size_row.addWidget(self.size_slider)

        self.size_label = QLabel()
        size_row.addWidget(self.size_label)
        layout.addLayout(size_row)

        self.size_slider.valueChanged.connect(
            lambda value: self.size_label.setText(f"{value} px")
        )

        layout.addWidget(QLabel("大窗口页面布局："))
        self.layout_btn = QPushButton("编辑大窗口页面布局")
        self.layout_btn.clicked.connect(self.open_layout_editor)
        layout.addWidget(self.layout_btn)

        self.mode_combo.currentIndexChanged.connect(
            lambda: self._apply_mode(self.mode_combo.currentData(), user=True)
        )

        # 桌宠行为
        pet = self.set.pet if isinstance(self.set.pet, dict) else {}
        bubble = self.set.bubble if isinstance(self.set.bubble, dict) else {}

        self._section(layout, "桌宠行为")

        self.walk_check = QCheckBox("允许随机走动")
        self.walk_check.setChecked(bool(pet.get("walk_enabled", True)))
        layout.addWidget(self.walk_check)

        layout.addWidget(QLabel("走动速度（越大越快）："))
        speed_row = QHBoxLayout()
        self.speed_slider = NoWheelSlider(Qt.Orientation.Horizontal)
        self.speed_slider.setRange(1, 6)
        self.speed_slider.setValue(self._clamp(pet.get("walk_speed", 2), 1, 6))
        self.speed_label = QLabel(str(self.speed_slider.value()))
        speed_row.addWidget(self.speed_slider)
        speed_row.addWidget(self.speed_label)
        layout.addLayout(speed_row)
        self.speed_slider.valueChanged.connect(
            lambda v: self.speed_label.setText(str(v))
        )

        behavior = QGridLayout()
        behavior.addWidget(QLabel("状态切换间隔(秒)："), 0, 0)
        self.interval_spin = self._spin(pet.get("status_interval", 3), 1, 20)
        behavior.addWidget(self.interval_spin, 1, 0)
        behavior.addWidget(QLabel("待机权重："), 0, 1)
        self.idle_spin = self._spin(pet.get("idle_weight", 3), 0, 10)
        behavior.addWidget(self.idle_spin, 1, 1)
        behavior.addWidget(QLabel("睡觉权重："), 0, 2)
        self.sleep_spin = self._spin(pet.get("sleep_weight", 5), 0, 10)
        behavior.addWidget(self.sleep_spin, 1, 2)
        behavior.addWidget(QLabel("走动权重："), 0, 3)
        self.walk_spin = self._spin(pet.get("walk_weight", 2), 0, 10)
        behavior.addWidget(self.walk_spin, 1, 3)
        layout.addLayout(behavior)

        # 回复气泡外观
        self._section(layout, "回复气泡")

        bubble_grid = QGridLayout()
        bubble_grid.addWidget(QLabel("流式停留(秒)："), 0, 0)
        self.stream_hide_spin = self._spin(bubble.get("stream_hide_s", 10), 1, 300)
        bubble_grid.addWidget(self.stream_hide_spin, 1, 0)
        bubble_grid.addWidget(QLabel("普通停留(秒)："), 0, 1)
        self.reply_hide_spin = self._spin(bubble.get("reply_hide_s", 30), 1, 600)
        bubble_grid.addWidget(self.reply_hide_spin, 1, 1)
        bubble_grid.addWidget(QLabel("字号(0=默认)："), 0, 2)
        self.font_spin = self._spin(bubble.get("font_size", 0), 0, 40)
        bubble_grid.addWidget(self.font_spin, 1, 2)
        layout.addLayout(bubble_grid)

        alpha_row = QHBoxLayout()
        alpha_row.addWidget(QLabel("背景不透明度："))
        self.alpha_slider = NoWheelSlider(Qt.Orientation.Horizontal)
        self.alpha_slider.setRange(0, 255)
        self.alpha_slider.setValue(self._clamp(bubble.get("bg_alpha", 235), 0, 255))
        self.alpha_label = QLabel(str(self.alpha_slider.value()))
        alpha_row.addWidget(self.alpha_slider, 1)
        alpha_row.addWidget(self.alpha_label)
        layout.addLayout(alpha_row)
        self.alpha_slider.valueChanged.connect(
            lambda v: self.alpha_label.setText(str(v))
        )

        color_row = QHBoxLayout()
        color_row.addWidget(QLabel("背景色："))
        self.bg_btn = ColorButton(str(bubble.get("bg_color", "#1c1c2a")))
        color_row.addWidget(self.bg_btn)
        color_row.addWidget(QLabel("边框色："))
        self.border_btn = ColorButton(str(bubble.get("border_color", "#89b4fa")))
        color_row.addWidget(self.border_btn)
        layout.addLayout(color_row)

        # 程序设置
        self._section(layout, "程序设置")

        layout.addWidget(QLabel("文件保存位置："))
        self.path = QPushButton("点击选择文件夹")
        self.path.pressed.connect(self.choose_path)
        layout.addWidget(self.path)

        # 智能体设置
        self._section(layout, "智能体设置")

        self.memory_check = QCheckBox("允许智能体记住你的习惯、物品等个人信息")
        self.memory_check.setChecked(self.set.enable_user_memory)
        layout.addWidget(self.memory_check)

        self.stream_check = QCheckBox("使用流式输出(边生成边显示)")
        self.stream_check.setChecked(self.set.stream)
        layout.addWidget(self.stream_check)

        layout.addWidget(QLabel("思考等级："))
        self.effort_combo = NoWheelComboBox()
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

        # 对话行为与模型驻留
        chat = self.set.chat if isinstance(self.set.chat, dict) else {}
        chat_grid = QGridLayout()
        chat_grid.addWidget(QLabel("历史压缩触发(条)："), 0, 0)
        self.trigger_spin = self._spin(chat.get("summary_trigger", 20), 6, 200)
        chat_grid.addWidget(self.trigger_spin, 1, 0)
        chat_grid.addWidget(QLabel("压缩保留(条)："), 0, 1)
        self.keep_spin = self._spin(chat.get("history_keep", 6), 2, 100)
        chat_grid.addWidget(self.keep_spin, 1, 1)
        chat_grid.addWidget(QLabel("工具调用轮数："), 0, 2)
        self.rounds_spin = self._spin(chat.get("max_tool_rounds", 8), 1, 30)
        chat_grid.addWidget(self.rounds_spin, 1, 2)
        chat_grid.addWidget(QLabel("模型驻留时间："), 0, 3)
        self.keepalive_combo = NoWheelComboBox()
        for text, value in [
            ("默认(5分钟)", ""),
            ("用完立即卸载", "0"),
            ("30分钟", "30m"),
            ("1小时", "1h"),
            ("常驻内存", "-1"),
        ]:
            self.keepalive_combo.addItem(text, value)
        ka_idx = self.keepalive_combo.findData(str(chat.get("keep_alive", "") or ""))
        self.keepalive_combo.setCurrentIndex(ka_idx if ka_idx >= 0 else 0)
        chat_grid.addWidget(self.keepalive_combo, 1, 3)
        layout.addLayout(chat_grid)

        layout.addWidget(QLabel("长期记忆："))
        self.memory_btn = QPushButton("管理长期记忆（查看/删除）")
        self.memory_btn.clicked.connect(self.open_memory)
        layout.addWidget(self.memory_btn)

        layout.addWidget(QLabel("历史消息："))
        self.history_btn = QPushButton("查看历史消息")
        self.history_btn.clicked.connect(self.open_history)
        layout.addWidget(self.history_btn)

        # Agent 模型(导航锚点:模型设置)
        layout.addWidget(QLabel(""))
        model_head = QLabel("Agent模型：")
        layout.addWidget(model_head)
        self._anchors["模型设置"] = model_head
        self.agent_section = ModelSection(self.set.agent_model, with_cloud=True)
        layout.addWidget(self.agent_section)

        # RAG 模型(与 Agent 完全相同的设置结构)
        layout.addWidget(QLabel(""))
        layout.addWidget(QLabel("RAG模型："))
        self.rag_section = ModelSection(self.set.rag_model)
        layout.addWidget(self.rag_section)

        # 初始化滑块范围与默认宽度(先设范围再设值,避免被旧范围截断)
        low, high = Elf.MODE_RANGES[init_mode]
        self.size_slider.setRange(low, high)
        self.size_slider.setValue(int(self.set.window.get("size", 200)))
        self._apply_mode(init_mode)

        # 默认选中第一个导航项
        first = next(iter(self._nav.values()), None)
        if first is not None:
            first.setChecked(True)

        load_style(self)

    def _section(self, layout: QVBoxLayout, title: str) -> QLabel:
        """添加分区标题并注册为导航锚点。"""
        layout.addWidget(QLabel(""))
        label = QLabel(title)
        label.setProperty("kind", "sectionHead")
        layout.addWidget(label)
        layout.addWidget(QLabel(""))
        self._anchors[title] = label
        return label

    def _goto_section(self, anchor: str):
        """滚动到指定分区并把对应导航按钮置为选中。"""
        widget = self._anchors.get(anchor)
        if widget is None:
            return
        self._scroll.ensureWidgetVisible(widget, 0, 16)
        for name, button in self._nav.items():
            button.setChecked(name == anchor)

    def _sync_nav_with_scroll(self, _value: int = 0):
        """按滚动位置高亮导航:取已通过视口顶部的最后一个分区锚点。"""
        if not self._anchors:
            return
        viewport = self._scroll.viewport()
        threshold = viewport.rect().top() + 8
        current = None
        best_y = None
        for title, widget in self._anchors.items():
            if not widget.isVisible():
                continue
            y = widget.mapTo(viewport, QPoint(0, 0)).y()
            if y <= threshold and (best_y is None or y > best_y):
                best_y, current = y, title
        if current is None:
            # 还在最顶部,顶部之上没有已通过的锚点
            current = next(iter(self._anchors))
        for name, button in self._nav.items():
            button.setChecked(name == current)

    @staticmethod
    def _clamp(value, lo: int, hi: int) -> int:
        """任意配置值转整数并夹到 [lo, hi],非法值退回下界。"""
        try:
            return max(lo, min(hi, int(value)))
        except (TypeError, ValueError):
            return lo

    @staticmethod
    def _spin(value, lo: int, hi: int) -> NoWheelDoubleSpinBox:
        """创建无滚轮副作用的整数微调框。"""
        spin = NoWheelDoubleSpinBox()
        spin.setDecimals(0)
        spin.setRange(lo, hi)
        spin.setValue(SettingWindow._clamp(value, lo, hi))
        spin.setToolTip("点右侧按钮：上半加、下半减")
        return spin

    def _apply_mode(self, mode: str, user: bool = False):
        """按模式切换推荐宽度范围;用户切换导致超范围时跳到该模式默认宽度。"""
        low, high = Elf.MODE_RANGES[mode]
        value = self.size_slider.value()
        self.size_slider.setRange(low, high)
        if user and not low <= value <= high:
            value = Elf.MODE_DEFAULTS[mode]
        self.size_slider.setValue(min(max(value, low), high))
        self.size_label.setText(f"{self.size_slider.value()} px")
        self.layout_btn.setEnabled(mode == "large")
        self.layout_btn.setToolTip("" if mode == "large" else "仅大窗口模式可编辑页面布局")

    def save_settings(self):
        """把界面设置写回配置文件。"""
        self.set.elf_name = self.name_line.text().strip() or self.set.elf_name
        self.set.enable_user_memory = self.memory_check.isChecked()
        self.set.stream = self.stream_check.isChecked()
        self.set.window_layer = self.layer_combo.currentData()
        self.set.reasoning_effort = self.effort_combo.currentData()
        self.set.window["size"] = self.size_slider.value()
        self.set.window["mode"] = self.mode_combo.currentData()
        self.set.pet = {
            "walk_enabled": self.walk_check.isChecked(),
            "walk_speed": self.speed_slider.value(),
            "status_interval": int(self.interval_spin.value()),
            "idle_weight": int(self.idle_spin.value()),
            "sleep_weight": int(self.sleep_spin.value()),
            "walk_weight": int(self.walk_spin.value()),
        }
        self.set.bubble = {
            "stream_hide_s": int(self.stream_hide_spin.value()),
            "reply_hide_s": int(self.reply_hide_spin.value()),
            "font_size": int(self.font_spin.value()),
            "bg_color": self.bg_btn.color,
            "bg_alpha": self.alpha_slider.value(),
            "border_color": self.border_btn.color,
            "border_alpha": 200,
        }
        self.set.chat = {
            "summary_trigger": int(self.trigger_spin.value()),
            "history_keep": int(self.keep_spin.value()),
            "max_tool_rounds": int(self.rounds_spin.value()),
            "keep_alive": self.keepalive_combo.currentData() or "",
        }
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

    def open_memory(self):
        """打开长期记忆管理窗口。"""
        from UI.memory_view import MemoryWindow

        if self._memory_window is None:
            self._memory_window = MemoryWindow(self.set, self)
        self._memory_window.load()
        self._memory_window.move_center()
        self._memory_window.show()
        self._memory_window.raise_()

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
