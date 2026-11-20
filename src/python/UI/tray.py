"""系统托盘:显示/隐藏桌宠、退出"""
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from Modules.Stream import Module

module = Module("Tray")


class TrayManager:
    """桌宠的系统托盘控制器。"""

    def __init__(self, window):
        self.window = window
        self.settings_window = None

        self.tray = QSystemTrayIcon(self._make_icon(window), window)
        elf = getattr(window, "elf", None)
        self.tray.setToolTip(elf.name if elf else "桌宠")

        menu = QMenu()
        menu.setStyleSheet(
            "QMenu { background-color: #2b2b3b; color: #e6e6e6; border: 1px solid #444; }"
            "QMenu::item { padding: 6px 24px; }"
            "QMenu::item:selected { background-color: #1976d2; }"
            "QMenu::separator { height: 1px; background: #444; margin: 4px 8px; }"
        )
        toggle_action = menu.addAction("显示 / 隐藏")
        toggle_action.triggered.connect(self.toggle)

        settings_action = menu.addAction("设置")
        settings_action.triggered.connect(self.open_settings)

        menu.addSeparator()
        quit_action = menu.addAction("退出")
        quit_action.triggered.connect(QApplication.quit)
        self.tray.setContextMenu(menu)

        self.tray.activated.connect(self._on_activated)
        self.tray.show()
        module.log_write("系统托盘已创建")

    @staticmethod
    def _make_icon(window=None) -> QIcon:
        """优先使用 data/ICO.png，缺失时回退到代码绘制的托盘图标。"""
        if window is not None:
            icon_path = Path(window.config.data_path) / "ICO.png"
            if icon_path.exists():
                return QIcon(str(icon_path))

        pix = QPixmap(32, 32)
        pix.fill(Qt.GlobalColor.transparent)

        painter = QPainter(pix)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(QColor(255, 150, 150))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(4, 4, 24, 24)
        painter.end()
        return QIcon(pix)

    def _on_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.toggle()

    def toggle(self):
        """在显示和隐藏之间切换。"""
        if self.window.isVisible():
            self.window.hide()
        else:
            self.window.show()
            self.window.raise_()

    def open_settings(self):
        """打开设置窗口;已打开则提到前面。"""
        from UI.setting import open_settings

        if self.settings_window is not None and self.settings_window.isVisible():
            self.settings_window.raise_()
            return

        self.settings_window = open_settings()
        self.settings_window.saved.connect(self._apply_settings)

    def _apply_settings(self):
        """设置保存后刷新 Elf、Agent 和桌宠界面。"""
        window = self.window
        window.elf.reload_config()

        agent = getattr(window, "agent", None)
        if agent is not None:
            agent.reload_config()

        window.refresh()
