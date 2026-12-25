import os
import shutil
import sys
from pathlib import Path

# 支持直接从 UI 目录运行:把包根(src/python)加入 sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from Modules.ManualError import ConfigError
from Modules.Stream import Config, Module
from Services.elf import Elf
from PySide6.QtCore import QPoint, QProcess, QThread, QTimer, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QWidget,
    QGridLayout,
    QHBoxLayout,
    QVBoxLayout,
    QPushButton,
    QLineEdit,
    QCheckBox,
    QRadioButton,
    QListWidget,
    QListWidgetItem,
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


def import_gguf(parent) -> str | None:
    """选择 GGUF 导入:≤500MB 复制到 data/models,大文件按绝对路径引用。

    返回 data/models 下的文件名,或绝对路径字符串;取消返回 None。
    """
    path, _ = QFileDialog.getOpenFileName(
        parent, "选择 GGUF 模型文件", "", "GGUF 文件 (*.gguf)")
    if not path:
        return None
    src = Path(path)
    models_dir = Path(Config().data_path) / "models"
    models_dir.mkdir(parents=True, exist_ok=True)
    if src.parent == models_dir:
        return src.name
    if src.stat().st_size > 500 * 1024 * 1024:
        # 超过 500MB 不复制,直接引用原路径,避免长时间卡顿
        QMessageBox.information(
            parent, "已引用原文件",
            f"文件较大,未复制。\n请保持该路径不变:\n{src}")
        return str(src)
    target = models_dir / src.name
    if not target.exists():
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            shutil.copy2(src, target)
        finally:
            QApplication.restoreOverrideCursor()
    return target.name


def _model_refs(name_or_path: str) -> list[str]:
    """返回引用该 GGUF 的配置环节名(data/models 文件名或绝对路径均可匹配)。"""
    c = Config()
    out = []
    stem = Path(name_or_path).name
    for label, mdl in (("主对话", c.agent_model),
                       ("摘要", c.summary_model),
                       ("嵌入", c.rag_model)):
        if not mdl or mdl.get("engine") != "llama":
            continue
        ref = mdl.get("name", "")
        if ref and (ref == name_or_path or Path(ref).name == stem):
            out.append(label)
    return out


class ColorButton(QPushButton):
    """颜色选择按钮:显示当前色块,点击弹出系统调色板。"""

    color_changed = Signal(str)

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
            self.color_changed.emit(self.color)

    def _refresh(self):
        # 深色底用浅色字,保证色块上的文字可读;形状交给 qss
        text_color = "#ffffff" if QColor(self.color).lightnessF() < 0.5 else "#000000"
        self.setText(self.color)
        self.setStyleSheet(
            f"background: {self.color}; color: {text_color};"
            " border: 1px solid rgba(255, 255, 255, 140);"
        )


class ListWorker(QThread):
    """后台执行扫描/解析任务,避免冻结设置界面。"""

    result = Signal(object)
    error = Signal(str)

    def __init__(self, fn, *args):
        super().__init__()
        self.fn = fn
        self.args = args

    def run(self):
        try:
            self.result.emit(self.fn(*self.args))
        except Exception as e:
            self.error.emit(str(e))


class ModelSection(QWidget):
    """模型设置区块:引擎三选一(Ollama 服务 / 内置 llama.cpp / 远程 API)。

    with_cloud=True 时,本地类引擎(ollama/内置)可勾选"配合云端模型"。
    内置引擎从 data/models 选 GGUF,支持导入用户自己的模型文件。
    """

    gguf_changed = Signal()

    def __init__(self, model: dict, with_cloud: bool = False,
                 allow_import: bool = True, parent=None):
        super().__init__(parent)

        self.with_cloud = with_cloud
        self.allow_import = allow_import
        cloud = model.get("cloud", {}) or {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        # 引擎选择(旧配置无 engine 字段时由 local/url 推导)
        engine = model.get("engine") or (
            "ollama" if model.get("local", model.get("url") == "local") else "remote")
        engine_row = QHBoxLayout()
        engine_row.addWidget(QLabel("推理引擎:"))
        self.rb_ollama = QRadioButton("Ollama 服务")
        self.rb_llama = QRadioButton("内置 llama.cpp")
        self.rb_remote = QRadioButton("远程 API")
        for rb, val in ((self.rb_ollama, "ollama"),
                        (self.rb_llama, "llama"),
                        (self.rb_remote, "remote")):
            rb.setProperty("engine", val)
            rb.toggled.connect(self._update)
            engine_row.addWidget(rb)
        engine_row.addStretch(1)
        layout.addLayout(engine_row)
        {"ollama": self.rb_ollama, "llama": self.rb_llama,
         "remote": self.rb_remote}.get(engine, self.rb_ollama).setChecked(True)

        self.tip = QLabel()
        self.tip.setWordWrap(True)
        self.tip.setStyleSheet("color: #a6adc8;")
        layout.addWidget(self.tip)

        # ollama/remote:模型名输入
        self.name_label = QLabel("模型名称：")
        layout.addWidget(self.name_label)
        self.name_line = QLineEdit(model.get("name", ""))
        layout.addWidget(self.name_line)

        # llama:GGUF 下拉 + 导入按钮
        self.gguf_label = QLabel("模型文件(data/models)：")
        layout.addWidget(self.gguf_label)
        gguf_row = QHBoxLayout()
        self.gguf_combo = NoWheelComboBox()
        gguf_row.addWidget(self.gguf_combo, 1)
        self.import_btn = QPushButton("导入 GGUF…")
        self.import_btn.clicked.connect(self._import_gguf)
        gguf_row.addWidget(self.import_btn)
        layout.addLayout(gguf_row)
        self._refresh_ggufs(model.get("name", ""))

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

        # 有值就显示(过滤旧版占位 local/ollama);保留值避免保存时覆盖
        url = model.get("url", "")
        key = model.get("api_key", "")
        if url and url != "local":
            self.url_line.setText(url)
        if key and key != "ollama":
            self.key_line.setText(key)

        self.cloud_check.toggled.connect(self._update_cloud)
        self._update(True)

    def _current_engine(self) -> str:
        for rb in (self.rb_ollama, self.rb_llama, self.rb_remote):
            if rb.isChecked():
                return rb.property("engine")
        return "ollama"

    def _models_dir(self) -> Path:
        return Path(Config().data_path) / "models"

    def _refresh_ggufs(self, select: str = ""):
        """列出 data/models 下的 GGUF(名称 + 体积);仅真实存在的绝对路径才补项。"""
        self.gguf_combo.clear()
        d = self._models_dir()
        files = sorted(d.glob("*.gguf")) if d.exists() else []
        for f in files:
            size = f.stat().st_size / 1e6
            self.gguf_combo.addItem(f"{f.name}  ({size:.0f} MB)", f.name)
        if select:
            idx = self.gguf_combo.findData(select)
            if idx < 0 and Path(select).is_absolute() and Path(select).exists():
                # 大文件按绝对路径引用的情形
                self.gguf_combo.addItem(Path(select).name, select)
                idx = self.gguf_combo.findData(select)
            if idx >= 0:
                self.gguf_combo.setCurrentIndex(idx)

    def _import_gguf(self):
        got = import_gguf(self)
        if got:
            self._refresh_ggufs(got)
            self.gguf_changed.emit()
            module.log_write(f"导入 GGUF: {got}")

    def _update(self, _checked: bool):
        if not hasattr(self, "name_label"):
            return  # 构造期间 radio 初始状态触发的信号
        engine = self._current_engine()
        is_remote = engine == "remote"
        is_llama = engine == "llama"
        for w in (self.name_label, self.name_line):
            w.setVisible(not is_llama)
        for w in (self.gguf_label, self.gguf_combo):
            w.setVisible(is_llama)
        self.import_btn.setVisible(is_llama and self.allow_import)
        for w in (self.url_label, self.url_line, self.key_label, self.key_line):
            w.setVisible(is_remote)
        self.tip.setText({
            "ollama": "Ollama 服务:模型名与 `ollama list` 一致,无需地址和 Key",
            "llama": "内置 llama.cpp:选择 data/models 下的 GGUF,或导入你自己的模型文件",
            "remote": "远程 API:请填写 OpenAI 兼容的 API 地址和 Key",
        }[engine])
        # 云端求助仅对本地类引擎有意义
        self.cloud_check.setVisible(self.with_cloud and not is_remote)
        self._update_cloud(self.cloud_check.isChecked())

    def _update_cloud(self, enabled: bool):
        visible = self.with_cloud and self._current_engine() != "remote" and enabled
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
        engine = self._current_engine()
        name = (self.gguf_combo.currentData() or "") if engine == "llama" \
            else self.name_line.text().strip()
        data = {
            "engine": engine,
            # local 字段保留兼容旧配置读取路径
            "local": engine != "remote",
            "url": self.url_line.text().strip(),
            "api_key": self.key_line.text().strip(),
            "name": name,
        }
        if self.with_cloud:
            data["cloud"] = {
                "enabled": self.cloud_check.isChecked(),
                "url": self.cloud_url_line.text().strip(),
                "api_key": self.cloud_key_line.text().strip(),
                "name": self.cloud_name_line.text().strip(),
            }
        return data


class GgufManagerPanel(QWidget):
    """内置 llama.cpp 引擎的模型文件管理:列表 / 导入 / 删除。

    被配置环节引用的模型禁止删除;运行中的引擎实例会先停止。
    """

    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(QLabel("内置引擎模型管理（data/models）："))
        self.listw = QListWidget()
        self.listw.setMaximumHeight(110)
        layout.addWidget(self.listw)
        row = QHBoxLayout()
        btn_import = QPushButton("导入 GGUF…")
        btn_import.clicked.connect(self._import)
        btn_delete = QPushButton("删除所选")
        btn_delete.clicked.connect(self._delete)
        btn_refresh = QPushButton("刷新")
        btn_refresh.clicked.connect(self.refresh)
        for b in (btn_import, btn_delete, btn_refresh):
            row.addWidget(b)
        row.addStretch(1)
        layout.addLayout(row)
        self.refresh()

    def refresh(self):
        self.listw.clear()
        d = Path(Config().data_path) / "models"
        files = sorted(d.glob("*.gguf")) if d.exists() else []
        shown = set()
        for f in files:
            shown.add(str(f))
            self.listw.addItem(self._row_label(f, str(f)))
        # 配置里按绝对路径引用的外部模型(不删原文件,仅提示)
        c = Config()
        for mdl in (c.agent_model, c.summary_model, c.rag_model):
            n = (mdl or {}).get("name", "")
            if (mdl or {}).get("engine") == "llama" and n not in shown \
                    and Path(n).is_absolute() and Path(n).exists():
                shown.add(n)
                self.listw.addItem(self._row_label(Path(n), n, external=True))
        if self.listw.count() == 0:
            it = QListWidgetItem("（暂无模型，点击“导入 GGUF…”添加）")
            it.setData(Qt.ItemDataRole.UserRole, "")
            self.listw.addItem(it)

    def _row_label(self, path: Path, key: str, external: bool = False) -> QListWidgetItem:
        try:
            size = path.stat().st_size / 1e6
        except OSError:
            size = 0.0
        used = _model_refs(key) or _model_refs(path.name)
        label = f"{path.name}  ({size:.0f} MB)"
        if used:
            label += f"  ← 使用中: {'/'.join(used)}"
        if external:
            label += "  [外部引用]"
        it = QListWidgetItem(label)
        it.setData(Qt.ItemDataRole.UserRole, key)
        return it

    def _import(self):
        got = import_gguf(self)
        if got:
            self.refresh()
            self.changed.emit()
            module.log_write(f"导入 GGUF: {got}")

    def _delete(self):
        it = self.listw.currentItem()
        if it is None or not it.data(Qt.ItemDataRole.UserRole):
            QMessageBox.information(self, "提示", "请先在列表中选择要删除的模型")
            return
        key = it.data(Qt.ItemDataRole.UserRole)
        path = Path(key)
        if "[外部引用]" in it.text():
            QMessageBox.information(
                self, "无法删除",
                "该模型在 data/models 之外，不会删除原文件。\n"
                "请先在上方设置里为对应环节换掉它。")
            return
        used = _model_refs(key) or _model_refs(path.name)
        if used:
            QMessageBox.warning(
                self, "无法删除",
                f"模型正被 {' / '.join(used)} 环节使用，请先切换后再删除。")
            return
        if not path.exists():
            self.refresh()
            return
        answer = QMessageBox.question(
            self, "确认删除",
            f"删除模型文件？\n{path}\n({path.stat().st_size/1e6:.0f} MB)")
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            from Services.llama_server import get_manager
            get_manager().stop_model(path)
            path.unlink()
        except OSError as e:
            QMessageBox.warning(self, "删除失败", str(e))
            return
        module.log_write(f"删除 GGUF: {path.name}")
        self.refresh()
        self.changed.emit()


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
        name_row = QHBoxLayout()
        self.name_line = QLineEdit(self.set.elf_name)
        name_row.addWidget(self.name_line, 1)
        self.name_auto_check = QCheckBox("使用默认名字")
        pet0 = self.set.pet if isinstance(self.set.pet, dict) else {}
        self.name_auto_check.setChecked(bool(pet0.get("auto_name", True)))
        self.name_auto_check.setToolTip("勾选后名字自动跟随皮肤角色;取消勾选可自定义")
        self.name_auto_check.toggled.connect(self._sync_name_field)
        name_row.addWidget(self.name_auto_check)
        layout.addLayout(name_row)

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
        self.layout_btn = QPushButton("页面布局与气泡设置")
        self.layout_btn.clicked.connect(self.open_layout_editor)
        layout.addWidget(self.layout_btn)

        self.mode_combo.currentIndexChanged.connect(
            lambda: self._apply_mode(self.mode_combo.currentData(), user=True)
        )

        # 桌宠行为
        pet = self.set.pet if isinstance(self.set.pet, dict) else {}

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
        behavior.addWidget(QLabel("走动权重："), 0, 2)
        self.walk_spin = self._spin(pet.get("walk_weight", 2), 0, 10)
        behavior.addWidget(self.walk_spin, 1, 2)
        behavior.addWidget(QLabel("无操作入睡(秒,0=不睡)："), 0, 3)
        self.sleep_spin = self._spin(pet.get("sleep_after_s", 300), 0, 86400)
        self.sleep_spin.setToolTip("拖动桌宠或对话会唤醒;鼠标悬停不算")
        behavior.addWidget(self.sleep_spin, 1, 3)
        layout.addLayout(behavior)

        # 皮肤选择:自动扫描 sprites 目录,丢新皮肤目录进去即可出现在这里
        from Services.skin import discover_skins

        self._skins = discover_skins(self.set.data_path)
        layout.addWidget(QLabel("桌宠皮肤："))
        skin_row = QHBoxLayout()
        self.skin_combo = NoWheelComboBox()
        for key, skin in self._skins.items():
            text = f"{skin.name} ({key})" if skin.name != key else key
            self.skin_combo.addItem(text, key)
        cur = pet.get("skin") or ""
        if cur not in self._skins:
            cur = "boc4" if "boc4" in self._skins else next(iter(self._skins), "")
        idx = self.skin_combo.findData(cur)
        self.skin_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self.skin_combo.currentIndexChanged.connect(self._update_skin_preview)
        self.skin_combo.currentIndexChanged.connect(self._sync_name_field)
        skin_row.addWidget(self.skin_combo, 1)
        self.skin_open_btn = QPushButton("打开皮肤目录")
        self.skin_open_btn.clicked.connect(self.open_sprite_dir)
        skin_row.addWidget(self.skin_open_btn)
        self.skin_remove_btn = QPushButton("移除当前皮肤")
        self.skin_remove_btn.setToolTip("删除该皮肤的帧文件目录(game_assets 中的源资产保留)")
        self.skin_remove_btn.clicked.connect(self.remove_current_skin)
        skin_row.addWidget(self.skin_remove_btn)
        layout.addLayout(skin_row)

        self.skin_preview = QLabel()
        self.skin_preview.setFixedSize(96, 96)
        self.skin_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.skin_preview, 0, Qt.AlignmentFlag.AlignHCenter)
        self._update_skin_preview()

        # 从游戏目录导入皮肤:扫描 → 选角色包 → 选皮肤 → 子进程渲染帧序列
        layout.addWidget(QLabel("从游戏导入："))
        imp_row = QHBoxLayout()
        self.game_dir_line = QLineEdit(str(pet.get("game_dir", "")))
        self.game_dir_line.setPlaceholderText("游戏安装目录,如 D:\\Program Files\\Arknights bilibili")
        imp_row.addWidget(self.game_dir_line, 1)
        self.game_browse_btn = QPushButton("浏览")
        self.game_browse_btn.clicked.connect(self._choose_game_dir)
        imp_row.addWidget(self.game_browse_btn)
        self.game_scan_btn = QPushButton("扫描")
        self.game_scan_btn.clicked.connect(self.scan_game)
        imp_row.addWidget(self.game_scan_btn)
        layout.addLayout(imp_row)

        self.char_combo = NoWheelComboBox()
        self.char_combo.setToolTip("游戏里已下载皮肤包的角色")
        self.char_combo.currentIndexChanged.connect(self._on_char_selected)
        layout.addWidget(self.char_combo)

        slot_row = QHBoxLayout()
        self.skin_slot_combo = NoWheelComboBox()
        self.skin_slot_combo.setToolTip("该角色包内的皮肤(局内动画骨骼)")
        slot_row.addWidget(self.skin_slot_combo, 1)
        self.skin_import_btn = QPushButton("导入并渲染")
        self.skin_import_btn.clicked.connect(self.import_skin)
        slot_row.addWidget(self.skin_import_btn)
        layout.addLayout(slot_row)

        self.skin_status = QLabel("")
        self.skin_status.setStyleSheet("color: #a6adc8;")
        layout.addWidget(self.skin_status)

        self._scan_worker = None
        self._parse_worker = None
        self._skinpacks = {}      # 包名 -> ab 路径
        self._group_cache = {}    # 当前包的皮肤资产
        self._proc = None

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
            ("45分钟", "45m"),
            ("1小时", "1h"),
            ("常驻内存", "-1s"),
        ]:
            self.keepalive_combo.addItem(text, value)
        ka_val = str(chat.get("keep_alive", "") or "")
        ka_idx = self.keepalive_combo.findData(ka_val)
        if ka_idx < 0 and ka_val:
            # 配置里的自定义值(如 "45m")追加为选项,避免保存时被重置
            self.keepalive_combo.addItem(f"自定义({ka_val})", ka_val)
            ka_idx = self.keepalive_combo.findData(ka_val)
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
        self.advanced_check = QCheckBox("高级模式(展开各环节使用的模型,可单独更换)")
        self.advanced_check.setChecked(bool(self.set.advanced_models))
        layout.addWidget(self.advanced_check)
        model_head = QLabel("主对话模型：")
        layout.addWidget(model_head)
        self._anchors["模型设置"] = model_head
        self.agent_section = ModelSection(self.set.agent_model, with_cloud=True)
        layout.addWidget(self.agent_section)

        # 历史摘要模型(仅高级模式展开)
        layout.addWidget(QLabel(""))
        self.summary_head = QLabel("历史摘要模型：")
        layout.addWidget(self.summary_head)
        self.summary_section = ModelSection(self.set.summary_model)
        self.summary_section.name_line.setPlaceholderText("留空则跟随主对话模型")
        layout.addWidget(self.summary_section)

        # RAG 模型(仅高级模式展开)
        layout.addWidget(QLabel(""))
        self.rag_head = QLabel("记忆嵌入模型：")
        layout.addWidget(self.rag_head)
        # 嵌入模型固定用内置 bge,不提供导入(统一走下方模型管理面板)
        self.rag_section = ModelSection(self.set.rag_model, allow_import=False)
        layout.addWidget(self.rag_section)

        # 内置引擎 GGUF 模型管理(独立区块,始终可见)
        layout.addWidget(QLabel(""))
        self.gguf_panel = GgufManagerPanel()
        self.gguf_panel.changed.connect(self._refresh_gguf_sections)
        layout.addWidget(self.gguf_panel)
        for sec in (self.agent_section, self.summary_section, self.rag_section):
            sec.gguf_changed.connect(self.gguf_panel.refresh)

        self.advanced_check.toggled.connect(self._apply_advanced_models)
        self._apply_advanced_models(self.advanced_check.isChecked())

        # 初始化滑块范围与默认宽度(先设范围再设值,避免被旧范围截断)
        low, high = Elf.MODE_RANGES[init_mode]
        self.size_slider.setRange(low, high)
        self.size_slider.setValue(int(self.set.window.get("size", 200)))
        self._apply_mode(init_mode)

        # 默认选中第一个导航项
        first = next(iter(self._nav.values()), None)
        if first is not None:
            first.setChecked(True)

        self._sync_name_field()
        load_style(self)

    def _refresh_gguf_sections(self):
        """模型文件增删后,同步各引擎区块的下拉列表(保留当前选择)。"""
        for sec in (self.agent_section, self.summary_section, self.rag_section):
            sec._refresh_ggufs(sec.gguf_combo.currentData() or sec.name_line.text().strip())

    def _sync_name_field(self, *_):
        """按"使用默认名字"勾选状态同步名字输入框与提示。"""
        auto = self.name_auto_check.isChecked()
        skin = self._skins.get(self.skin_combo.currentData()) if self._skins else None
        default = skin.char_name if skin else ""
        self.name_auto_check.setText("使用默认名字" + (f"（{default}）" if default else ""))
        if auto:
            self.name_line.setEnabled(False)
            self.name_line.setPlaceholderText(default or "该皮肤没有角色名信息")
            if default:
                self.name_line.setText(default)
        else:
            self.name_line.setEnabled(True)
            self.name_line.setPlaceholderText("")

    def _update_skin_preview(self):
        """显示当前皮肤待机序列第一帧的缩略图。"""
        skin = self._skins.get(self.skin_combo.currentData())
        frames = skin.frames("idle") if skin else []
        pix = QPixmap(str(frames[0])) if frames else QPixmap()
        if pix.isNull():
            self.skin_preview.setText("无预览")
            return
        self.skin_preview.setPixmap(
            pix.scaled(
                96, 96,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )

    def open_sprite_dir(self):
        """在资源管理器中打开皮肤目录,方便投放新皮肤。"""
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        path = os.path.join(self.set.data_path, "sprites")
        os.makedirs(path, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    # ---------------- 从游戏导入皮肤 ----------------
    def remove_current_skin(self):
        """移除下拉框选中的皮肤:删除其 idle/walk 帧目录,保留 game_assets 源资产。"""
        import shutil
        from pathlib import Path

        from Services.skin import discover_skins

        key = self.skin_combo.currentData()
        skin = self._skins.get(key)
        if skin is None:
            return
        if len(self._skins) <= 1:
            self.skin_status.setText("至少需要保留一套皮肤,不能移除")
            return
        dirs = sorted(set(skin.dirs.values()))
        names = "\n".join(str(d) for d in dirs)
        answer = QMessageBox.question(
            self, "移除皮肤",
            f"将删除皮肤 [{skin.name}] 的 {len(dirs)} 个帧目录:\n{names}\n\n"
            "(game_assets 中提取的骨骼与贴图会保留,可随时重新渲染)\n确认移除?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        for d in dirs:
            shutil.rmtree(d, ignore_errors=True)
        # 正在使用的皮肤被移除时,把下拉框同步到回退皮肤(boc4/首个可用)
        self._refresh_skin_combo()
        current = str(self.set.pet.get("skin") or "") if isinstance(self.set.pet, dict) else ""
        if current == key:
            fallback = "boc4" if "boc4" in self._skins else next(iter(self._skins), "")
            idx = self.skin_combo.findData(fallback)
            if idx >= 0:
                self.skin_combo.setCurrentIndex(idx)
        self.save_settings()
        self.skin_status.setText(f"已移除皮肤 {key}")
        module.log_write(f"移除皮肤 {key}")

    def _choose_game_dir(self):
        d = QFileDialog.getExistingDirectory(self, "选择游戏目录", self.game_dir_line.text() or "./")
        if d:
            self.game_dir_line.setText(d)

    def scan_game(self):
        """后台扫描游戏目录下的 skinpack 角色包。"""
        d = self.game_dir_line.text().strip()
        if not d or not os.path.isdir(d):
            self.skin_status.setText("目录不存在,请先填写游戏安装目录")
            return
        try:
            from Services.ark_bundle import find_skinpack_files
        except ImportError as e:
            self.skin_status.setText(f"缺少依赖: {e}")
            return
        self.game_scan_btn.setEnabled(False)
        self.skin_status.setText("正在扫描游戏目录…")
        self._stop_worker("_scan_worker")
        self._scan_worker = ListWorker(find_skinpack_files, d)
        self._scan_worker.result.connect(self._on_scan_done)
        self._scan_worker.error.connect(self._on_scan_error)
        self._scan_worker.start()

    def _on_scan_error(self, msg):
        self.game_scan_btn.setEnabled(True)
        self.skin_status.setText(f"扫描失败: {msg}")

    def _on_scan_done(self, paths):
        self.game_scan_btn.setEnabled(True)
        from pathlib import Path

        from Services.skin import _load_char_names

        names = _load_char_names(self.set.data_path)
        self._skinpacks = {Path(p).stem: str(p) for p in paths}
        self.char_combo.blockSignals(True)
        self.char_combo.clear()
        for stem in sorted(self._skinpacks):
            cn = names.get(stem, "")
            self.char_combo.addItem(f"{cn} ({stem})" if cn else stem, stem)
        self.char_combo.blockSignals(False)
        self.char_combo.setEnabled(self.char_combo.count() > 0)
        self.skin_status.setText(f"找到 {len(paths)} 个角色皮肤包")
        if self.char_combo.count():
            self._on_char_selected(0)

    def _stop_worker(self, attr):
        """停掉并回收仍在运行的后台线程,防止 QThread 运行中被析构。"""
        worker = getattr(self, attr, None)
        if worker is not None:
            if worker.isRunning():
                worker.requestInterruption()
                worker.quit()
                worker.wait(3000)
            worker.deleteLater()
        setattr(self, attr, None)

    def _on_char_selected(self, _idx):
        """选中角色包后,后台解析包内皮肤。"""
        self.skin_slot_combo.clear()
        self._group_cache = {}
        self._stop_worker("_parse_worker")
        stem = self.char_combo.currentData()
        if not stem or stem not in self._skinpacks:
            return
        try:
            from Services.ark_bundle import extract_spine_groups
        except ImportError as e:
            self.skin_status.setText(f"缺少依赖: {e}")
            return
        self.skin_status.setText("解析皮肤包…")
        self._parse_worker = ListWorker(extract_spine_groups, self._skinpacks[stem])
        self._parse_worker.result.connect(self._on_group_parsed)
        self._parse_worker.error.connect(lambda m: self.skin_status.setText(f"解析失败: {m}"))
        self._parse_worker.start()

    def _on_group_parsed(self, groups):
        self._group_cache = groups
        self.skin_slot_combo.clear()
        # 槽位后缀 → 皮肤代号;角色名由当前选中的角色包决定
        char_stem = self.char_combo.currentData() or ""
        cn = self.char_combo.currentText().split(" (")[0] if char_stem else ""
        # 同一皮肤有 build_(全尺寸)与小图版,优先列 build_ 版避免重复
        stems = list(groups)
        builds = [s for s in stems if s.startswith("build_")]
        for stem in (builds or stems):
            slot = stem.split("_")[-1] if "_" in stem else stem
            label = f"{cn} · {slot}" if cn and not cn.startswith("char_") else slot
            self.skin_slot_combo.addItem(label, stem)
        self.skin_status.setText(f"{char_stem}: {len(builds or stems)} 套皮肤")

    def import_skin(self):
        """把选中皮肤写出资源文件,并启动子进程渲染 idle/walk 帧序列。"""
        from pathlib import Path

        stem = self.skin_slot_combo.currentData()
        if not stem or stem not in self._group_cache:
            self.skin_status.setText("请先选择要导入的皮肤")
            return
        group = self._group_cache[stem]
        import re

        m = re.search(r"(char_\d+_[0-9a-zA-Z]+?)_", stem)
        char_id = m.group(1) if m else stem

        from Services.ark_bundle import skin_key_from_name

        key = skin_key_from_name(stem) or "custom"
        base = Path(self.set.data_path)
        while (base / "sprites" / f"pet_idle_{key}").exists():
            key += "x"

        assets_dir = base / "game_assets" / char_id / "skins"
        assets_dir.mkdir(parents=True, exist_ok=True)
        prefix = assets_dir / stem
        try:
            prefix.with_suffix(".skel").write_bytes(group["skel"])
            prefix.with_suffix(".atlas").write_text(group["atlas"], encoding="utf-8")
            for page_name, png in group["pages"].items():
                (assets_dir / page_name).write_bytes(png)
        except OSError as e:
            self.skin_status.setText(f"写出资源失败: {e}")
            return

        root = Path(__file__).resolve().parents[3]
        cn = self.char_combo.currentText().split(" (")[0]
        slot = stem.split("_")[-1] if "_" in stem else stem
        skin_label = (f"{cn} {slot}" if cn and not cn.startswith("char_") else stem).strip()
        common = [
            "--render-child", str(prefix), "--auto", "--key", key,
            "--roles", "idle,walk,default,sleep",
            "--skin", skin_label, "--char", char_id,
        ]
        if getattr(sys, "frozen", False):
            prog, args = sys.executable, common
        else:
            prog, args = sys.executable, [str(root / "run.py")] + common

        self._proc = QProcess(self)
        self._proc.setProgram(prog)
        self._proc.setArguments(args)
        self._proc.setWorkingDirectory(str(root))
        self._proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self._proc.readyReadStandardOutput.connect(self._on_render_out)
        self._proc.finished.connect(self._on_render_done)
        self.skin_import_btn.setEnabled(False)
        self.game_scan_btn.setEnabled(False)
        self.skin_status.setText("启动渲染进程…")
        self._proc.start(QProcess.OpenMode.WriteOnly)

    def _on_render_out(self):
        if self._proc is None:
            return
        text = bytes(self._proc.readAllStandardOutput()).decode("utf-8", "replace")
        for ln in text.splitlines():
            ln = ln.strip()
            if ln.startswith("PROGRESS "):
                self.skin_status.setText("渲染中 " + ln[len("PROGRESS "):])
            elif ln.startswith("RENDER "):
                self.skin_status.setText("渲染中 " + ln[len("RENDER "):])
            elif ln.startswith("DONE "):
                self.skin_status.setText("完成 " + ln[len("DONE "):])

    def _on_render_done(self, code, _status):
        self.skin_import_btn.setEnabled(True)
        self.game_scan_btn.setEnabled(True)
        if code == 0:
            self.skin_status.setText("导入完成,已加入皮肤列表")
            self._refresh_skin_combo()
        else:
            self.skin_status.setText(f"渲染进程退出,代码 {code}(详见 temp_skeltmp)")

    def _refresh_skin_combo(self):
        """重扫 sprites 目录并刷新皮肤下拉框,保留当前选择。"""
        from Services.skin import discover_skins

        self._skins = discover_skins(self.set.data_path)
        cur = self.skin_combo.currentData()
        self.skin_combo.blockSignals(True)
        self.skin_combo.clear()
        for key, skin in self._skins.items():
            text = f"{skin.name} ({key})" if skin.name != key else key
            self.skin_combo.addItem(text, key)
        idx = self.skin_combo.findData(cur)
        self.skin_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self.skin_combo.blockSignals(False)
        self._update_skin_preview()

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

    def _apply_advanced_models(self, on: bool):
        """高级模式开关:展开/收起历史摘要与记忆嵌入模型区块。"""
        for w in (self.summary_head, self.summary_section,
                  self.rag_head, self.rag_section):
            w.setVisible(on)

    def save_settings(self):
        """把界面设置写回配置文件。"""
        auto_name = self.name_auto_check.isChecked()
        if auto_name:
            skin = self._skins.get(self.skin_combo.currentData()) if self._skins else None
            if skin and skin.char_name:
                self.set.elf_name = skin.char_name
        else:
            self.set.elf_name = self.name_line.text().strip() or self.set.elf_name
        self.set.enable_user_memory = self.memory_check.isChecked()
        self.set.stream = self.stream_check.isChecked()
        self.set.window_layer = self.layer_combo.currentData()
        self.set.reasoning_effort = self.effort_combo.currentData()
        # 防御:滑块值异常(0/未初始化)时保留原尺寸,避免窗口塌缩
        size = int(self.size_slider.value())
        if size <= 0:
            size = int(self.set.window.get("size") or 420)
        self.set.window["size"] = size
        self.set.window["mode"] = self.mode_combo.currentData()
        self.set.pet = {
            "walk_enabled": self.walk_check.isChecked(),
            "walk_speed": self.speed_slider.value(),
            "status_interval": int(self.interval_spin.value()),
            "idle_weight": int(self.idle_spin.value()),
            "walk_weight": int(self.walk_spin.value()),
            "sleep_after_s": int(self.sleep_spin.value()),
            "auto_name": self.name_auto_check.isChecked(),
            "game_dir": self.game_dir_line.text().strip(),
        }
        if self._skins:
            self.set.pet["skin"] = self.skin_combo.currentData()
        self.set.chat = {
            "summary_trigger": int(self.trigger_spin.value()),
            "history_keep": int(self.keep_spin.value()),
            "max_tool_rounds": int(self.rounds_spin.value()),
            "keep_alive": self.keepalive_combo.currentData() or "",
            "request_timeout": self.set.chat.get("request_timeout", 180),
            "stream_hide_s": self.set.chat.get("stream_hide_s", 10),
            "reply_hide_s": self.set.chat.get("reply_hide_s", 30),
        }
        self.set.advanced_models = self.advanced_check.isChecked()
        self.set.agent_model = self.agent_section.value()
        self.set.summary_model = self.summary_section.value()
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
        """打开独立的页面布局与气泡设置窗口。"""
        from UI.layout_editor import LayoutEditor

        # 编辑器参考尺寸始终用当前生效的窗口大小(与实际窗口比例一致),
        # 未保存的宽度滑块改动在保存后才会反映到画布
        if self._layout_editor is None:
            self._layout_editor = LayoutEditor(self.set, self)
            self._layout_editor.saved.connect(self.saved.emit)
        self._layout_editor.refresh_reference()
        self._layout_editor.move_center()
        self._layout_editor.show()
        self._layout_editor.raise_()

    def closeEvent(self, event):
        """退出时停掉后台任务并自动保存设置。"""
        for worker in (getattr(self, "_scan_worker", None), getattr(self, "_parse_worker", None)):
            if worker is not None and worker.isRunning():
                worker.requestInterruption()
                worker.quit()
                worker.wait(3000)
        proc = getattr(self, "_proc", None)
        if proc is not None and proc.state() != QProcess.ProcessState.NotRunning:
            proc.kill()
            proc.waitForFinished(3000)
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
