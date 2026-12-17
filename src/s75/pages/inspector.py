import re
from dataclasses import replace

from PySide6.QtCore import (
    QEvent,
    QSignalBlocker,
    QSize,
    Qt,
    QTimer,
)
from PySide6.QtGui import QColor, QIcon
from PySide6.QtWidgets import (
    QColorDialog,
    QFrame,
    QMenu,
    QSizePolicy,
    QStackedWidget,
    QWidget,
)

from s75.i18n import tr
from s75.layout import FN, KEYS
from s75.rgb.palette import MAX_COLORS, next_color, reordered
from s75.rgb.scene import DIRECTIONAL, DIRECTIONS, NAMES, REACTIVE, KeyEffect
from s75.widgets.colors import DEFAULT_COLOR, SWATCHES, HexField, Hue, Swatch, Track
from s75.widgets.common import button, col, label, row, rule
from s75.widgets.icons import icon
from s75.widgets.stops import StopBar, add_button
from s75.widgets.theme import colors, set_symbol

GROUPS = {
    tr("All"): frozenset(KEYS),
    "WASD": frozenset((39, 56, 57, 58)),
    tr("Arrows"): frozenset((99, 100, 101, 102)),
    "F1–F12": frozenset(range(2, 14)),
}
COLUMNS = (
    (tr("Light"), (1, 7, 4, 17, 0)),
    (tr("Colors"), (6, 8, 16, 11, 5)),
    (tr("Motion"), (9, 10, 12, 18, 19)),
    (tr("On press"), (2, 3, 13, 14, 15)),
)
TITLES = {**NAMES, 0: tr("Off"), 1: tr("Solid color")}
SHORT = {**TITLES, 2: tr("Flash"), 3: tr("Fade out")}
GLYPHS = [
    "off",
    "sun",
    "flash",
    "fade",
    "glint",
    "flutter",
    "kaleidoscope",
    "breathe",
    "rainbow",
    "outwards",
    "scroll",
    "wave",
    "spin",
    "burst",
    "beam",
    "ripple",
    "flow",
    "pulse",
    "diagonal",
    "pendulum",
]
TOOLTIPS = [
    tr("Turn off the selected keys"),
    tr("One steady color"),
    tr("Lights up on press, then fades"),
    tr("Dims on press, then lights up again"),
    tr("Brief flashes at random intervals"),
    tr("Gentle, independent cycles of light"),
    tr("Each key cycles through colors at a different phase"),
    tr("All selected keys brighten and dim in sync"),
    tr("All selected keys change hue together"),
    tr("Rings spread from the center of the keyboard"),
    tr("Light moves up or down the rows"),
    tr("A curved wave moves across the selected keys"),
    tr("A beam rotates around the center of the keyboard"),
    tr("A flash spreads from the pressed key to nearby keys with this effect"),
    tr("Light travels along the column of the pressed key"),
    tr("Two rings spread across keys with this effect"),
    tr("Light flows from left to right or in reverse"),
    tr("Two quick pulses in time"),
    tr("Light moves diagonally"),
    tr("A band of light moves back and forth"),
]


def _common(values):
    values = set(values)
    return values.pop() if len(values) == 1 else None


def _hex(rgb):
    return QColor(*rgb).name().upper()


def _mode(color, fx):
    return fx.mode if fx else int(color is not None)


def _scheme(fx):
    return 2 if fx.rainbow else int(fx.secondary is not None)


class KeyEditor(QFrame):
    def __init__(self, lights):
        super().__init__()
        self.lights = lights
        self.selection = frozenset()
        self.copied = None
        self.default_color = DEFAULT_COLOR
        self.target = 0
        self.extended = False
        self.refresh_icons()
        self._compact = None
        self._narrow = None
        self.setObjectName("keyEditor")
        self.root = col(self, 12, 8)
        self.root.addLayout(self._toolbar())
        self.root.addWidget(rule())
        self.stack = QStackedWidget()
        self.stack.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.welcome = self._welcome()
        self.stack.addWidget(self.welcome)
        self.inspector = QWidget()
        self.content = row(self.inspector, gap=14)
        self.content.addLayout(self._gallery(), 1)
        self.content.addWidget(rule(True))
        self.settings = self._settings()
        self.content.addWidget(self.settings)
        self.stack.addWidget(self.inspector)
        self.root.addWidget(self.stack, 1)
        self._adapt(False, False)
        self.refresh()

    def refresh_icons(self):
        self.icons = {
            (mode, active): icon(symbol, colors["focus" if active else "subtle"], 17)
            for mode, symbol in enumerate(GLYPHS)
            for active in (True, False)
        }
        if hasattr(self, "modes") and not self._narrow:
            for mode, item in self.modes.items():
                item.setIcon(self.icons[mode, item.isChecked()])

    def _toolbar(self):
        bar = row(gap=5)
        self.badge = label("", "badge")
        self.badge.setAlignment(Qt.AlignCenter)
        self.badge.setMinimumWidth(32)
        bar.addWidget(self.badge)
        bar.addSpacing(3)
        self.summary = label("", "assignment")
        self.summary.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        bar.addWidget(self.summary, 1)
        self.choose = label(tr("Select"), "muted")
        bar.addWidget(self.choose)
        bar.addSpacing(2)
        self.groups = {}
        for title, keys in GROUPS.items():
            b = button(
                title, lambda s=keys: self.select(s), "chip", tip=tr("Select ") + title
            )
            b.setCheckable(True)
            self.groups[title] = b
            bar.addWidget(b)
        bar.addSpacing(5)
        bar.addWidget(rule(True))
        self.copy_button = button(
            "", self.copy, "small", "copy", tr("Copy key settings  ·  Ctrl+C")
        )
        self.copy_feedback = QTimer(self)
        self.copy_feedback.setSingleShot(True)
        self.copy_feedback.timeout.connect(lambda: set_symbol(self.copy_button, "copy"))
        self.paste_button = button(
            "", self.paste, "small", "paste", tr("Paste settings  ·  Ctrl+V")
        )
        self.back = button("", self.lights.undo, "small", "undo", tr("Undo  ·  Ctrl+Z"))
        self.forward = button(
            "", self.lights.redo, "small", "redo", tr("Redo  ·  Ctrl+Shift+Z")
        )
        self.more = button("", self.menu, "small", "more", tr("More actions"))
        self.actions = [
            self.copy_button,
            self.paste_button,
            self.back,
            self.forward,
            self.more,
        ]
        for b in self.actions:
            bar.addWidget(b)
        return bar

    def _welcome(self):
        w = QWidget()
        layout = row(w, gap=24)
        layout.setContentsMargins(15, 0, 15, 0)
        left = col(gap=8)
        left.addStretch()
        title = label(tr("Click a key on the keyboard"))
        title.setStyleSheet("font-size:19px; font-weight:650;")
        left.addWidget(title)
        left.addWidget(label(tr("Choose a solid color or one of 18 effects."), "muted", True))
        left.addSpacing(4)
        left.addWidget(
            label(
                tr("To select a group, hold Ctrl or drag across the keys."),
                "muted",
                True,
            )
        )
        left.addStretch()
        layout.addLayout(left, 6)
        divider = rule(True)
        divider.setMaximumHeight(116)
        layout.addWidget(divider)
        right = col(gap=8)
        self.intro_title = label("", "section")
        self.intro_text = label("", "muted", True)
        self.intro_action = button("", self._start, "example", "play")
        self.intro_action.setFixedHeight(31)
        right.addStretch()
        right.addWidget(self.intro_title)
        right.addWidget(self.intro_text)
        right.addWidget(self.intro_action, 0, Qt.AlignLeft)
        right.addStretch()
        layout.addLayout(right, 4)
        return w

    def _start(self):
        if self.lights.colors:
            self.select(self.lights.colors)
        else:
            self.lights.mix_example()

    def _gallery(self):
        self.modes = {}
        self.columns = []
        self.gallery = row(gap=7)
        for title, items in COLUMNS:
            c = col(gap=4)
            self.columns.append(c)
            c.addWidget(label(title, "category"))
            for mode in items:
                b = button(SHORT[mode], lambda m=mode: self.pick_mode(m), "mode")
                b.setCheckable(True)
                b.setAccessibleName(TITLES[mode])
                b.setToolTip(TOOLTIPS[mode])
                b.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
                b.setIconSize(QSize(17, 17))
                self.modes[mode] = b
                c.addWidget(b, 1)
            self.gallery.addLayout(c, 12 if items[0] == 1 else 10)
        return self.gallery

    def _settings(self):
        w = QWidget()
        self.options = col(w, gap=6)
        self.option_title = label(tr("Key color"), "section")
        self.options.addWidget(self.option_title)
        self.schemes = QWidget()
        h = row(self.schemes, gap=4)
        self.color_modes = []
        for i, caption in enumerate((tr("One color"), tr("2–8 colors"), tr("Rainbow"))):
            b = button(caption, lambda i=i: self.pick_scheme(i), "chip")
            b.setCheckable(True)
            b.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
            self.color_modes.append(b)
            h.addWidget(b, 10 if i != 2 else 8)
        self.options.addWidget(self.schemes)
        self.swatches = []
        self.quick = QWidget()
        colors = row(self.quick, gap=1)
        for value in SWATCHES:
            b = Swatch(value, value)
            b.clicked.connect(lambda _, v=value: self.set_color(v))
            self.swatches.append(b)
            colors.addWidget(b, 1)
        self.add_color_button = add_button()
        self.add_color_button.clicked.connect(self.add_color)
        colors.addWidget(self.add_color_button)
        self.options.addWidget(self.quick)
        self.bar = StopBar()
        self.bar.selected.connect(self.pick_target)
        self.bar.added.connect(self.add_color)
        self.bar.removed.connect(self.remove_color)
        self.bar.moved.connect(self.move_color)
        self.bar.hide()
        self.options.addWidget(self.bar)
        self.hue = Hue()
        self.hue.sliderPressed.connect(self.lights.begin_slider_edit)
        self.hue.sliderReleased.connect(self.lights.end_slider_edit)
        self.hue.picked.connect(lambda v: self.set_color(QColor.fromHsv(v, 212, 255).name()))
        self.options.addWidget(self.hue)
        custom = row(gap=5)
        self.targets = []
        self.fields = []
        self.stops = []
        for n in range(2):
            box = QFrame()
            box.setObjectName("stop")
            content = row(box, gap=2)
            content.setContentsMargins(2, 0, 3, 0)
            b = Swatch(None, tr("First color") if n == 0 else tr("Second color"))
            b.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
            b.clicked.connect(
                lambda _, n=n: self.dialog() if self.extended else self.pick_target(n)
            )
            b.setCheckable(False)
            self.targets.append(b)
            content.addWidget(b)
            field = HexField()
            field.setObjectName("keyHex")
            field.setAccessibleName(
                tr("First HEX color") if n == 0 else tr("Second HEX color")
            )
            field.setMaxLength(7)
            field.setMinimumWidth(61)
            field.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
            field.editingFinished.connect(lambda n=n: self.from_text(n))
            field.installEventFilter(self)
            self.fields.append(field)
            content.addWidget(field, 1)
            self.stops.append(box)
            custom.addWidget(box, 1)
        self.picker = button(
            tr("Palette"), self.dialog, "chip", "palette", tr("Open color picker")
        )
        custom.addWidget(self.picker)
        self.options.addLayout(custom)
        self.note = label("", "muted", True)
        self.options.addWidget(self.note, 1)
        self.motion = QWidget()
        motion = row(self.motion, gap=10)
        levels = col(gap=1)
        title = row()
        title.addWidget(label(tr("Speed")))
        title.addStretch()
        self.speed_value = label("", "good")
        title.addWidget(self.speed_value)
        levels.addLayout(title)
        self.speed = Track(5, tr("Effect speed"))
        self.speed.setMinimumHeight(18)
        self.speed.sliderPressed.connect(self.lights.begin_slider_edit)
        self.speed.sliderReleased.connect(self.lights.end_slider_edit)
        self.speed.picked.connect(self.set_speed)
        levels.addWidget(self.speed)
        motion.addLayout(levels, 1)
        self.directions = []
        for i, glyph in enumerate(("left", "right", "up", "down")):
            b = button("", lambda i=i: self.set_direction(i), "chip", glyph, DIRECTIONS[i])
            b.setCheckable(True)
            b.setIconSize(QSize(18, 18))
            b.setFixedSize(33, 30)
            self.directions.append(b)
            motion.addWidget(b)
        self.options.addWidget(self.motion, 1)
        return w

    def _adapt(self, narrow, compact):
        if self._compact == compact and self._narrow == narrow:
            return
        self._compact = compact
        self._narrow = narrow
        self.setProperty("narrow", narrow)
        self.choose.setVisible(not narrow)
        self.root.setContentsMargins(
            10 if narrow else 14,
            7 if compact else 11,
            10 if narrow else 14,
            7 if compact else 11,
        )
        self.root.setSpacing(5 if compact else 8)
        self.content.setSpacing(9 if narrow else 14)
        self.gallery.setSpacing(5 if narrow else 7)
        self.options.setSpacing(4 if compact else 7)
        for c in self.columns:
            c.setSpacing(2 if compact else 4)
        height = 26 if compact else 30
        for b in self.actions:
            b.setFixedSize(height + 1, height)
        for b in [
            self.badge,
            *self.groups.values(),
            self.schemes,
            *self.stops,
            self.picker,
        ]:
            b.setFixedHeight(height)
        for b in self.swatches:
            b.setFixedHeight(26 if compact else 32)
        self.hue.setFixedHeight(16 if compact else 18)
        self.bar.setFixedHeight(height)
        self.add_color_button.setFixedHeight(height)
        for b in self.targets:
            b.setFixedSize(height - 4, height - 4)
        for b in [
            self.summary,
            *self.groups.values(),
            *self.modes.values(),
            *self.color_modes,
            self.picker,
        ]:
            b.style().unpolish(b)
            b.style().polish(b)
        for m, b in self.modes.items():
            b.setIcon(self.icons[m, b.isChecked()] if not narrow else QIcon())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._adapt(self.width() < 936, self.height() < 246)
        self.settings.setFixedWidth(min(355, max(258, round(self.width() * 0.305))))

    def _values(self):
        return [
            (self.lights.colors.get(i), self.lights.effects.get(i)) for i in self.selection
        ]

    def select(self, keys):
        if self.lights.previewing or self.lights.zone != 1:
            return
        self.selection = frozenset(keys)
        self.target = 0
        self.refresh()
        if self.lights.running:
            self.lights.setFocus(Qt.MouseFocusReason)
        else:
            self.lights.preview_presses(self.selection)

    def refresh(self):
        lights = self.lights
        lights.board.selection = self.selection if lights.zone == 1 else frozenset()
        lights.board.update()
        for title, b in self.groups.items():
            b.setChecked(self.selection == GROUPS[title])
        self.back.setEnabled(bool(lights.history))
        self.forward.setEnabled(bool(lights.future))
        values = self._values()
        same = _common(values)
        self.copy_button.setEnabled(bool(self.selection and same and same[0] is not None))
        self.paste_button.setEnabled(bool(self.selection and self.copied))
        self.stack.setCurrentWidget(self.inspector if values else self.welcome)
        self.badge.setVisible(bool(values))
        if not values:
            self.summary.setText(tr("Per-key lighting"))
            if lights.colors:
                self.intro_title.setText(
                    tr(
                        "{count} of {total} keys configured",
                        count=len(lights.colors),
                        total=len(KEYS),
                    )
                )
                self.intro_text.setText(
                    tr(
                        "Animated keys — {animated}. Static keys — {static}.",
                        animated=len(lights.effects),
                        static=len(lights.colors) - len(lights.effects),
                    )
                )
                self.intro_action.setText(tr("Select configured keys"))
            else:
                self.intro_title.setText(tr("Sample layout"))
                self.intro_text.setText(
                    tr("Kaleidoscope on F1–F12, flashes on WASD and a rainbow flow.")
                )
                self.intro_action.setText(tr("Open example"))
            return
        mode = _common(_mode(c, fx) for c, fx in values)
        self.badge.setText(
            KEYS[next(iter(self.selection))][0] if len(values) == 1 else f"× {len(values)}"
        )
        self.badge.setToolTip(", ".join(KEYS[i][0] for i in KEYS if i in self.selection))
        self.summary.setText(TITLES.get(mode, tr("Mixed effects")))
        for m, b in self.modes.items():
            checked = m == mode
            b.setChecked(checked)
            if not self._narrow and b.icon().cacheKey() != self.icons[m, checked].cacheKey():
                b.setIcon(self.icons[m, checked])
            blocked = self.selection == {FN} and m in REACTIVE
            b.setEnabled(not blocked)
            b.setToolTip(
                tr("The keyboard does not report Fn presses separately")
                if blocked
                else TOOLTIPS[m]
            )
        animated = [fx for _, fx in values if fx]
        only_motion = len(animated) == len(values)
        self.schemes.setVisible(only_motion)
        self.motion.setVisible(only_motion)
        self.option_title.setVisible(not only_motion)
        self.option_title.setText(tr("Key colors") if len(values) > 1 else tr("Key color"))
        self.note.setVisible(not only_motion)
        if mode == 0:
            self.note.setText(tr("Choose a color to turn on solid lighting."))
        elif mode is None:
            self.note.setText(tr("Change the entire group’s color and keep its effects."))
        else:
            self.note.setText(tr("Pick a hue on the strip or enter a HEX code."))
        scheme = _common(_scheme(fx) for fx in animated) if only_motion else 0
        length = _common(len(fx.additional) + 1 for fx in animated) if only_motion else None
        if scheme == 1 and length is None:
            scheme = None
        for n, b in enumerate(self.color_modes):
            b.setChecked(scheme == n)
        if scheme != 1 or self.target >= (length or 1):
            self.target = 0
        self.extended = scheme == 1 and length > 2
        if only_motion:
            speed = _common(fx.speed for fx in animated)
            self.speed_value.setText(f"{speed} / 5" if speed is not None else tr("Mixed"))
            with QSignalBlocker(self.speed):
                self.speed.setValue(3 if speed is None else speed)
            direction = _common(fx.direction for fx in animated)
            for i, b in enumerate(self.directions):
                b.setVisible(mode in DIRECTIONAL and (i >= 2) == (mode == 10))
                b.setChecked(i == direction)
        self._show_colors(values, scheme)

    @property
    def hex(self):
        return self.fields[0 if self.extended else self.target]

    def _show_colors(self, values, scheme):
        duo = scheme == 1 and not self.extended
        self.quick.setVisible(not self.extended)
        self.add_color_button.setVisible(duo)
        self.bar.setVisible(self.extended)
        self.stops[1].setVisible(duo)
        self.picker.setText("" if duo else tr("Palette"))
        channels = [{c for c, _ in values}, {fx.secondary for _, fx in values if fx}]
        common = [_common(channel) for channel in channels]
        if self.extended:
            palettes = [(c, *fx.additional) for c, fx in values]
            shared = tuple(_common(stops) for stops in zip(*palettes, strict=True))
            self.bar.display(shared, self.target)
            common = [shared[self.target], None]
        active = common[0 if self.extended else self.target] if scheme in (0, 1) else None
        for n, (box, target, field) in enumerate(
            zip(self.stops, self.targets, self.fields, strict=True)
        ):
            color = common[n] if scheme in (0, 1) else None
            target.value = _hex(color) if color is not None else None
            current = duo and n == self.target
            if box.property("current") != current:
                box.setProperty("current", current)
                box.style().unpolish(box)
                box.style().polish(box)
                box.update()
            tip = (
                (tr("First color") if n == 0 else tr("Second color"))
                if duo
                else tr("Open color picker")
            )
            target.setToolTip(tip)
            target.setAccessibleName(tip)
            target.update()
            field.setPlaceholderText(
                tr("Varies")
                if scheme is None or (scheme != 2 and len(channels[n]) > 1)
                else "#RRGGBB"
            )
            text = _hex(color) if color is not None else ""
            if field.text() != text or field.isModified():
                field.setText(text)
                field.setModified(False)
        for b in self.swatches:
            b.setChecked(active is not None and _hex(active) == b.value)
        self.hue.show_color(active)

    def eventFilter(self, obj, event):
        if (
            not self.extended
            and obj in self.fields
            and event.type() == QEvent.FocusIn
            and self.selection
        ):
            self.target = self.fields.index(obj)
            if not self.stops[self.target].isHidden():
                self.refresh()
        return super().eventFilter(obj, event)

    def _edit(self, transform):
        if not self.selection or self.lights.previewing or self.lights.zone != 1:
            return
        updates = {}
        for i in self.selection:
            values = self.lights.colors.get(i), self.lights.effects.get(i)
            updates[i] = transform(*values)
        self.lights.update_keys(updates)
        if self.lights.running and not (self.hue.isSliderDown() or self.speed.isSliderDown()):
            self.lights.setFocus(Qt.MouseFocusReason)

    def pick_mode(self, mode):
        self.target = 0

        def change(color, fx):
            if mode == 0:
                return None, None
            if mode == 1:
                return color or self.default_color, None
            if fx and fx.mode == mode:
                return color, fx
            speed = fx.speed if fx else 3
            direction = 2 if mode == 10 else 0
            if (
                fx
                and fx.mode in DIRECTIONAL
                and mode in DIRECTIONAL
                and fx.mode != 10
                and mode != 10
            ):
                direction = fx.direction

            if fx is None and color == (0, 0, 0):
                color = None
            rainbow = fx.rainbow if fx else color is None and mode in (6, 8, 16)
            return color or self.default_color, KeyEffect(
                mode,
                speed,
                rainbow,
                direction,
                fx.secondary if fx else None,
                fx.extra if fx else (),
            )

        self._edit(change)

    def pick_scheme(self, index):
        lengths = {len(fx.additional) for _, fx in self._values() if fx}
        keep = index == 1 and len(lengths) == 1
        self.target = int(index == 1)

        def change(color, fx):
            if fx is None:
                return color, fx
            second = None
            if index == 1:
                alt = (158, 131, 255)
                second = fx.secondary or (DEFAULT_COLOR if color == alt else alt)
            return color, replace(
                fx, rainbow=index == 2, secondary=second, extra=fx.extra if keep else ()
            )

        self._edit(change)

    def add_color(self):
        values = self._values()
        if not values or not all(fx and fx.secondary for _, fx in values):
            return
        count = _common(len(fx.additional) + 1 for _, fx in values)
        if count is None or count >= MAX_COLORS:
            return
        self.target = count

        def add(primary, fx):
            colors = (primary, *fx.additional)
            return primary, fx.with_colors((*colors, next_color(colors)))

        self._edit(add)

    def move_color(self, source, target):
        if not self.extended:
            return
        self.target = target

        def move(primary, fx):
            stops = reordered((primary, *fx.additional), source, target)
            return stops[0], fx.with_colors(stops)

        self._edit(move)

    def remove_color(self):
        if not self.extended:
            return
        index = self.target
        self.target = max(0, index - 1)

        def remove(primary, fx):
            stops = (primary, *fx.additional)
            stops = stops[:index] + stops[index + 1 :]
            return stops[0], fx.with_colors(stops)

        self._edit(remove)

    def pick_target(self, n):
        if not self.extended and self.stops[1].isHidden():
            self.dialog()
        else:
            self.target = n
            self.refresh()

    def set_color(self, text):
        color = QColor(text).getRgb()[:3]
        if self.target == 0 and any(color):
            self.default_color = color

        def change(old, fx):
            if self.target and fx is not None and fx.secondary is not None:
                stops = [old, *fx.additional]
                stops[self.target] = color
                return old, fx.with_colors(tuple(stops))
            return color, replace(fx, rainbow=False) if fx else None

        self._edit(change)

    def dialog(self):
        initial = self.targets[0 if self.extended else self.target].value or _hex(
            self.default_color
        )
        c = QColorDialog.getColor(QColor(initial), self, tr("Lighting color"))
        if c.isValid():
            self.set_color(c.name())

    def from_text(self, n):
        if not self.fields[n].isModified():
            return
        if not self.extended:
            self.target = n
        value = self.fields[n].text().strip()
        if re.fullmatch("#?[0-9a-fA-F]{6}", value):
            self.set_color("#" + value.lstrip("#"))
        else:
            self.hex.setToolTip(tr("Enter six HEX digits, for example #00DDFF"))
            self.refresh()

    def set_speed(self, speed):
        self._edit(lambda c, fx: (c, replace(fx, speed=speed) if fx else None))

    def set_direction(self, direction):
        self._edit(
            lambda c, fx: (
                c,
                replace(fx, direction=direction)
                if fx and fx.mode in DIRECTIONAL and (direction >= 2) == (fx.mode == 10)
                else fx,
            )
        )

    def copy(self):
        if self.copy_button.isEnabled():
            self.copied = _common(self._values())
            set_symbol(self.copy_button, "check", "focus")
            self.copy_feedback.start(1100)
            source = self.badge.text() if len(self.selection) == 1 else tr("selected keys")
            self.paste_button.setToolTip(
                tr("Paste settings from {source}  ·  Ctrl+V", source=source)
            )
            self.paste_button.setEnabled(True)

    def paste(self):
        if self.copied:
            self.target = 0
            self._edit(lambda *_: self.copied)

    def menu(self, pos=None):
        menu = QMenu(self)
        if self.selection:
            menu.addAction(tr("Copy settings"), self.copy).setEnabled(
                self.copy_button.isEnabled()
            )
            menu.addAction(tr("Paste settings"), self.paste).setEnabled(
                self.paste_button.isEnabled()
            )
            modes = {_mode(c, fx) for c, fx in self._values()}
            if len(modes) == 1:
                mode = modes.pop()
                ids = {
                    i
                    for i in KEYS
                    if _mode(self.lights.colors.get(i), self.lights.effects.get(i)) == mode
                }
                menu.addAction(
                    tr("Select all with the same effect"), lambda: self.select(ids)
                )
            menu.addAction(tr("Deselect"), lambda: self.select(()))
            menu.addAction(tr("Turn selection off"), lambda: self.pick_mode(0))
            menu.addSeparator()
        menu.addAction(tr("Apply gradient to all keys"), self.lights.gradient)
        menu.addAction(tr("Clear the entire layout"), self.lights.clear_all).setEnabled(
            bool(self.lights.colors)
        )
        menu.exec(
            pos if pos is not None else self.more.mapToGlobal(self.more.rect().bottomLeft())
        )
        menu.deleteLater()
