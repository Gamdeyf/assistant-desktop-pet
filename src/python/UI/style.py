"""QSS 样式加载"""
from pathlib import Path

from Modules.Stream import Module

module = Module("Style")
_QSS_PATH = Path(__file__).with_name("style.qss")


def load_style(widget):
    """把统一样式应用到 widget 及其子控件。"""
    if _QSS_PATH.exists():
        widget.setStyleSheet(_QSS_PATH.read_text(encoding="utf-8"))
        module.log_write(f"应用样式 {type(widget).__name__}")
    else:
        module.log_write(f"样式文件不存在: {_QSS_PATH}")
