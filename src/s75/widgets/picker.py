import re
from collections.abc import Sequence

from PySide6.QtCore import Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QColorDialog, QFrame, QSizePolicy, QWidget

from s75.i18n import tr
from s75.layout import RGB
from s75.widgets.colors import DEFAULT_COLOR, SWATCHES, HexField, Hue, Swatch
from s75.widgets.common import button, col, row
from s75.widgets.stops import StopBar


class ColorControls(QWidget):
    chosen = Signal(str)

    def __init__(self):
        super().__init__()
        self.setObjectName("colorControls")
        self.fallback = DEFAULT_COLOR
        self.box = col(self, gap=4)
        self.quick = QWidget()
        swatches = row(self.quick, gap=1)
        self.swatches = []
        for value in SWATCHES:
            swatch = Swatch(value, value)
            swatch.clicked.connect(lambda _, v=value: self.chosen.emit(v))
            swatches.addWidget(swatch, 1)
            self.swatches.append(swatch)
        self.box.addWidget(self.quick)
        self.bar = StopBar()
        self.bar.edit.connect(self.open_dialog)
        self.bar.hide()
        self.box.addWidget(self.bar)

        self.hue = Hue()
        self.hue.picked.connect(
            lambda v: self.chosen.emit(QColor.fromHsv(v, 212, 255).name())
        )
        self.box.addWidget(self.hue)
        custom = row(gap=6)
        self.field = QFrame()
        self.field.setObjectName("stop")
        container = row(self.field, gap=4)
        container.setContentsMargins(2, 0, 4, 0)
        self.sample = Swatch(None, tr("Choose color"))
        self.sample.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.sample.setCheckable(False)
        self.sample.clicked.connect(self.open_dialog)
        container.addWidget(self.sample)
        self.hex = HexField()
        self.hex.setObjectName("keyHex")
        self.hex.setMaxLength(7)
        self.hex.setMinimumWidth(76)
        self.hex.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
        self.hex.editingFinished.connect(self.from_text)
        container.addWidget(self.hex, 1)
        custom.addWidget(self.field, 1)
        self.edit = button(
            tr("Palette"), self.open_dialog, "chip", "palette", tr("Open color picker")
        )
        custom.addWidget(self.edit)
        self.box.addLayout(custom)
        self.adapt(False)

    def adapt(self, compact: bool):
        height = 26 if compact else 30
        self.box.setSpacing(4 if compact else 5)
        for widget in (self.quick, self.bar, self.field, self.edit):
            widget.setFixedHeight(height)
        self.sample.setFixedSize(height - 4, height - 4)
        self.hue.setFixedHeight(16 if compact else 18)

    def display(
        self,
        active: RGB | None,
        stops: Sequence[RGB | None] = (),
        current: int = 0,
        *,
        mixed: bool = False,
    ):
        self.quick.setVisible(not stops)
        self.bar.setVisible(bool(stops))
        if stops:
            self.bar.display(stops, current)
            active = stops[current]
            mixed = active is None
            name = tr("Color {number} of {count}", number=current + 1, count=len(stops))
            self.edit.setText(name)
            self.edit.setAccessibleName(tr("Edit {color}", color=name))
            self.edit.setToolTip(tr("Edit {color}", color=name))
            self.hex.setAccessibleName(tr("HEX for color {number}", number=current + 1))
        else:
            self.edit.setText(tr("Palette"))
            self.edit.setAccessibleName(tr("Open color picker"))
            self.edit.setToolTip(tr("Open color picker"))
            self.hex.setAccessibleName(tr("HEX color code"))
        text = QColor(*active).name().upper() if active is not None else ""
        self.hex.setPlaceholderText(tr("Varies") if mixed else "#RRGGBB")
        self.hex.setToolTip("")
        if self.hex.text() != text or self.hex.isModified():
            self.hex.setText(text)
        self.sample.value = text or None
        self.sample.update()
        for swatch in self.swatches:
            swatch.setChecked(swatch.value == text)
        self.hue.show_color(active)

    def open_dialog(self):
        initial = QColor(self.sample.value) if self.sample.value else QColor(*self.fallback)
        color = QColorDialog.getColor(initial, self, tr("Lighting color"))
        if color.isValid():
            self.chosen.emit(color.name())

    def from_text(self):
        if not self.hex.isModified():
            return
        text = self.hex.text().strip()
        if re.fullmatch("#?[0-9a-fA-F]{6}", text):
            self.chosen.emit("#" + text.removeprefix("#"))
        else:
            self.hex.setText(self.sample.value or "")
            self.hex.setToolTip(tr("Enter six HEX digits, for example #00DDFF"))
