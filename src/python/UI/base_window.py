from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QWidget,
)

from Modules.Stream import Module

module = Module("BaseWindow")


class DraggableWindow(QWidget):
    """只提供无边框窗口的拖动能力,窗口标志、布局、样式全部由子类决定。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._drag_pos = None
        module.log_write(f"创建窗口 {type(self).__name__}")

        # 无边框 + 置顶 + 工具窗口(不占任务栏)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        # 背景透明,才能做出圆角与阴影
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        # Tool 窗口默认关闭不退出,显式打开
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, True)
        self.resize(800, 600)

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

    def mouseReleaseEvent(self, event):
        self._drag_pos = None
        super().mouseReleaseEvent(event)
