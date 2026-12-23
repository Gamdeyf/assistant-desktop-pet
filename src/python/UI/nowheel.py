"""滚轮友好控件:鼠标滚轮只滚动页面,不会误改下拉框/滑块/数值框的值。

Qt 默认行为:滑块悬停滚轮直接调值;下拉框和数值框的焦点策略含
WheelFocus,滚路过会先聚焦再改值,设置页滚动时极易误触。
"""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QDoubleSpinBox, QSlider


class _NoWheelMixin:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # 去掉滚轮聚焦,滚过控件不会把它抢成焦点
        self.setFocusPolicy(self.focusPolicy() & ~Qt.FocusPolicy.WheelFocus)

    def wheelEvent(self, event):
        # ignore 后事件向父级传播,滚动区继续正常滚动
        event.ignore()


class NoWheelComboBox(_NoWheelMixin, QComboBox):
    pass


class NoWheelSlider(_NoWheelMixin, QSlider):
    pass


class NoWheelDoubleSpinBox(_NoWheelMixin, QDoubleSpinBox):
    pass
