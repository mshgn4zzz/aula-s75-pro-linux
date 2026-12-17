from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QPainter, QPen
from PySide6.QtWidgets import QAbstractButton, QSizePolicy, QWidget

from s75.i18n import tr
from s75.rgb.palette import MAX_COLORS
from s75.widgets.common import button, row
from s75.widgets.theme import colors


class StopButton(QAbstractButton):
    moved = Signal(int, int)
    edit = Signal(int)

    def __init__(self, index: int):
        super().__init__()
        self.index = index
        self.value = None
        self.setCheckable(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumSize(20, 20)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.setDown(False)
            self.edit.emit(self.index)
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            position = self.mapToParent(event.position().toPoint())
            parent = self.parentWidget()
            target = parent.childAt(position) if parent else None
            if isinstance(target, StopButton) and target is not self:
                self.setDown(False)
                self.moved.emit(self.index, target.index)
                event.accept()
                return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.edit.emit(self.index)
            event.accept()
            return
        if event.modifiers() == Qt.KeyboardModifier.AltModifier and event.key() in (
            Qt.Key.Key_Left,
            Qt.Key.Key_Right,
        ):
            step = 1 if event.key() == Qt.Key.Key_Right else -1
            self.moved.emit(self.index, self.index + step)
            event.accept()
            return
        super().keyPressEvent(event)

    def paintEvent(self, event):
        selected = self.isChecked()
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            rect = QRectF(self.rect())
            color = QColor(*self.value) if self.value else QColor(colors["field"])
            painter.setPen(QPen(QColor(0, 0, 0, 42), 1))
            if self.value is not None:
                painter.setBrush(color)
            else:
                painter.setBrush(QBrush(QColor(colors["border"]), Qt.BrushStyle.BDiagPattern))
                painter.setPen(QPen(QColor(colors["border"]), 1))
            painter.drawRoundedRect(rect.adjusted(2.5, 2.5, -2.5, -2.5), 4, 4)
            if selected or self.hasFocus() or self.underMouse():
                painter.setBrush(Qt.BrushStyle.NoBrush)
                role = "ink" if selected else "focus"
                painter.setPen(QPen(QColor(colors[role]), 1.6))
                painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 6, 6)
            font = self.font()
            font.setBold(True)
            font.setPixelSize(12)
            painter.setFont(font)
            intensity = 0.299 * color.red() + 0.587 * color.green() + 0.114 * color.blue()
            painter.setPen(QColor("white" if intensity < 131 else "#10141a"))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, str(self.index + 1))


class StopBar(QWidget):
    selected = Signal(int)
    edit = Signal()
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
            item.edit.connect(self.edit_stop)
            line.addWidget(item, 1)
            self.items.append(item)
        self.add = button("+", style="adjust", tip=tr("Add color"))
        self.add.clicked.connect(self.added)
        self.remove = button("−", style="adjust", tip=tr("Remove selected color"))
        self.remove.clicked.connect(self.removed)
        for control in (self.add, self.remove):
            control.setFixedWidth(32)
            control.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
            line.addWidget(control)

    def edit_stop(self, index):
        self.selected.emit(index)
        self.edit.emit()

    def move_stop(self, source, target):
        if 0 <= target < len(self.items) and not self.items[target].isHidden():
            self.moved.emit(source, target)
            self.items[target].setFocus(Qt.FocusReason.OtherFocusReason)

    def display(self, palette, current):
        for index, item in enumerate(self.items):
            item.setVisible(index < len(palette))
            if index < len(palette):
                value = palette[index]
                code = QColor(*value).name().upper() if value else tr("Mixed")
                tip = tr("Color {index}  ·  {code}", index=index + 1, code=code)
                item.value = value
                item.setToolTip(
                    tip
                    + "\n"
                    + tr("Double-click to edit. Drag to reorder or press Alt + ← / →.")
                )
                item.setAccessibleName(tip)
                item.setChecked(index == current)
                item.update()
        self.add.setEnabled(len(palette) < MAX_COLORS)
        self.remove.setEnabled(len(palette) > 2)
