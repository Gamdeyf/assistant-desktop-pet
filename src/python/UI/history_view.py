"""历史消息查看窗口:读取 data/history.json 并展示摘要与最近对话。"""
import json
import os
import sys

# 支持直接从 UI 目录运行:把包根(src/python)加入 sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import Qt
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from Modules.Stream import Config
from UI.style import load_style


class HistoryWindow(QWidget):
    """独立的对话历史查看窗口。"""

    HISTORY_FILE = "history.json"

    def __init__(self, config: Config | None = None, parent=None):
        super().__init__(parent)
        self.set = config or Config()
        self.setObjectName("historyWindow")
        self.setWindowTitle("历史消息")
        self.setWindowFlags(
            Qt.WindowType.Window | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.resize(680, 560)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        self.tip = QLabel()
        self.tip.setStyleSheet("color: #888888;")
        layout.addWidget(self.tip)

        self.text = QTextEdit()
        self.text.setReadOnly(True)
        layout.addWidget(self.text, 1)

        buttons = QHBoxLayout()
        refresh_btn = QPushButton("刷新")
        refresh_btn.clicked.connect(self.load)
        buttons.addWidget(refresh_btn)
        buttons.addStretch(1)
        close_btn = QPushButton("关闭")
        close_btn.clicked.connect(self.close)
        buttons.addWidget(close_btn)
        layout.addLayout(buttons)

        load_style(self)
        self.load()

    def _history_path(self) -> str:
        return os.path.join(self.set.data_path, self.HISTORY_FILE)

    def load(self):
        """重新读取历史文件并刷新界面。"""
        path = self._history_path()
        if not os.path.exists(path):
            self.tip.setText("暂无历史文件")
            self.text.setPlainText("暂无历史消息")
            return

        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, json.JSONDecodeError) as e:
            self.tip.setText("读取失败")
            self.text.setPlainText(f"读取历史失败: {e}")
            return

        summary = (data.get("summary") or "").strip()
        history = data.get("history") or []
        name = self.set.elf_name or "助手"

        lines = []
        if summary:
            lines.append("【历史摘要】")
            lines.append(summary)
            lines.append("")

        visible = 0
        if history:
            lines.append("【最近对话】")
            for msg in history:
                content = (msg.get("content") or "").strip()
                if not content:
                    continue
                who = "你" if msg.get("role") == "user" else name
                lines.append(f"{who}: {content}")
                lines.append("")
                visible += 1

        if not lines:
            lines.append("暂无历史消息")

        self.tip.setText(f"共 {visible} 条消息  ·  {path}")
        self.text.setPlainText("\n".join(lines).rstrip())
        self.text.moveCursor(QTextCursor.MoveOperation.End)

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
    window = HistoryWindow()
    window.move_center()
    window.show()
    sys.exit(app.exec())
