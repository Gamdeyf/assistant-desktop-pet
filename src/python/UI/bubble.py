"""漫画式对话泡:椭圆/尖角/思想三种形态,尖尾指向桌宠。"""
import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QFrame, QTextEdit, QWidget

from Modules.Stream import Config


class SpeechBubble(QWidget):
    """漫画式椭圆气泡:半透明背景 + 指向人物的尖角。"""

    _INSET = 10.0       # 椭圆到控件边缘的留白,给尖角留空间
    _TAIL_HALF = 8.0    # 尖角根部相对椭圆的半角(度)
    _TAIL_LEN = 16.0    # 尖角伸出长度

    def __init__(self, parent=None):
        super().__init__(parent)
        self._target = QPointF()
        self._style = "oval"
        self._scale = 1.0       # 预览缩放因子(布局编辑器画布用,真实窗口恒为1)
        self._fill = QColor(28, 28, 42, 235)
        self._border = QColor(137, 180, 250, 200)

        self.edit = QTextEdit(self)
        self.edit.setObjectName("speechText")
        self.edit.setReadOnly(True)
        self.edit.setFrameShape(QFrame.Shape.NoFrame)
        self.edit.viewport().setAutoFillBackground(False)

        self.apply_config()

    def set_scale(self, scale: float):
        """设置预览缩放因子,与真实窗口效果保持一致(仅布局画布调用)。"""
        scale = max(0.1, min(1.0, float(scale)))
        if abs(scale - self._scale) < 0.01:
            return
        self._scale = scale
        self.apply_config()

    def apply_config(self):
        """从配置读取气泡样式、颜色、透明度与字号并应用。"""
        bubble = Config().bubble
        self._style = str(bubble.get("style") or "oval")
        fill = QColor(bubble.get("bg_color", "#1c1c2a"))
        fill.setAlpha(min(255, max(0, int(bubble.get("bg_alpha", 235)))))
        border = QColor(bubble.get("border_color", "#89b4fa"))
        border.setAlpha(min(255, max(0, int(bubble.get("border_alpha", 200)))))
        self._fill, self._border = fill, border

        css = ("QTextEdit#speechText { background: transparent; border: none;"
               " color: #e6e6e6; padding: 4px 8px;")
        try:
            font_size = int(bubble.get("font_size", 0) or 0)
        except (TypeError, ValueError):
            font_size = 0
        if font_size > 0:
            css += f" font-size: {max(6, int(font_size * self._scale))}px;"
        self.edit.setStyleSheet(css + " }")
        self.update()

    # 供 FloatingWindow 逐字写入 / 读取
    def append(self, text: str):
        self.edit.append(text)

    def toPlainText(self) -> str:
        return self.edit.toPlainText()

    def textCursor(self):
        return self.edit.textCursor()

    def setTextCursor(self, cursor):
        self.edit.setTextCursor(cursor)

    def ensureCursorVisible(self):
        self.edit.ensureCursorVisible()

    def clear(self):
        self.edit.clear()

    def set_target(self, point):
        """设置尖角指向的位置(气泡内部坐标)。"""
        if isinstance(point, (tuple, list)):
            point = QPointF(float(point[0]), float(point[1]))
        else:
            point = QPointF(point)
        self._target = point
        self.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._layout_edit()

    def visual_rect(self) -> QRectF:
        """气泡视觉主体(椭圆本体)相对控件的矩形,供编辑器画框对齐。"""
        return self._body_rect()

    def _body_rect(self) -> QRectF:
        m = self._INSET * self._scale
        r = QRectF(self.rect()).adjusted(m, m, -m, -m)
        if r.width() <= 8 or r.height() <= 8:
            return r
        style = getattr(self, "_style", "oval")
        if style == "thought":
            # 圆链约占短边一半多,先把本体缩小给它腾空间
            f = 0.62
            rw, rh = r.width() * f, r.height() * f
            r = QRectF(r.center().x() - rw / 2, r.center().y() - rh / 2, rw, rh)
        # 把本体沿尾巴反方向平移:对侧贴住控件边缘,尾尖伸向另一侧被钳制,
        # 使本体+尾巴尽量占满控件,消除四周均匀留白造成的“多一段”
        t = self._target
        if not t.isNull():
            cx, cy = r.center().x(), r.center().y()
            dx, dy = t.x() - cx, t.y() - cy
            n = math.hypot(dx, dy)
            if n > 1e-6:
                ux, uy = dx / n, dy / n
                if style == "thought":
                    want = m + min(r.width(), r.height()) * 0.62
                else:
                    want = m + self._TAIL_LEN * self._scale
                # 位移上限:本体包围盒不得越出控件(按四个轴分别限制)
                eps = 1e-6
                cands = [want]
                if ux > eps:
                    cands.append(r.left() / ux)
                elif ux < -eps:
                    cands.append((self.width() - 1 - r.right()) / -ux)
                if uy > eps:
                    cands.append(r.top() / uy)
                elif uy < -eps:
                    cands.append((self.height() - 1 - r.bottom()) / -uy)
                d = max(0.0, min(cands))
                r.translate(-ux * d, -uy * d)
        return r

    def _layout_edit(self):
        """把文本框放在椭圆内接矩形里,避免文字越过弧线。"""
        body = self._body_rect()
        if body.width() <= 8 or body.height() <= 8:
            return
        w = max(1, int(body.width() * 0.72))
        h = max(1, int(body.height() * 0.72))
        center = body.center()
        self.edit.setGeometry(
            int(center.x() - w / 2),
            int(center.y() - h / 2),
            w,
            h,
        )

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        body = self._body_rect()
        if body.width() <= 8 or body.height() <= 8:
            return

        a = body.width() / 2
        b = body.height() / 2
        center = body.center()

        if self._target.isNull():
            dx, dy = 0.0, b
        else:
            dx = self._target.x() - center.x()
            dy = self._target.y() - center.y()
        if abs(dx) < 1e-6 and abs(dy) < 1e-6:
            dx, dy = 0.0, b
        length = math.hypot(dx, dy)
        ux, uy = dx / length, dy / length
        # 尖角方向(Qt 角度:0 在右侧,逆时针为正,屏幕 y 向下)
        angle = math.degrees(math.atan2(-dy / b, dx / a))

        pen = QPen(self._border, 1.5)
        painter.setPen(pen)
        painter.setBrush(self._fill)

        if self._style == "thought":
            # 思想泡:纯椭圆 + 沿方向紧贴外缘的三个渐小圆
            painter.drawEllipse(body)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            edge = a * b / math.hypot(b * ux, a * uy)
            r1 = min(a, b) * 0.13
            sizes = (r1, r1 * 0.62, r1 * 0.38)
            dist = edge + r1 * 0.55
            for r in sizes:
                cx = center.x() + ux * dist
                cy = center.y() + uy * dist
                painter.drawEllipse(QPointF(cx, cy), r, r)
                dist += r * 1.9
            return

        if self._style == "spiky":
            # 喊话泡:锯齿外廓,朝向角色的一根尖刺拉长成尾
            path = self._path_spiky(body, center, a, b, angle, ux, uy)
        else:
            path = self._path_oval_tail(body, center, a, b, angle, ux, uy, length)
        painter.drawPath(path)

    def _ellipse_point(self, center, a, b, angle_deg) -> QPointF:
        rad = math.radians(angle_deg)
        return QPointF(center.x() + a * math.cos(rad), center.y() - b * math.sin(rad))

    def _path_oval_tail(self, body, center, a, b, angle, ux, uy, length):
        """椭圆主体 + 弯曲胡萝卜尾(两段二次贝塞尔,整体向一侧弯)。"""
        half = self._TAIL_HALF
        start = angle + half
        p1 = self._ellipse_point(center, a, b, start)
        p2 = self._ellipse_point(center, a, b, angle - half)
        # 尾尖:沿方向伸出(随预览缩放),并限制在控件内
        bl = min(self._TAIL_LEN * self._scale, max(6.0, length * 0.3 * self._scale))
        tip_src = self._ellipse_point(center, a, b, angle)
        bounds = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        tip = QPointF(
            min(max(tip_src.x() + ux * bl, bounds.left()), bounds.right()),
            min(max(tip_src.y() + uy * bl, bounds.top()), bounds.bottom()),
        )
        # 垂直方向统一偏移,让尾巴带弧度
        nx, ny = -uy, ux
        bend = bl * 0.35

        def lerp(p, q, t):
            return QPointF(p.x() + (q.x() - p.x()) * t, p.y() + (q.y() - p.y()) * t)

        c1 = lerp(p2, tip, 0.55)
        c1.setX(c1.x() + nx * bend)
        c1.setY(c1.y() + ny * bend)
        c2 = lerp(tip, p1, 0.55)
        c2.setX(c2.x() + nx * bend)
        c2.setY(c2.y() + ny * bend)

        path = QPainterPath()
        path.arcMoveTo(body, start)
        path.arcTo(body, start, 360.0 - 2 * half)  # 到 p2
        path.quadTo(c1, tip)
        path.quadTo(c2, p1)
        path.closeSubpath()
        return path

    def _path_spiky(self, body, center, a, b, angle, ux, uy, steps=16):
        """锯齿尖角泡;angle 方向的顶点替换为拉长的尖尾。"""
        bounds = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        tip_src = self._ellipse_point(center, a, b, angle)
        bl = self._TAIL_LEN * self._scale
        tip = QPointF(
            min(max(tip_src.x() + ux * bl, bounds.left()), bounds.right()),
            min(max(tip_src.y() + uy * bl, bounds.top()), bounds.bottom()),
        )
        pts = [tip]
        for i in range(1, steps):
            theta = angle + 360.0 * i / steps
            f = 1.0 if i % 2 == 0 else 0.86
            pts.append(self._ellipse_point(center, a * f, b * f, theta))
        path = QPainterPath()
        path.moveTo(pts[0])
        for p in pts[1:]:
            path.lineTo(p)
        path.closeSubpath()
        return path


