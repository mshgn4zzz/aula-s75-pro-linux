import time

from PySide6.QtCore import QTimer
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import QDialog, QSizePolicy, QStackedWidget, QWidget

from s75.device.lighting import LightUpload
from s75.i18n import tr
from s75.rgb.names import EFFECTS
from s75.rgb.onboard import Onboard
from s75.rgb.palette import scaled
from s75.rgb.profiles import LEGACY_RAINBOW, rgb
from s75.rgb.render import effect
from s75.widgets.board import Keyboard
from s75.widgets.common import Combo, button, col, label, row, tabs
from s75.widgets.icons import icon


class OnboardDialog(QDialog):
    def __init__(self, parent: QWidget, source: Onboard):
        super().__init__(parent)
        self.source = source
        self.setWindowTitle(tr("Save to keyboard"))
        self.resize(716, 488)
        box = col(self, margin=20, gap=12)
        top = row()
        top.addWidget(label(tr("Without Studio"), "title"))
        top.addStretch()
        choices, self.tabs = tabs(self, [tr("Static colors"), tr("One effect")], self.switch)
        top.addLayout(choices)
        box.addLayout(top)
        self.board = Keyboard()
        self.board.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.board.setAccessibleName(tr("Lighting stored on the keyboard"))
        box.addWidget(self.board, 1)
        self.options = QStackedWidget()
        self.options.addWidget(self.pattern_controls())
        self.options.addWidget(self.motion_controls())
        box.addWidget(self.options)
        self.note = label("", "muted", True)
        self.note.setMinimumHeight(self.note.fontMetrics().lineSpacing() * 2 + 3)
        box.addWidget(self.note)
        actions = row()
        actions.addWidget(
            label(tr("Your original animation stays in Studio."), "muted", True), 1
        )
        cancel = button(tr("Cancel"), self.reject)
        cancel.setDefault(True)
        actions.addWidget(cancel)
        self.save = button(tr("Replace lighting"), self.accept, "primary", "save")
        self.save.setAutoDefault(False)
        actions.addWidget(self.save)
        box.addLayout(actions)
        self.timer = QTimer(self)
        self.timer.setInterval(50)
        self.timer.timeout.connect(self.animate)
        self.start = time.monotonic()
        self.switch(1)

    def pattern_controls(self):
        container = QWidget()
        line = row(container)
        self.pattern = Combo(
            [
                ("checkers", tr("Alternating colors")),
                ("columns", tr("Vertical stripes")),
                ("gradient", tr("Gradient")),
                ("primary", tr("Same slot on every key")),
            ]
        )
        self.pattern.setAccessibleName(tr("Color arrangement"))
        self.pattern.currentIndexChanged.connect(self.refresh)
        line.addWidget(self.pattern, 1)
        self.offset = Combo(
            [(i, tr("Start at color {n}", n=i + 1)) for i in range(self.source.variations)]
        )
        self.offset.setAccessibleName(tr("First color"))
        self.offset.currentIndexChanged.connect(self.refresh)
        line.addWidget(self.offset, 1)
        if self.source.variations == 1:
            self.pattern.hide()
            self.offset.hide()
            line.addWidget(label(tr("Each assigned key keeps its own color.")))
        return container

    def motion_controls(self):
        container = QWidget()
        line = row(container)
        self.mode = Combo(EFFECTS[2:])
        self.mode.setData(self.source.mode)
        self.mode.setAccessibleName(tr("Built-in effect"))
        self.mode.currentIndexChanged.connect(self.refresh)
        line.addWidget(self.mode, 1)
        self.color = Combo()
        self.color.setAccessibleName(tr("Effect color"))
        for index, value in enumerate(self.source.palette):
            pixmap = QPixmap(16, 16)
            pixmap.fill(QColor(*value))
            self.color.addItem(QIcon(pixmap), "#" + bytes(value).hex().upper(), index)
        self.color.addItem(icon("rainbow"), tr("Rainbow"), -1)
        if self.source.rainbow:
            self.color.setData(-1)
        self.color.currentIndexChanged.connect(self.refresh)
        line.addWidget(self.color, 1)
        self.fixed = label(tr("Rainbow only"), "muted")
        line.addWidget(self.fixed, 1)
        return container

    def switch(self, index):
        self.tabs.button(index).setChecked(True)
        self.options.setCurrentIndex(index)
        self.refresh()

    def preset(self):
        index = self.color.currentData()
        return self.source.native(self.mode.currentData(), None if index == -1 else index)

    def layout_colors(self):
        return self.source.layout(self.pattern.currentData(), self.offset.currentData())

    def refresh(self):
        if self.options.currentIndex():
            locked = self.mode.currentData() in LEGACY_RAINBOW
            self.fixed.setVisible(locked)
            self.color.setVisible(not locked)
            tip = tr(
                "One built-in effect across all 80 keys. Choose one color or the keyboard’s rainbow."
            )
            if self.source.garland:
                tip = tr(
                    "Garland needs Studio and USB. The keyboard will play “{name}” on its own, including over 2.4 GHz.",
                    name=self.mode.currentText(),
                )
            p = self.preset()
            lit = p["rainbow"] or any(rgb(p["color"]))
            self.animate()
            self.timer.start()
        else:
            self.timer.stop()
            self.board.set_colors(
                {
                    k: scaled(c, brightness=self.source.brightness)
                    for k, c in self.layout_colors().items()
                }
            )
            tip = tr(
                "The keyboard keeps this static layout. Each key stores one color. Unassigned keys stay dark."
            )
            if self.source.garland:
                tip = tr(
                    "Garland stays in Studio. The keyboard will store the colors shown here without motion."
                )
            lit = any(any(value) for value in self.board.colors.values())
        self.save.setEnabled(bool(lit and self.source.brightness))
        self.note.setText(
            tip
            if self.save.isEnabled()
            else tr("All keys are dark. Adjust brightness or colors.")
        )

    def animate(self):
        p = self.preset()
        self.board.set_colors(
            effect(
                p["mode"],
                rgb(p["color"]),
                p["rainbow"],
                p["brightness"],
                p["speed"],
                p["direction"],
                time.monotonic() - self.start,
            )
        )

    def upload(self):
        if self.options.currentIndex():
            return LightUpload.preset(self.preset())
        return LightUpload.static(self.layout_colors(), self.source.brightness)


def choose_onboard(parent: QWidget, profile: dict) -> LightUpload | None:
    dialog = OnboardDialog(parent, Onboard.from_profile(profile))
    try:
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.save.isEnabled():
            return dialog.upload()
        return None
    finally:
        dialog.timer.stop()
        dialog.deleteLater()
