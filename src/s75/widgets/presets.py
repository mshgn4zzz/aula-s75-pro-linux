import re

from PySide6.QtCore import Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QColorDialog, QFrame, QSizePolicy, QWidget

from s75.i18n import tr
from s75.layout import RGB
from s75.rgb.palette import GARLAND_COLORS, MAX_COLORS, next_color, reordered
from s75.widgets.colors import SWATCHES, HexField, Hue, Swatch, Track
from s75.widgets.common import button, col, label, row
from s75.widgets.stops import StopBar


class Palette(QWidget):
    changed = Signal(str)

    def __init__(self, color: str):
        super().__init__()
        self.multiple = False
        self.stops: tuple[RGB, ...] = GARLAND_COLORS
        self.target = 0
        self.swatches = []
        box = col(self, gap=4)
        self.quick = QWidget()
        swatches = row(self.quick, gap=1)
        for value in SWATCHES:
            swatch = Swatch(value, value)
            swatch.clicked.connect(lambda _, v=value: self.set_color(v))
            swatch.setFixedHeight(30)
            swatches.addWidget(swatch, 1)
            self.swatches.append(swatch)
        box.addWidget(self.quick)
        self.bar = StopBar()
        self.bar.setFixedHeight(30)
        self.bar.selected.connect(self.select)
        self.bar.added.connect(self.add_color)
        self.bar.removed.connect(self.remove_color)
        self.bar.moved.connect(self.move_color)
        self.bar.hide()
        box.addWidget(self.bar)
        self.hue = Hue()
        self.hue.setFixedHeight(18)
        self.hue.picked.connect(lambda v: self.set_color(QColor.fromHsv(v, 212, 255).name()))
        box.addWidget(self.hue)
        custom = row(gap=7)
        field = QFrame()
        field.setObjectName("stop")
        field.setFixedHeight(32)
        container = row(field, gap=4)
        container.setContentsMargins(2, 0, 4, 0)
        self.sample = Swatch(None, tr("Choose color"))
        self.sample.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.sample.setFixedSize(28, 28)
        self.sample.setCheckable(False)
        self.sample.clicked.connect(self.pick)
        container.addWidget(self.sample)
        self.hex = HexField()
        self.hex.setObjectName("keyHex")
        self.hex.setMaxLength(7)
        self.hex.setAccessibleName(tr("HEX color code"))
        self.hex.editingFinished.connect(self.from_text)
        self.hex.setMinimumWidth(76)
        self.hex.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
        container.addWidget(self.hex, 1)
        custom.addWidget(field, 1)
        custom.addWidget(button(tr("Palette"), self.pick, "quiet", "palette"))
        box.addLayout(custom)
        self.set_color(color, False)

    @property
    def color(self) -> str:
        return QColor(*self.stops[0]).name() if self.multiple else self.single

    def show_stops(self, enabled: bool, stops=None):
        self.multiple = enabled
        if stops:
            self.stops = tuple(stops)
        self.quick.setVisible(not enabled)
        self.bar.setVisible(enabled)
        self.select(0)

    def select(self, index: int):
        self.target = index
        if self.multiple:
            self.bar.display(self.stops, self.target)
            self.show_color(QColor(*self.stops[index]))
        else:
            self.show_color(QColor(self.single))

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
            self.bar.display(self.stops, self.target)
        else:
            self.single = color.name()
        self.show_color(color)
        if emit:
            self.changed.emit(self.color)

    def show_color(self, color: QColor):
        self.hex.setText(color.name().upper())
        self.hex.setToolTip("")
        self.sample.value = color.name()
        self.sample.update()
        self.hue.show_color((color.red(), color.green(), color.blue()))
        for swatch in self.swatches:
            swatch.setChecked(swatch.value == self.hex.text())

    def pick(self):
        color = QColorDialog.getColor(QColor(self.sample.value), self, tr("Lighting color"))
        if color.isValid():
            self.set_color(color.name())

    def from_text(self):
        if not self.hex.isModified():
            return
        text = self.hex.text().strip()
        if re.fullmatch("#?[a-fA-F0-9]{6}", text):
            self.set_color("#" + text.removeprefix("#"))
        else:
            self.hex.setText(self.sample.value.upper())
            self.hex.setToolTip(tr("Enter six HEX digits, for example #00DDFF"))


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
