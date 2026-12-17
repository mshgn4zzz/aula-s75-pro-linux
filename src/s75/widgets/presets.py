from PySide6.QtCore import Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QWidget

from s75.i18n import tr
from s75.layout import RGB
from s75.rgb.palette import GARLAND_COLORS, MAX_COLORS, next_color, reordered
from s75.rgb.profiles import rgb
from s75.widgets.colors import Track
from s75.widgets.common import col, label, row
from s75.widgets.picker import ColorControls


class Palette(ColorControls):
    changed = Signal(str)

    def __init__(self, color: str):
        super().__init__()
        self.multiple = False
        self.stops: tuple[RGB, ...] = GARLAND_COLORS
        self.target = 0
        self.bar.selected.connect(self.select)
        self.bar.added.connect(self.add_color)
        self.bar.removed.connect(self.remove_color)
        self.bar.moved.connect(self.move_color)
        self.chosen.connect(self.set_color)
        self.set_color(color, False)

    @property
    def color(self) -> str:
        return QColor(*self.stops[0]).name() if self.multiple else self.single

    def show_stops(self, enabled: bool, stops=None):
        self.multiple = enabled
        if stops:
            self.stops = tuple(stops)
        self.select(0)

    def select(self, index: int):
        self.target = index
        if self.multiple:
            self.display(None, self.stops, index)
        else:
            self.display(rgb(self.single))

    def add_color(self):
        if self.multiple and len(self.stops) < MAX_COLORS:
            self.stops = (*self.stops, next_color(self.stops))
            self.select(len(self.stops) - 1)
            self.changed.emit(self.color)

    def move_color(self, source, target):
        self.stops = reordered(self.stops, source, target)
        self.select(target)
        self.changed.emit(self.color)

    def remove_color(self):
        if self.multiple and len(self.stops) > 2:
            index = self.target
            self.stops = self.stops[:index] + self.stops[index + 1 :]
            self.select(min(index, len(self.stops) - 1))
            self.changed.emit(self.color)

    def set_color(self, value: str, emit: bool = True):
        color = QColor(value)
        if not color.isValid():
            raise ValueError(tr("Check the profile color"))
        if self.multiple:
            stops = list(self.stops)
            stops[self.target] = (color.red(), color.green(), color.blue())
            self.stops = tuple(stops)
        else:
            self.single = color.name()
        self.select(self.target)
        if emit:
            self.changed.emit(self.color)


class Level(QWidget):
    def __init__(self, title: str, value: int):
        super().__init__()
        box = col(self, gap=4)
        text = row()
        text.addWidget(label(title))
        text.addStretch()
        self.value = label(f"{value} / 5", "good")
        text.addWidget(self.value)
        box.addLayout(text)
        self.slider = Track(5, title)
        self.slider.setValue(value)
        self.slider.setMinimumHeight(20)
        self.slider.valueChanged.connect(lambda level: self.value.setText(f"{level} / 5"))
        box.addWidget(self.slider)
