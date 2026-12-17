from PySide6.QtCore import QSignalBlocker, Signal
from PySide6.QtGui import QStandardItemModel
from PySide6.QtWidgets import QButtonGroup, QFrame, QSizePolicy, QWidget

from s75.i18n import tr
from s75.rgb.names import EFFECTS
from s75.rgb.palette import GARLAND, GARLAND_COLORS
from s75.rgb.presets import preset_scene, sparks
from s75.rgb.profiles import DEFAULT, rgb
from s75.rgb.render import effect
from s75.rgb.scene import DIRECTIONAL, DIRECTIONS, Scene
from s75.widgets.common import Combo, button, col, label, row, rule
from s75.widgets.presets import Level, Palette


class PresetPanel(QFrame):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("panel")
        self.loading = True
        self.scene: Scene | None = None
        layout = row(self, 16, 20)
        options = col(gap=8)
        options.addWidget(label(tr("Effect"), "section"))
        self.mode = Combo([(GARLAND, tr("Garland")), *EFFECTS[1:], EFFECTS[0]])
        self.mode.setMinimumWidth(214)
        self.mode.setAccessibleName(tr("Effect"))
        self.mode.currentIndexChanged.connect(self.choose_mode)
        options.addWidget(self.mode)
        self.direction = Combo(enumerate(DIRECTIONS))
        self.direction.currentIndexChanged.connect(self.refresh)
        self.direction.setAccessibleName(tr("Effect direction"))
        self.direction.setToolTip(tr("Effect direction"))
        options.addWidget(self.direction)
        self.direction_note = label(tr("Fixed direction"), "muted")
        self.direction_note.setMinimumHeight(36)
        options.addWidget(self.direction_note)
        layout.addLayout(options, 10)
        layout.addWidget(rule(True))
        colors = col(gap=8)
        colors.addWidget(self.schemes())
        self.color_picker = Palette(str(DEFAULT["color"]))
        self.color_picker.changed.connect(self.color_changed)
        colors.addWidget(self.color_picker)
        layout.addLayout(colors, 13)
        layout.addWidget(rule(True))
        levels = col(gap=12)
        self.bright = Level(tr("Brightness"), 5)
        self.speed = Level(tr("Speed"), 3)
        for level in (self.bright, self.speed):
            levels.addWidget(level)
            level.slider.valueChanged.connect(self.refresh)
        layout.addLayout(levels, 11)
        self.load(DEFAULT)

    def schemes(self):
        bar = QWidget()
        bar.setObjectName("schemes")
        bar.setFixedHeight(31)
        line = row(bar, gap=4)
        self.schemes_group = QButtonGroup(self)
        for index, name in enumerate((tr("Single"), tr("2–8 colors"), tr("Rainbow"))):
            choice = button(name, style="chip")
            choice.setCheckable(True)
            choice.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
            self.schemes_group.addButton(choice, index)
            line.addWidget(choice, 11 if index == 1 else 8)
        self.schemes_group.idClicked.connect(self.select_scheme)
        return bar

    @property
    def rainbow(self):
        return self.schemes_group.checkedId() == 2

    @property
    def animated(self):
        return self.mode.currentData() not in (0, 1) and self.bright.slider.value() > 0

    @property
    def live(self):
        return self.scene is not None and self.mode.currentData() != 1

    def choose_mode(self):
        if self.loading:
            return
        mode = self.mode.currentData()
        if mode == GARLAND:
            self.select_scheme(1)
        elif mode == 0:
            self.color_picker.show_stops(False)
            self.schemes_group.button(0).setChecked(True)
            self.refresh()
        elif mode in (6, 8) and not self.color_picker.multiple:
            self.select_scheme(2)
        else:
            self.refresh()

    def select_scheme(self, index):
        self.schemes_group.button(index).setChecked(True)
        mode = self.mode.currentData()
        if self.color_picker.multiple and index == 0:
            self.color_picker.single = self.color_picker.sample.value
        if (
            index == 1
            and not self.color_picker.multiple
            and mode != GARLAND
            and self.color_picker.stops == GARLAND_COLORS
        ):
            first = rgb(self.color_picker.color)
            second = GARLAND_COLORS[1] if first != GARLAND_COLORS[1] else GARLAND_COLORS[0]
            self.color_picker.show_stops(True, (first, second))
        else:
            self.color_picker.show_stops(index == 1)
        if mode == 0 or (index == 0 and mode in (6, 8)):
            self.mode.setData(16 if index == 1 else 1)
        else:
            self.refresh()

    def color_changed(self):
        if self.color_picker.multiple:
            self.refresh()
        else:
            self.select_scheme(0)

    def profile(self) -> dict:
        mode = self.mode.currentData()
        result = {
            "schema": 2 if self.color_picker.multiple or mode == GARLAND else 1,
            "mode": mode,
            "color": self.color_picker.color,
            "rainbow": self.rainbow,
            "brightness": self.bright.slider.value(),
            "speed": self.speed.slider.value(),
            "direction": self.direction.currentData(),
        }
        if self.color_picker.multiple:
            result["palette"] = [
                "#" + bytes(color).hex() for color in self.color_picker.stops
            ]
        return result

    def load(self, profile):
        self.loading = True
        self.mode.setData(profile["mode"])
        self.direction.setData(profile["direction"])
        stops = tuple(map(rgb, profile.get("palette", [])))
        scheme = 1 if stops else 2 if profile["rainbow"] else 0
        self.schemes_group.button(scheme).setChecked(True)
        self.color_picker.show_stops(False)
        self.color_picker.set_color(profile["color"], False)
        self.color_picker.show_stops(bool(stops), stops)
        self.bright.slider.setValue(profile["brightness"])
        self.speed.slider.setValue(profile["speed"])
        self.loading = False
        self.refresh()

    def refresh(self):
        if self.loading:
            return
        mode = self.mode.currentData()
        vertical = mode == 10
        directional = mode in DIRECTIONAL
        with QSignalBlocker(self.direction):
            model = self.direction.model()
            if isinstance(model, QStandardItemModel):
                for i in range(4):
                    item = model.item(i)
                    if item is not None:
                        item.setEnabled((i >= 2) == vertical)
            if directional and (self.direction.currentIndex() >= 2) != vertical:
                self.direction.setCurrentIndex(
                    self.direction.currentIndex() % 2 + (2 if vertical else 0)
                )
        self.direction.setVisible(directional)
        self.direction_note.setVisible(not directional)
        self.direction_note.setText(
            tr("18 effects in sync") if mode == GARLAND else tr("Fixed direction")
        )
        self.speed.setEnabled(mode not in (0, 1))
        self.bright.setEnabled(mode != 0)
        self.scene = preset_scene(self.profile())
        self.changed.emit()

    def frame(self, t):
        if self.scene is not None:
            hits = sparks(sorted(self.scene.triggers), t) if self.scene.triggers else None
            return self.scene.frame(t, hits)
        return effect(
            self.mode.currentData(),
            rgb(self.color_picker.color),
            self.rainbow,
            self.bright.slider.value(),
            self.speed.slider.value(),
            self.direction.currentData(),
            t,
        )

    def hint(self):
        mode = self.mode.currentData()
        if mode == 0 or not self.bright.slider.value():
            return tr("Key lighting will turn off.")
        if self.live:
            if self.scene and self.scene.triggers:
                return tr("Reactive palette. Start listens for key presses on this S75 Pro.")
            return tr(
                "USB plays the full animation. On keyboard saves a built-in effect or static colors."
            )
        if self.color_picker.multiple:
            return tr("Apply saves the gradient to all 80 keys.")
        if mode == 2:
            return tr("Keys light up on press and gradually fade.")
        if mode == 3:
            return tr("The pressed key goes dark, then lights up again.")
        if mode in (6, 8):
            return tr("Use 2–8 colors for a custom palette, or pick one for steady light.")
        if self.rainbow:
            return tr("Pick a hue to turn off rainbow mode.")
        return tr("Apply saves the effect to the keyboard.")
