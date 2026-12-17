from math import ceil, hypot

from PySide6.QtCore import QEvent, QPointF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QPainter,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget

from s75.geometry import NAMES, RECTS, H, W
from s75.i18n import tr
from s75.rgb.render import BLACK
from s75.widgets.chassis import (
    EDGE,
    FACES,
    chassis,
    reactive_mark,
    selection_ring,
    side_lights,
)


class Keyboard(QWidget):
    pressed = Signal(int, int)
    selectionChanged = Signal(object)
    clearRequested = Signal()
    menuRequested = Signal(object)

    def __init__(self):
        super().__init__()
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(
            tr("S75 Pro keyboard. Use the arrow keys to select and Space to activate.")
        )
        self.setMinimumSize(550, 210)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.colors = {}
        self.overrides = {}
        self.details = {}
        self.reactive = set()
        self.selected = None
        self.multiselect = False
        self.selection: frozenset[int] = frozenset()
        self._drag_point = None
        self._subtract = False
        self.side_mode = None
        self.hover = None
        self.drag = False
        self.editable = False
        self.base = None
        self._fonts = {}
        self._base_signature = None
        self.scale = 1.0
        self.origin = QPointF()

    def sizeHint(self):
        return QSize(865, 366)

    def set_colors(self, colors):
        self.colors = colors
        self.update()

    def _background(self):
        ratio = self.devicePixelRatioF()
        signature = (self.scale, ratio)
        if self._base_signature == signature:
            return self.base
        self._base_signature = signature
        self._fonts.clear()
        pixmap = QPixmap(ceil(W * self.scale * ratio), ceil(H * self.scale * ratio))
        pixmap.setDevicePixelRatio(ratio)
        pixmap.fill(Qt.GlobalColor.transparent)
        with QPainter(pixmap) as painter:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.scale(self.scale, self.scale)
            chassis(painter)
        self.base = pixmap
        return pixmap

    def _label_font(self, text: str, width: float):
        key = (text, width)
        if key not in self._fonts:
            font = QFont(self.font())
            font.setWeight(QFont.Weight.DemiBold)
            size = 13 if len(text) > 3 else 15 if len(text) > 1 else 18
            font.setPixelSize(min(24, max(size, round(10.2 / self.scale))))
            measure = QFontMetricsF(font).horizontalAdvance(text)
            if measure > width - 3:
                font.setPixelSize(max(10, int(font.pixelSize() * (width - 3) / measure)))
            self._fonts[key] = font
        return self._fonts[key]

    def _draw_key(self, p, index, rect):
        face = FACES[index]
        rgb = self.colors.get(index, BLACK)
        chosen = index in self.selection or index == self.selected
        hovered = self.editable and index == self.hover
        lit = rgb != BLACK
        if lit:
            light = QColor(*rgb)
            light.setAlpha(63)
            p.setPen(QPen(light, 2.7))
            light.setAlpha(92 if chosen else 32)
            p.setBrush(light)
            p.drawRoundedRect(rect, 5.8, 5.8)
            light.setAlpha(215)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(light)
            edge = EDGE[index]
            p.drawRoundedRect(edge.adjusted(0, -2.0, 0, -0.5) if chosen else edge, 1.6, 1.6)
            shade = QColor(*(min(255, round(148 + channel * 0.58)) for channel in rgb))
        else:
            shade = QColor("#c5cad5")
        if chosen or hovered:
            tint = 30 if hovered else 22
            p.setBrush(QColor(238, 244, 255, 6 if lit and chosen else tint))
            p.setPen(QPen(QColor("#bdceff"), 1.8) if hovered else Qt.PenStyle.NoPen)
            p.drawRoundedRect(face, 4.5, 4.5)
            shade = QColor("#ffffff")
        if chosen:
            selection_ring(p, rect)
        if index in self.reactive:
            reactive_mark(p, face)
        text = self.overrides.get(index, NAMES[index])
        if text:
            p.setFont(self._label_font(text, face.width()))
            p.setPen(shade)
            p.drawText(face, Qt.AlignmentFlag.AlignCenter, text)
        else:
            p.setPen(QPen(shade, 2.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            y = face.center().y() + 6
            p.drawLine(QPointF(face.center().x() - 29, y), QPointF(face.center().x() + 29, y))

    def paintEvent(self, event):
        self.scale = min(self.width() / W, self.height() / H)
        self.origin = QPointF(
            (self.width() - W * self.scale) / 2, (self.height() - H * self.scale) / 2
        )
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.translate(self.origin)
            painter.drawPixmap(0, 0, self._background())
            painter.scale(self.scale, self.scale)
            if self.side_mode is not None:
                side_lights(painter, self.side_mode)
            for index, rect in RECTS.items():
                self._draw_key(painter, index, rect)

    def at(self, pos):
        point = (pos - self.origin) / self.scale
        return next((i for i, r in RECTS.items() if r.contains(point)), None)

    def event(self, e):
        if e.type() == QEvent.Type.ToolTip and self.editable and self.details:
            i = self.at(e.pos().toPointF())
            if i in self.details:
                QToolTip.showText(e.globalPos(), self.details[i], self)
            else:
                QToolTip.hideText()
            return True
        return super().event(e)

    def _begin_selection(self, key, modifiers):
        extend = bool(
            modifiers
            & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
        )
        self._subtract = extend and key in self.selection
        keys = self.selection if extend else frozenset()
        self.selectionChanged.emit(keys - {key} if self._subtract else keys | {key})

    def _extend_selection(self, pos):
        delta = pos - self._drag_point
        steps = max(1, ceil(hypot(delta.x(), delta.y()) / (self.scale * 14)))
        keys = {self.at(self._drag_point + delta * (n / steps)) for n in range(1, steps + 1)}
        keys.discard(None)
        self._drag_point = pos
        selected = self.selection - keys if self._subtract else self.selection | keys
        if selected != self.selection:
            self.selectionChanged.emit(selected)

    def mousePressEvent(self, e):
        if not self.editable:
            return
        i = self.at(e.position())
        if self.multiselect:
            if e.button() == Qt.MouseButton.LeftButton:
                self.hover = i
                self.drag = i is not None
                self._drag_point = e.position()
                if i is not None:
                    self._begin_selection(i, e.modifiers())
                elif not e.modifiers():
                    self.selectionChanged.emit(frozenset())
            elif i and e.button() == Qt.MouseButton.RightButton:
                if i not in self.selection:
                    self.selectionChanged.emit(frozenset({i}))
                self.menuRequested.emit(e.globalPosition().toPoint())
            return
        if i and e.button() in (Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton):
            self.hover = i
            self.drag = True
            self.pressed.emit(i, int(e.button() == Qt.MouseButton.RightButton))

    def mouseReleaseEvent(self, e):
        if self.multiselect and self.drag and self.editable:
            self._extend_selection(e.position())
        self.drag = False
        self._drag_point = None

    def mouseMoveEvent(self, e):
        if not self.editable:
            return
        i = self.at(e.position())
        if self.multiselect and self.drag:
            self._extend_selection(e.position())
        if self.hover == i:
            return
        self.hover = i
        self.setCursor(Qt.CursorShape.PointingHandCursor if i else Qt.CursorShape.ArrowCursor)
        if i and self.drag and not self.multiselect:
            self.pressed.emit(i, int(bool(e.buttons() & Qt.MouseButton.RightButton)))
        self.update()

    def leaveEvent(self, e):
        self.hover = None
        self.update()

    def keyPressEvent(self, e):
        if not self.editable:
            super().keyPressEvent(e)
            return
        if self.hover is None:
            self.hover = next(iter(self.selection), 1)
        if e.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Delete):
            if self.multiselect:
                if e.key() == Qt.Key.Key_Delete:
                    self.clearRequested.emit()
                else:
                    self._begin_selection(self.hover, e.modifiers())
            else:
                self.pressed.emit(self.hover, int(e.key() == Qt.Key.Key_Delete))
        elif e.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_Left, Qt.Key.Key_Right):
            x, y = {
                Qt.Key.Key_Up: (0, -1),
                Qt.Key.Key_Down: (0, 1),
                Qt.Key.Key_Left: (-1, 0),
                Qt.Key.Key_Right: (1, 0),
            }[e.key()]
            a = RECTS[self.hover].center()
            options = {}
            for i, r in RECTS.items():
                v = r.center() - a
                if v.x() * x + v.y() * y > 20:
                    options[i] = hypot(v.x() * (1 if x else 3), v.y() * (1 if y else 6))
            if options:
                self.hover = min(options, key=options.__getitem__)
        else:
            super().keyPressEvent(e)
            return
        self.update()
