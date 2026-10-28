"""QSS 样式加载"""
from pathlib import Path

_QSS_PATH = Path(__file__).with_name("style.qss")


def load_style(widget):
    """把统一样式应用到 widget 及其子控件。"""
    if _QSS_PATH.exists():
        widget.setStyleSheet(_QSS_PATH.read_text(encoding="utf-8"))
