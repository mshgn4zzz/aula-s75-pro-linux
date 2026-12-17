from dataclasses import replace

from PySide6.QtCore import (
    QSignalBlocker,
    QSize,
    Qt,
    QTimer,
)
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QFrame,
    QMenu,
    QSizePolicy,
    QStackedWidget,
    QWidget,
)

from s75.i18n import tr
from s75.layout import FN, KEYS
from s75.rgb.palette import (
    GARLAND_COLORS,
    MAX_COLORS,
    Palette,
    expand_palette,
    next_color,
    reordered,
)
from s75.rgb.scene import DIRECTIONAL, DIRECTIONS, REACTIVE, KeyEffect
from s75.widgets.colors import DEFAULT_COLOR, Track
from s75.widgets.common import button, col, label, row, rule
from s75.widgets.gallery import TITLES, EffectGallery
from s75.widgets.picker import ColorControls
from s75.widgets.theme import set_symbol

GROUPS = {
    tr("All"): frozenset(KEYS),
    "WASD": frozenset((39, 56, 57, 58)),
    tr("Arrows"): frozenset((99, 100, 101, 102)),
    "F1–F12": frozenset(range(2, 14)),
}


def _common(values):
    values = set(values)
    return values.pop() if len(values) == 1 else None


def _mode(color, fx):
    return fx.mode if fx else int(color is not None)


def _scheme(fx):
    return 2 if fx.rainbow else int(fx.secondary is not None)


class KeyEditor(QFrame):
    def __init__(self, lights):
        super().__init__()
        self.lights = lights
        self.selection: frozenset[int] = frozenset()
        self.copied = None
        self.default_color = DEFAULT_COLOR
        self.target = 0
        self.count = 1
        self.saved_colors: dict[int, Palette] = {}
        self._compact = None
        self._narrow = None
        self.setObjectName("keyEditor")
        self.root = col(self, 12, 8)
        self.root.addLayout(self._toolbar())
        self.root.addWidget(rule())
        self.stack = QStackedWidget()
        self.stack.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.welcome = self._welcome()
        self.stack.addWidget(self.welcome)
        self.inspector = QWidget()
        self.content = row(self.inspector, gap=14)
        self.gallery = EffectGallery(self.pick_mode)
        self.content.addLayout(self.gallery, 1)
        self.content.addWidget(rule(True))
        self.settings = self._settings()
        self.content.addWidget(self.settings)
        self.stack.addWidget(self.inspector)
        self.root.addWidget(self.stack, 1)
        self._adapt(False, False)
        self.refresh()

    def _toolbar(self):
        bar = row(gap=5)
        self.badge = label("", "badge")
        self.badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.badge.setMinimumWidth(32)
        bar.addWidget(self.badge)
        bar.addSpacing(3)
        self.summary = label("", "assignment")
        self.summary.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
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
        self.edit_actions = [
            self.copy_button,
            self.paste_button,
            self.back,
            self.forward,
            self.more,
        ]
        for b in self.edit_actions:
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
        left.addWidget(
            label(
                tr("Choose a steady color, a palette of 2–8 colors or a rainbow."),
                "muted",
                True,
            )
        )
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
        right.addWidget(self.intro_action, 0, Qt.AlignmentFlag.AlignLeft)
        right.addStretch()
        layout.addLayout(right, 4)
        return w

    def _start(self):
        if self.lights.colors:
            self.select(self.lights.colors)
        else:
            self.lights.mix_example()

    def _settings(self):
        w = QWidget()
        self.options = col(w, gap=6)
        self.schemes = QWidget()
        self.schemes.setObjectName("schemes")
        h = row(self.schemes, gap=4)
        self.color_modes = []
        for i, caption in enumerate((tr("One color"), tr("2–8 colors"), tr("Rainbow"))):
            b = button(caption, lambda i=i: self.pick_scheme(i), "chip")
            b.setCheckable(True)
            b.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
            self.color_modes.append(b)
            h.addWidget(b, (10, 11, 8)[i])
        self.options.addWidget(self.schemes)
        self.picker = ColorControls()
        self.picker.chosen.connect(self.set_color)
        self.picker.bar.selected.connect(self.pick_target)
        self.picker.bar.added.connect(self.add_color)
        self.picker.bar.removed.connect(self.remove_color)
        self.picker.bar.moved.connect(self.move_color)
        self.picker.hue.sliderPressed.connect(self.lights.begin_slider_edit)
        self.picker.hue.sliderReleased.connect(self.lights.end_slider_edit)
        self.options.addWidget(self.picker)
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
        self.gallery.adapt(narrow, compact)
        self.options.setSpacing(4 if compact else 7)
        height = 26 if compact else 30
        for b in self.edit_actions:
            b.setFixedSize(height + 1, height)
        for b in [self.badge, *self.groups.values(), self.schemes]:
            b.setFixedHeight(height)
        self.picker.adapt(compact)
        for b in [
            self.summary,
            *self.groups.values(),
            *self.color_modes,
            self.picker.edit,
        ]:
            b.style().unpolish(b)
            b.style().polish(b)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._adapt(self.width() < 936, self.height() < 246)
        self.settings.setFixedWidth(min(355, max(258, round(self.width() * 0.305))))

    def _palette_keys(self):
        effects = self.lights.effects
        if FN in self.selection and FN not in effects and len(self.selection) > 1:
            others = self.selection - {FN}
            if all(key in effects and effects[key].mode in REACTIVE for key in others):
                return others
        return self.selection

    def _values(self, keys=None):
        return [
            (self.lights.colors.get(i), self.lights.effects.get(i))
            for i in (self.selection if keys is None else keys)
        ]

    def select(self, keys):
        if self.lights.previewing or self.lights.zone != 1:
            return
        selection = frozenset(keys)
        if selection != self.selection:
            self.saved_colors.clear()
        self.selection = selection
        self.target = 0
        self.refresh()
        self.lights.update_hint()
        if self.lights.running:
            self.lights.setFocus(Qt.FocusReason.MouseFocusReason)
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
        self.badge.setText(
            KEYS[next(iter(self.selection))][0] if len(values) == 1 else f"× {len(values)}"
        )
        self.badge.setToolTip(", ".join(KEYS[i][0] for i in KEYS if i in self.selection))
        palette_keys = self._palette_keys()
        if palette_keys != self.selection:
            values = self._values(palette_keys)
        mode = _common(_mode(c, fx) for c, fx in values)
        title = TITLES.get(mode, tr("Mixed effects"))
        if palette_keys != self.selection:
            title = tr("{effect} · palette excludes Fn", effect=title)
        self.summary.setText(title)
        self.gallery.select(mode, only_fn=self.selection == {FN})
        animated = [fx for _, fx in values if fx]
        only_motion = len(animated) == len(values)
        self.motion.setVisible(only_motion)
        self.note.setVisible(not only_motion)
        self.note.setText(
            tr(
                "Choose 2–8 colors to start a smooth Spectrum cycle. Pick another effect on the left."
            )
            if not animated
            else tr(
                "Each animated key keeps its effect. Static keys will cycle through the palette."
            )
        )
        scheme = _common(_scheme(fx) if fx else 0 for _, fx in values)
        length = _common(len(fx.additional) + 1 for fx in animated) if only_motion else None
        if scheme == 1 and length is None:
            scheme = None
        for n, b in enumerate(self.color_modes):
            b.setChecked(scheme == n)
        if scheme != 1 or self.target >= (length or 1):
            self.target = 0
        self.count = length if scheme == 1 and length is not None else 1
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

    def _show_colors(self, values, scheme):
        self.picker.fallback = self.default_color
        if scheme == 1:
            palettes = [(c, *fx.additional) for c, fx in values]
            shared = tuple(_common(stops) for stops in zip(*palettes, strict=True))
            self.picker.display(None, shared, self.target)
            return
        colors = {color for color, _ in values}
        active = _common(colors) if scheme == 0 else None
        self.picker.display(active, mixed=scheme is None or (scheme == 0 and len(colors) > 1))

    def _apply(self, updates):
        if not self.selection or self.lights.previewing or self.lights.zone != 1:
            return
        self.lights.update_keys(updates)
        if self.lights.running and not (
            self.picker.hue.isSliderDown() or self.speed.isSliderDown()
        ):
            self.lights.setFocus(Qt.FocusReason.MouseFocusReason)

    def _edit(self, transform, keys=None):
        self._apply(
            {
                i: transform(self.lights.colors.get(i), self.lights.effects.get(i))
                for i in (self.selection if keys is None else keys)
            }
        )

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
        if not self.selection or self.lights.previewing or self.lights.zone != 1:
            return
        lights = self.lights
        palette_keys = self._palette_keys()
        skip_fn = palette_keys != self.selection
        if skip_fn:
            self.select(palette_keys)

        for key in self.selection:
            current = lights.effects.get(key)
            if current and current.secondary is not None:
                self.saved_colors[key] = current.additional
        count = max(2, 1 + max((len(p) for p in self.saved_colors.values()), default=0))
        if index == 1 and self.count < 2:
            self.target = 1
        updates = {}
        for key in self.selection:
            color = lights.colors.get(key)
            fx = lights.effects.get(key)
            if index == 1:
                primary = color or GARLAND_COLORS[0]
                stops = expand_palette(primary, self.saved_colors.get(key, ()), count)
                updates[key] = primary, (fx or KeyEffect(8)).with_colors(stops)
            elif index == 2:
                updates[key] = (
                    color or self.default_color,
                    replace(fx or KeyEffect(8), rainbow=True, secondary=None, extra=()),
                )
            else:
                solid = replace(fx, rainbow=False, secondary=None, extra=()) if fx else None
                updates[key] = color or self.default_color, solid
        self._apply(updates)
        if skip_fn:
            lights.host.message(tr("Skipped Fn. The keyboard does not report it separately."))

    def add_color(self):
        if not 2 <= self.count < MAX_COLORS:
            return
        self.target = self.count

        def add(primary, fx):
            colors = (primary, *fx.additional)
            return primary, fx.with_colors((*colors, next_color(colors)))

        self._edit(add, self._palette_keys())

    def move_color(self, source, target):
        if not (0 <= source < self.count and 0 <= target < self.count) or self.count < 2:
            return
        self.target = target

        def move(primary, fx):
            stops = reordered((primary, *fx.additional), source, target)
            return stops[0], fx.with_colors(stops)

        self._edit(move, self._palette_keys())

    def remove_color(self):
        if self.count <= 2:
            return
        index = self.target
        self.target = max(0, index - 1)

        def remove(primary, fx):
            stops = (primary, *fx.additional)
            stops = stops[:index] + stops[index + 1 :]
            return stops[0], fx.with_colors(stops)

        self._edit(remove, self._palette_keys())

    def pick_target(self, n):
        if 0 <= n < self.count:
            self.target = n
            self.refresh()

    def set_color(self, text):
        value = QColor(text)
        if not value.isValid():
            return
        color = (value.red(), value.green(), value.blue())
        if self.target == 0 and any(color):
            self.default_color = color

        def change(old, fx):
            if self.target and fx is not None and fx.secondary is not None:
                stops = [old, *fx.additional]
                stops[self.target] = color
                return old, fx.with_colors(tuple(stops))
            return color, replace(fx, rainbow=False) if fx else None

        self._edit(change, self._palette_keys())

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
