from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QAbstractButton, QSizePolicy, QWidget

from s75.i18n import tr
from s75.rgb.palette import MAX_COLORS
from s75.widgets.common import button, row
from s75.widgets.theme import colors


class StopButton(QAbstractButton):
    moved = Signal(int, int)

    def __init__(self, index: int):
        super().__init__()
        self.index = index
        self.value = None
        self.setCheckable(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumSize(15, 20)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            position = self.mapToParent(event.position().toPoint())
            target = self.parentWidget().childAt(position)
            if isinstance(target, StopButton) and target is not self:
                self.setDown(False)
                self.moved.emit(self.index, target.index)
                event.accept()
                return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        if event.modifiers() == Qt.AltModifier and event.key() in (Qt.Key_Left, Qt.Key_Right):
            step = 1 if event.key() == Qt.Key_Right else -1
            self.moved.emit(self.index, self.index + step)
            event.accept()
            return
        super().keyPressEvent(event)

    def paintEvent(self, event):
        selected = self.isChecked()
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.Antialiasing)
            rect = QRectF(self.rect())
            color = QColor(*self.value) if self.value else QColor(colors["border"])
            painter.setPen(QPen(QColor(0, 0, 0, 42), 1))
            painter.setBrush(color)
            painter.drawRoundedRect(rect.adjusted(3, 3, -3, -3), 4, 4)
            if selected or self.hasFocus() or self.underMouse():
                painter.setBrush(Qt.NoBrush)
                role = "ink" if selected else "focus"
                painter.setPen(QPen(QColor(colors[role]), 1.6))
                painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 6, 6)
            if selected:
                painter.setPen(Qt.NoPen)
                painter.setBrush(QColor("white" if color.lightness() < 137 else "#141720"))
                painter.drawEllipse(rect.center(), 2.4, 2.4)


def add_button():
    item = button("+", style="adjust", tip=tr("Add color"))
    item.setFixedWidth(25)
    return item


class StopBar(QWidget):
    selected = Signal(int)
    added = Signal()
    removed = Signal()
    moved = Signal(int, int)

    def __init__(self):
        super().__init__()
        line = row(self, gap=2)
        self.items = []
        for index in range(MAX_COLORS):
            item = StopButton(index)
            item.clicked.connect(lambda _, i=index: self.selected.emit(i))
            item.moved.connect(self.move_stop)
            line.addWidget(item, 1)
            self.items.append(item)
        self.add = add_button()
        self.add.clicked.connect(self.added)
        self.remove = button("−", style="adjust", tip=tr("Remove selected color"))
        self.remove.setFixedWidth(25)
        self.remove.clicked.connect(self.removed)
        for control in (self.add, self.remove):
            control.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
            line.addWidget(control)

    def move_stop(self, source, target):
        if 0 <= target < len(self.items) and not self.items[target].isHidden():
            self.moved.emit(source, target)
            self.items[target].setFocus(Qt.OtherFocusReason)

    def display(self, palette, current):
        for index, item in enumerate(self.items):
            item.setVisible(index < len(palette))
            if index < len(palette):
                value = palette[index]
                code = QColor(*value).name().upper() if value else tr("Mixed")
                tip = tr("Color {index}  ·  {code}", index=index + 1, code=code)
                item.value = value
                item.setToolTip(tip + "\n" + tr("Drag to reorder or press Alt + ← / →"))
                item.setAccessibleName(tip)
                item.setChecked(index == current)
                item.update()
        self.add.setEnabled(len(palette) < MAX_COLORS)
        self.remove.setEnabled(len(palette) > 2)
