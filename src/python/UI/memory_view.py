"""长期记忆管理窗口:查看/删除向量库里的用户画像与 agent 经验。"""
import os
import sys

# 支持直接从 UI 目录运行:把包根(src/python)加入 sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from Modules.ManualError import AssistantError
from Modules.Stream import Config, Module
from Services.rag import VectorStore
from UI.nowheel import NoWheelComboBox
from UI.style import load_style

module = Module("MemoryView")

SCOPE_LABELS = {"user": "用户画像", "agent": "agent 经验"}


class MemoryWindow(QWidget):
    """记忆管理窗口,按 scope 列出记忆并支持删除。"""

    def __init__(self, config: Config | None = None, parent=None):
        super().__init__(parent)
        self.set = config or Config()
        self.setObjectName("memoryWindow")
        self.setWindowTitle("长期记忆管理")
        self.setWindowFlags(
            Qt.WindowType.Window | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.resize(720, 520)
        self._items: list[tuple[int, str, str]] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        top = QHBoxLayout()
        top.addWidget(QLabel("范围："))
        self.scope_combo = NoWheelComboBox()
        self.scope_combo.addItem("全部", "")
        for label, value in SCOPE_LABELS.items():
            self.scope_combo.addItem(label, value)
        self.scope_combo.currentIndexChanged.connect(self.load)
        top.addWidget(self.scope_combo)
        top.addStretch(1)
        self.tip = QLabel()
        self.tip.setStyleSheet("color: #a6adc8;")
        top.addWidget(self.tip)
        layout.addLayout(top)

        body = QHBoxLayout()
        self.list = QListWidget()
        self.list.currentItemChanged.connect(self._on_select)
        body.addWidget(self.list, 1)

        self.detail = QTextEdit()
        self.detail.setReadOnly(True)
        body.addWidget(self.detail, 2)
        layout.addLayout(body, 1)

        buttons = QHBoxLayout()
        delete_btn = QPushButton("删除选中")
        delete_btn.clicked.connect(self.delete_selected)
        buttons.addWidget(delete_btn)
        clear_btn = QPushButton("清空当前范围")
        clear_btn.clicked.connect(self.clear_scope)
        buttons.addWidget(clear_btn)
        buttons.addStretch(1)
        refresh_btn = QPushButton("刷新")
        refresh_btn.clicked.connect(self.load)
        buttons.addWidget(refresh_btn)
        close_btn = QPushButton("关闭")
        close_btn.clicked.connect(self.close)
        buttons.addWidget(close_btn)
        layout.addLayout(buttons)

        load_style(self)
        self.load()

    def _store(self) -> VectorStore:
        return VectorStore(model=self.set.rag_model["name"])

    def load(self):
        """重新读取向量库并刷新列表。"""
        try:
            self._items = self._store().all_items()
        except AssistantError as e:
            self.tip.setText("读取失败")
            module.log_write(f"读取记忆失败[{e.ERROR_CODE}]: {e}")
            return

        scope = self.scope_combo.currentData()
        shown = [x for x in self._items if not scope or x[1] == scope]
        self.list.clear()
        for memory_id, item_scope, text in shown:
            label = SCOPE_LABELS.get(item_scope, item_scope)
            preview = text.replace("\n", " ")
            if len(preview) > 48:
                preview = preview[:48] + "…"
            QListWidgetItem(f"[{label}] {preview}", self.list)
        self.tip.setText(f"共 {len(shown)} 条")
        self.detail.setPlainText("")

    def _current(self) -> tuple[int, str, str] | None:
        row = self.list.currentRow()
        if row < 0:
            return None
        scope = self.scope_combo.currentData()
        shown = [x for x in self._items if not scope or x[1] == scope]
        if row >= len(shown):
            return None
        return shown[row]

    def _on_select(self, item, _prev):
        entry = self._current()
        self.detail.setPlainText(entry[2] if entry else "")

    def delete_selected(self):
        """删除选中的一条记忆。"""
        entry = self._current()
        if entry is None:
            return
        try:
            self._store().delete(entry[0])
        except AssistantError as e:
            self.tip.setText(f"删除失败: {e}")
            return
        self.load()

    def clear_scope(self):
        """清空当前筛选范围的记忆;筛选为全部时需要连点两次防误触。"""
        scope = self.scope_combo.currentData()
        if not scope:
            self.tip.setText("请先选择具体范围再清空,防误触")
            return
        try:
            count = self._store().delete_scope(scope)
        except AssistantError as e:
            self.tip.setText(f"清空失败: {e}")
            return
        module.log_write(f"界面清空记忆 scope={scope} count={count}")
        self.load()

    def move_center(self):
        screen = QApplication.primaryScreen().geometry()
        size = self.geometry()
        self.move(
            int((screen.width() - size.width()) / 2),
            int((screen.height() - size.height()) / 2),
        )


if __name__ == "__main__":
    Config().load()
    app = QApplication(sys.argv)
    window = MemoryWindow()
    window.move_center()
    window.show()
    sys.exit(app.exec())
