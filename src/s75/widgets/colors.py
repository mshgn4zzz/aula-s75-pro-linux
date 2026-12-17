from PySide6.QtCore import (
    QEvent,
    QPointF,
    QRectF,
    QSignalBlocker,
    Qt,
    Signal,
)
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QLineEdit,
    QSizePolicy,
    QSlider,
    QWidget,
)

from s75.i18n import tr
from s75.widgets.common import label, row
from s75.widgets.icons import icon
from s75.widgets.theme import colors

SWATCHES = [
    "#FF4E67",
    "#FF8A45",
    "#FFDA52",
    "#69EB87",
    "#37E3DF",
    "#469BFF",
    "#9E83FF",
    "#FA70CB",
    "#FFFFFF",
]
DEFAULT_COLOR = (55, 227, 223)


class Track(QSlider):
    picked = Signal(int)

    def __init__(self, maximum, title):
        super().__init__(Qt.Orientation.Horizontal)
        self.setRange(0, maximum)
        self.setPageStep(1)
        self.setAccessibleName(title)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.valueChanged.connect(self.picked.emit)

    def _seek(self, e):
        x = (e.position().x() - 7.5) / max(1, self.width() - 15)
        value = round(max(0, min(1, x)) * self.maximum())
        if self.value() == value:
            if e.type() == QEvent.Type.MouseButtonPress:
                self.picked.emit(value)
        else:
            self.setValue(value)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.setSliderDown(True)
            self._seek(e)
            e.accept()
        else:
            e.ignore()

    def mouseMoveEvent(self, e):
        if self.isSliderDown():
            self._seek(e)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.isSliderDown():
            self._seek(e)
            self.setSliderDown(False)
            e.accept()

    def wheelEvent(self, e):
        if self.hasFocus():
            super().wheelEvent(e)
        else:
            e.ignore()


class Hue(Track):
    def __init__(self):
        super().__init__(359, tr("Hue"))
        self.setToolTip(tr("Choose hue"))
        self.marked = False

    def show_color(self, rgb):
        hue = QColor(*rgb).hue() if rgb is not None else -1
        self.marked = hue >= 0
        if self.marked:
            with QSignalBlocker(self):
                self.setValue(hue)
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(1, (self.height() - 10) / 2, self.width() - 2, 10)
        gradient = QLinearGradient(7.5, 0, self.width() - 7.5, 0)
        for i in range(7):
            gradient.setColorAt(i / 6, QColor.fromHsv(i * 60 % 360, 212, 255))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(gradient)
        p.drawRoundedRect(r, 5, 5)
        if self.marked or self.hasFocus():
            at = QPointF(7.5 + (self.width() - 15) * self.value() / 359, self.height() / 2)
            p.setBrush(QColor.fromHsv(self.value(), 212, 255))
            for color, width in (("#10151c", 4), ("#ffffff", 2)):
                p.setPen(QPen(QColor(color), width))
                p.drawEllipse(at, 6, 6)
        p.end()


class MasterLight(QWidget):
    def __init__(self):
        super().__init__()
        h = row(self, gap=9)
        self.sun = label("")
        self.refresh_icon()
        h.addWidget(self.sun)
        self.title = label(tr("Master brightness"))
        self.setToolTip(tr("Master brightness"))
        h.addWidget(self.title)
        self.slider = Track(5, tr("Master brightness"))
        self.slider.setFixedWidth(106)
        self.slider.setValue(5)
        self.slider.setMinimumHeight(24)
        h.addWidget(self.slider)
        self.value = label("5 / 5", "good")
        self.slider.valueChanged.connect(lambda v: self.value.setText(f"{v} / 5"))
        h.addWidget(self.value)

    def refresh_icon(self):
        self.sun.setPixmap(icon("sun", colors["muted"]).pixmap(19, 19))


class HexField(QLineEdit):
    def focusInEvent(self, event):
        self._replace = event.reason() == Qt.FocusReason.MouseFocusReason
        super().focusInEvent(event)

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        if event.button() == Qt.MouseButton.LeftButton and getattr(self, "_replace", False):
            self._replace = False
            if not self.hasSelectedText():
                self.selectAll()


class Swatch(QAbstractButton):
    def __init__(self, value, tip):
        super().__init__()
        self.value = value
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setCheckable(True)
        self.setToolTip(tip)
        self.setAccessibleName(tip)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.setMinimumSize(18, 18)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        d = min(self.width(), self.height(), 32)
        r = QRectF((self.width() - d) / 2, (self.height() - d) / 2, d, d)
        p.setOpacity(1 if self.isEnabled() else 0.44)
        p.setPen(Qt.PenStyle.NoPen)
        if self.value is not None:
            p.setPen(QPen(QColor(0, 0, 0, 33), 1))
            p.setBrush(QColor(self.value))
            p.drawEllipse(r.adjusted(3, 3, -3, -3))
        else:
            p.setBrush(QColor("#34404e"))
            p.drawEllipse(r.adjusted(3, 3, -3, -3))
            p.setPen(QPen(QColor("#b4c4d2"), 1.8))
            p.drawLine(r.center() - QPointF(4, 0), r.center() + QPointF(4, 0))
        if self.isChecked() or self.hasFocus() or self.underMouse():
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(colors["ink" if self.isChecked() else "muted"]), 1.7))
            p.drawEllipse(r.adjusted(1, 1, -1, -1))
        p.end()
