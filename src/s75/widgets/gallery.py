from collections.abc import Callable
from functools import partial
from typing import NamedTuple

from PySide6.QtCore import QSize
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QSizePolicy

from s75.i18n import tr
from s75.rgb.names import EFFECT_NAMES
from s75.rgb.scene import REACTIVE
from s75.widgets.common import button, col, label
from s75.widgets.icons import icon
from s75.widgets.theme import colors, repolish


class EffectInfo(NamedTuple):
    symbol: str
    tooltip: str


COLUMNS = (
    (tr("Light"), (1, 7, 4, 17, 0), 12),
    (tr("Colors"), (6, 8, 16, 11, 5), 10),
    (tr("Motion"), (9, 10, 12, 18, 19), 10),
    (tr("On press"), (2, 3, 13, 14, 15), 10),
)
TITLES = {**EFFECT_NAMES, 0: tr("Off"), 1: tr("Solid color")}
SHORT = {**TITLES, 2: tr("Flash"), 3: tr("Fade out")}
EFFECT_INFO = {
    0: EffectInfo("off", tr("Turn off the selected keys")),
    1: EffectInfo("sun", tr("One steady color")),
    2: EffectInfo("flash", tr("Lights up on press, then fades")),
    3: EffectInfo("fade", tr("Dims on press, then lights up again")),
    4: EffectInfo("glint", tr("Brief flashes at random intervals")),
    5: EffectInfo("flutter", tr("Gentle, independent cycles of light")),
    6: EffectInfo("kaleidoscope", tr("Each key cycles through colors at a different phase")),
    7: EffectInfo("breathe", tr("All selected keys brighten and dim in sync")),
    8: EffectInfo("rainbow", tr("All selected keys change hue together")),
    9: EffectInfo("outwards", tr("Rings spread from the center of the keyboard")),
    10: EffectInfo("scroll", tr("Light moves up or down the rows")),
    11: EffectInfo("wave", tr("A curved wave moves across the selected keys")),
    12: EffectInfo("spin", tr("A beam rotates around the center of the keyboard")),
    13: EffectInfo(
        "burst", tr("A flash spreads from the pressed key to nearby keys with this effect")
    ),
    14: EffectInfo("beam", tr("Light travels along the column of the pressed key")),
    15: EffectInfo("ripple", tr("Two rings spread across keys with this effect")),
    16: EffectInfo("flow", tr("Light flows from left to right or in reverse")),
    17: EffectInfo("pulse", tr("Two quick pulses in time")),
    18: EffectInfo("diagonal", tr("Light moves diagonally")),
    19: EffectInfo("pendulum", tr("A band of light moves back and forth")),
}


class EffectGallery(QHBoxLayout):
    def __init__(self, pick: Callable[[int], None]):
        super().__init__()
        self.setContentsMargins(0, 0, 0, 0)
        self.narrow = False
        self.buttons: dict[int, QPushButton] = {}
        self.columns = []
        for title, modes, stretch in COLUMNS:
            column = col(gap=4)
            self.columns.append(column)
            column.addWidget(label(title, "category"))
            for mode in modes:
                item = button(SHORT[mode], partial(pick, mode), "mode")
                item.setCheckable(True)
                item.setAccessibleName(TITLES[mode])
                item.setToolTip(EFFECT_INFO[mode].tooltip)
                item.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
                item.setIconSize(QSize(17, 17))
                self.buttons[mode] = item
                column.addWidget(item, 1)
            self.addLayout(column, stretch)

    def adapt(self, narrow: bool, compact: bool) -> None:
        self.narrow = narrow
        self.setSpacing(5 if narrow else 7)
        for column in self.columns:
            column.setSpacing(2 if compact else 4)
        for item in self.buttons.values():
            repolish(item)
        self.refresh_icons()

    def refresh_icons(self) -> None:
        for mode, item in self.buttons.items():
            if self.narrow:
                if not item.icon().isNull():
                    item.setIcon(QIcon())
                continue
            role = "focus" if item.isChecked() else "subtle"
            symbol = icon(EFFECT_INFO[mode].symbol, colors[role], 17)
            if item.icon().cacheKey() != symbol.cacheKey():
                item.setIcon(symbol)

    def select(self, selected: int | None, *, only_fn: bool) -> None:
        for mode, item in self.buttons.items():
            item.setChecked(mode == selected)
            blocked = only_fn and mode in REACTIVE
            item.setEnabled(not blocked)
            item.setToolTip(
                tr("The keyboard does not report Fn presses separately")
                if blocked
                else EFFECT_INFO[mode].tooltip
            )
        self.refresh_icons()
