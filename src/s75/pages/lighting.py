import time
from functools import partial
from threading import Event

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QMenu,
    QStackedWidget,
    QWidget,
)

from s75 import background
from s75.device import radio
from s75.device.lighting import LightUpload
from s75.device.usb import Controller, read_colors
from s75.geometry import RECTS, W
from s75.i18n import tr
from s75.layout import FN, KEYS
from s75.pages.inspector import KeyEditor
from s75.pages.onboard import choose_onboard
from s75.pages.presets import PresetPanel
from s75.pages.still import choose_frame
from s75.rgb.names import BAR
from s75.rgb.palette import GARLAND, MAX_COLORS
from s75.rgb.player import MixPlayer
from s75.rgb.presets import gradient, studio_profile
from s75.rgb.profiles import DEFAULT, read_profile, rgb_profile, validate
from s75.rgb.scene import (
    REACTIVE,
    KeyEffect,
    Scene,
)
from s75.storage import DATA, Draft
from s75.widgets.board import Keyboard
from s75.widgets.colors import MasterLight
from s75.widgets.common import (
    Combo,
    button,
    col,
    confirm,
    export_file,
    import_file,
    label,
    panel,
    row,
    rule,
    tabs,
)
from s75.widgets.theme import set_symbol


class Lights(QWidget):
    def __init__(self, host):
        super().__init__()
        self.host = host
        self.stop_preview = Event()
        self.previewing = False
        self.preview_frames = []
        self.running = False
        self.player: MixPlayer | None = None
        self.playing_zone = 0
        self.zone = 0
        self.colors = {}
        self.effects = {}
        self.touches = {}
        self.scene = Scene({}, {}, 5)
        self.history = []
        self.future = []
        self.syncing = False
        self._slider_edit = False
        self._slider_recorded = False
        self._brightness = 5
        self.snapshot = None
        self.pending_frame = None
        self.started = time.monotonic()
        root = col(self, gap=10)
        head = row()
        controls, self.zones = tabs(
            self, [tr("Presets"), tr("Per key"), tr("Case lighting")], self.switch
        )
        head.addLayout(controls)
        head.addStretch()
        self.still = button(
            tr("Still frame"),
            self.freeze_frame,
            "quiet",
            "camera",
            tr("Choose one frame to store for wireless use. Live playback will stop."),
        )
        head.addWidget(self.still)
        self.read = button(
            tr("Read colors"),
            self.capture,
            "quiet",
            "read",
            tr("Capture the current lighting frame and open it in the per-key editor"),
        )
        head.addWidget(self.read)
        self.profiles = button(tr("Profiles"), style="quiet", glyph="open")
        self.profiles.clicked.connect(self.menu)
        self.profiles.setAccessibleName(tr("Profiles"))
        head.addWidget(self.profiles)
        root.addLayout(head)
        self.board = Keyboard()

        self.board.setMinimumHeight(158)
        self.board.multiselect = True
        root.addWidget(self.board, 1)
        self.tools = QStackedWidget()
        self.presets = PresetPanel()
        self.presets.changed.connect(self.changed)
        self.tools.addWidget(self.presets)
        self.paint_bright = MasterLight()
        self.paint_bright.slider.sliderPressed.connect(self.begin_slider_edit)
        self.paint_bright.slider.sliderReleased.connect(self.end_slider_edit)
        self.paint_bright.slider.valueChanged.connect(self.dimmer_changed)
        self.editor = KeyEditor(self)
        self.board.selectionChanged.connect(self.editor.select)
        self.board.clearRequested.connect(self.delete_selection)
        self.board.menuRequested.connect(self.editor.menu)
        self.tools.addWidget(self.editor)
        self.case_panel = self.bar_panel()
        self.tools.addWidget(self.case_panel)
        root.addWidget(self.tools)
        bottom = row(gap=10)
        bottom.addWidget(self.paint_bright)
        self.hint = label("", "muted", True)
        bottom.addWidget(self.hint, 1)
        self.onboard = button(
            tr("On keyboard"),
            self.save_onboard,
            "quiet",
            "save",
            tr("Keep the colors or a built-in effect after unplugging USB"),
        )
        bottom.addWidget(self.onboard)
        self.test = button(
            tr("Preview"),
            self.try_live,
            glyph="play",
            tip=tr("Try this effect for 3 seconds, then restore the previous lighting"),
        )
        bottom.addWidget(self.test)
        self.cancel_key = QShortcut(QKeySequence("Esc"), self.host)
        self.cancel_key.activated.connect(self.stop_preview.set)
        self.cancel_key.setEnabled(False)
        self.apply = button(tr("Apply"), self.commit, "primary", "check")
        bottom.addWidget(self.apply)
        root.addLayout(bottom)
        self.animation = QTimer(self)
        self.animation.setInterval(50)
        self.animation.timeout.connect(self.render_preview)
        self.autosave = QTimer(self)
        self.autosave.setSingleShot(True)
        self.autosave.setInterval(350)
        self.autosave.timeout.connect(self.save_draft)
        self.undo_key = QShortcut(QKeySequence.StandardKey.Undo, self)
        self.redo_key = QShortcut(QKeySequence.StandardKey.Redo, self)
        for shortcut, fn in ((self.undo_key, self.undo), (self.redo_key, self.redo)):
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(fn)
        self.restore()
        self.switch(0)

    def bar_panel(self):
        w, h = panel(True, 16, 20)
        a = col()
        a.addWidget(label(tr("Case mode"), "section"))
        self.bar = Combo(BAR)
        self.bar.setAccessibleName(tr("Case effect"))
        self.bar.currentIndexChanged.connect(self.changed)
        a.addWidget(self.bar)
        a.addWidget(label(tr("USB controls the mode only."), "muted", True))
        h.addLayout(a, 1)
        h.addWidget(rule(True))
        for title, one, two in [
            (
                tr("Case"),
                tr("Fn + right Shift   ·   Effect"),
                tr("Fn + /   ·   Color"),
            ),
            (
                tr("Brightness and speed"),
                tr("Fn + right Alt   ·   Brightness"),
                tr("Fn + right Ctrl   ·   Speed"),
            ),
        ]:
            b = col()
            b.addWidget(label(title, "section"))
            b.addWidget(label(one, "muted", True))
            b.addWidget(label(two, "muted", True))
            h.addLayout(b, 1)
        return w

    def menu(self):
        menu = QMenu(self)
        settings = menu.addAction(tr("Background playback…"), self.host.edit_background)
        settings.setEnabled(not self.host.worker)
        menu.addSeparator()
        if self.zone == 1:
            menu.addAction(tr("Example · Kaleidoscope, flow and flash"), self.mix_example)
            menu.addSeparator()
        if self.zone in (0, 1):
            menu.addAction(
                tr("Garland · Violet and cyan"),
                lambda: self.use_studio_profile(studio_profile(GARLAND)),
            )
            menu.addAction(
                tr("Flow · Peach, pink and violet"),
                lambda: self.use_studio_profile(
                    studio_profile(16, ((255, 145, 60), (255, 50, 146), (115, 65, 255)))
                ),
            )
            menu.addAction(
                tr("Wave · Arctic coast"),
                lambda: self.use_studio_profile(
                    studio_profile(
                        11, ((5, 63, 255), (0, 225, 182), (142, 240, 255), (111, 60, 243))
                    )
                ),
            )
            menu.addSeparator()
        if self.zone == 0:
            for name, mode, color, multi, br, spd in [
                (tr("Northern lights"), 16, "#37e3df", True, 5, 3),
                (tr("Cool white"), 1, "#e1f4ff", False, 4, 0),
                (tr("Warm evening"), 1, "#ff9947", False, 2, 0),
                (tr("Ocean breathing"), 7, "#38bcff", False, 4, 2),
                (tr("Spectrum"), 8, "#37e3df", True, 5, 2),
                (tr("Turn off lighting"), 0, "#37e3df", False, 5, 3),
            ]:
                data = {
                    **DEFAULT,
                    "mode": mode,
                    "color": color,
                    "rainbow": multi,
                    "brightness": br,
                    "speed": spd,
                    "bar": self.bar.currentData(),
                }
                menu.addAction(name, partial(self.load, data))
            menu.addSeparator()
        if self.zone != 1 and self.presets.scene is None and self.host.wired:
            menu.addAction(tr("Apply preset and case lighting…"), self.both)
            menu.addSeparator()
        menu.addAction(tr("Open profile…"), lambda: import_file(self, self.load))
        menu.addAction(
            tr("Save profile…"),
            lambda: export_file(self, self.profile(), "S75-RGB.json"),
        )
        menu.exec(self.profiles.mapToGlobal(self.profiles.rect().bottomLeft()))
        menu.deleteLater()

    def profile(self):
        if self.zone == 1:
            return self.paint_profile()
        return self.preset_profile()

    def use_studio_profile(self, profile):
        self.load({**profile, "bar": self.bar.currentData()})

    def preset_profile(self):
        return {**self.presets.profile(), "bar": self.bar.currentData()}

    def paint_profile(self):
        return rgb_profile(self.colors, self.effects, self.paint_bright.slider.value())

    def load(self, p):
        if not isinstance(p, dict):
            raise ValueError(tr("Invalid profile format."))
        if p.get("kind") == "rgb":
            state = read_profile(p)
            self.remember()
            self._restore_paint(state)
            self.switch(1)
        else:
            self.load_preset(p)

    def load_preset(self, values):
        profile = validate(values)
        self.syncing = True
        try:
            self.presets.load(profile)
            self.bar.setData(profile["bar"])
        finally:
            self.syncing = False
        self.switch(2 if self.zone == 2 else 0)

    def save_draft(self) -> bool:
        self.autosave.stop()
        errors = []
        for draft in self.drafts:
            try:
                draft.save()
            except (OSError, ValueError) as exc:
                errors.append(str(exc))
        if errors:
            self.host.message(errors[0], True)
        return not errors

    def restore(self):
        self.load(DEFAULT)
        self.drafts = (
            Draft(DATA / "lights.json", self.preset_profile),
            Draft(DATA / "keys-rgb.json", self.paint_profile),
        )
        self.restore_error = ""
        try:
            self.drafts[0].restore(self.load_preset)
        except ValueError as exc:
            self.restore_error = str(exc)
        try:
            self.drafts[1].restore(lambda value: self._restore_paint(read_profile(value)))
        except ValueError as exc:
            self.restore_error = str(exc)
        self.history.clear()
        self.future.clear()

    def switch(self, zone):
        self.zone = zone
        self.zones.button(zone).setChecked(True)
        self.tools.setCurrentIndex(zone)
        self.paint_bright.setVisible(zone == 1)
        self._fit_tools()
        self.board.editable = zone == 1 and not self.previewing
        self.board.selection = self.editor.selection if zone == 1 else frozenset()
        self.board.hover = None
        self.board.drag = False
        self.board.setFocusPolicy(
            Qt.FocusPolicy.StrongFocus if zone == 1 else Qt.FocusPolicy.NoFocus
        )
        self.board.setCursor(Qt.CursorShape.ArrowCursor)
        self.test.setVisible(zone != 2 and not self.running)
        self.undo_key.setEnabled(zone == 1)
        self.redo_key.setEnabled(zone == 1)
        self.changed()

    def _fit_tools(self):
        self.paint_bright.title.setVisible(self.width() >= 970)
        if self.zone == 1:
            height = min(256, max(202, 202 + (self.window().height() - 600) // 2))
        else:
            height = max(
                self.presets.sizeHint().height(),
                self.case_panel.sizeHint().height() if self.zone == 2 else 0,
            )
        if self.tools.height() != height or self.tools.minimumHeight() != height:
            self.tools.setFixedHeight(height)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_tools()

    def keyPressEvent(self, event):
        if self.zone == 1 and not self.previewing:
            for action, callback in (
                (QKeySequence.StandardKey.Copy, self.editor.copy),
                (QKeySequence.StandardKey.Paste, self.editor.paste),
                (QKeySequence.StandardKey.SelectAll, lambda: self.editor.select(KEYS)),
            ):
                if event.matches(action):
                    callback()
                    return
            if event.key() == Qt.Key.Key_Escape and not self.running:
                self.editor.select(())
                return
            if event.key() == Qt.Key.Key_Delete and self.editor.selection:
                self.delete_selection()
                return
        super().keyPressEvent(event)

    def delete_selection(self):
        if not self.running and not self.previewing:
            self.editor.pick_mode(0)

    def stream_scene(self):
        if self.zone == 0 and self.presets.live:
            return self.presets.scene
        if self.zone == 1 and self.effects:
            return self.scene
        return None

    def changed(self, *_):
        if self.syncing:
            return
        if self.host.connected and not self.host.worker and self.host.feedback.isVisible():
            self.host.message("")
        self.board.reactive = set()
        self.board.details = {}
        if self.zone == 1:
            self.editor.refresh()
            self.scene = Scene(self.colors, self.effects, self.paint_bright.slider.value())
            for i, (name, _code) in KEYS.items():
                color = (
                    QColor(*self.colors[i]).name().upper() if i in self.colors else tr("Off")
                )
                fx = self.effects.get(i)
                if fx and fx.mode in REACTIVE:
                    self.board.reactive.add(i)
                title = fx.description(color) if fx else color
                self.board.details[i] = f"{name}  ·  {title}"
        if self.running and self.player and self.zone == self.playing_zone:
            if self.zone == 1:
                self.player.scene = self.scene
            elif self.presets.live:
                self.player.scene = self.presets.scene
            else:
                self.stop_preview.set()
        self.refresh_action()
        self.update_hint()
        self.autosave.start()
        self.render_preview()
        self.update_animation()

    def update_hint(self):
        if self.zone == 0:
            text = self.presets.hint()
            if self.running and self.playing_zone == 0:
                text = tr("Edits are live. Press Esc to stop.")
        elif self.zone == 1:
            text = tr("Ctrl + click adds a key to the selection.")
            if self.running and self.playing_zone == 1:
                text = tr("Edits are live. Press Esc to stop.")
            elif self.editor.selection and self.editor.count == MAX_COLORS:
                text = tr("8 colors. Drag to reorder or double-click to edit.")
            elif self.editor.selection and self.editor.count == 2:
                text = tr("Press + to add another color.")
            elif self.editor.selection and self.editor.count > 2:
                text = tr("Select a color to edit. + adds one, − removes it.")
            elif self.effects:
                text = tr("Use On keyboard to play without USB.")
            elif self.colors:
                text = tr("Apply saves all 80 colors.")
            if not self.paint_bright.slider.value():
                text = tr("Brightness is zero. All keys are dark.")
            self.hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        else:
            text = tr(
                "Fn + / changes the case color. Fn + Z controls the strip by the display."
            )
        if self.zone != 1:
            self.hint.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        if self.host.receiver:
            if self.zone == 2:
                text = tr(
                    "Connect USB to change the case lighting without losing the key effect."
                )
            elif self.stream_scene() is not None:
                if self.zone != 1 or not self.editor.selection or self.editor.count < 2:
                    text = tr("The keyboard stores one effect or static colors.")
            elif self.zone == 1 or not self.presets.animated:
                text = tr("Apply saves to the keyboard over 2.4 GHz.")
        self.hint.setText(text)

    def refresh_action(self):
        mixed = self.stream_scene()
        self.update_still_button()
        self.read.setVisible(not self.host.receiver)
        self.read.setEnabled(
            bool(self.host.wired and not self.running and not self.previewing)
        )
        bars = bool(self.host.receiver and mixed and not mixed.triggers and mixed.groups)
        self.test.setVisible(
            not self.running and self.zone != 2 and (not self.host.receiver or bars)
        )
        self.test.setEnabled(bool(self.host.wired or bars))
        if not self.previewing:
            self.test.setText(tr("Columns") if bars else tr("Preview"))
            self.test.setAccessibleName(self.test.text())
            self.test.setToolTip(
                tr("Preview and start wireless columns in the background")
                if bars
                else tr("Try this effect for 3 seconds, then restore the previous lighting")
            )
        self.onboard.setVisible(bool(mixed and not self.host.receiver and not self.running))
        self.onboard.setEnabled(self.host.wired and not self.previewing)
        self.apply.setEnabled(
            bool(
                self.host.connected
                and not self.previewing
                and not (self.host.receiver and self.zone == 2)
            )
        )
        if self.running:
            title, glyph, tip = (
                tr("Stop playback"),
                "stop",
                tr("Restore previous lighting • Esc"),
            )
        elif mixed and self.host.receiver:
            title, glyph, tip = (
                tr("On keyboard"),
                "save",
                tr("Choose how the keyboard plays this without Studio"),
            )
        elif mixed:
            title, glyph, tip = (
                tr("Start"),
                "play",
                tr("Play over USB while S75 Studio is open"),
            )
        else:
            title, glyph, tip = tr("Apply"), "check", tr("Save to keyboard memory")
        if mixed and mixed.triggers and not self.running and self.host.wired:
            tip += tr(
                ". Only selected S75 Pro keys trigger a reaction. Keystrokes are never saved."
            )
        self.apply.setText(title)
        self.apply.setAccessibleName(title)
        set_symbol(self.apply, glyph, "action")
        self.apply.setToolTip(tip)

    def update_still_button(self):
        scene = self.stream_scene()
        same_zone = not self.running or self.zone == self.playing_zone
        self.still.setVisible(bool(scene and scene.groups and same_zone))
        available = self.host.worker is None or (
            self.running and not self.stop_preview.is_set()
        )
        self.still.setEnabled(bool(self.host.connected and available))

    def freeze_frame(self):
        scene = self.stream_scene()
        if not (scene and scene.groups and self.still.isEnabled()) or self.previewing:
            return
        frame = self.board.colors.copy()
        if frame.keys() != KEYS.keys():
            return
        request = (frame, scene, time.monotonic() - self.started, self.host.revision)
        if self.running:
            self.pending_frame = request
            self.stop_preview.set()
            self.update_still_button()
        else:
            self.choose_still(*request)

    def choose_still(self, frame, scene, instant, revision):
        if self.host.closing or not self.host.connected or self.host.revision is not revision:
            return
        selected = choose_frame(self, frame, scene, instant)
        if not selected or self.host.closing:
            return
        self.host.detect()
        if not self.host.connected or self.host.revision is not revision:
            self.host.message(tr("Connection changed. The frame was not written."), True)
            return
        upload = LightUpload.static(selected, 5)

        def done(colors):
            self.snapshot = colors
            if colors == selected:
                self.host.message(tr("Frame saved. All 80 colors matched."))
            else:
                self.host.message(tr("Frame sent. Couldn’t verify all 80 colors."), True)

        self.send_upload(upload, done, revision)

    def send_upload(self, upload, done, revision):
        self.host.detect()
        if self.host.revision is not revision or not self.host.connected:
            self.host.message(tr("Connection changed. No lighting was written."), True)
            return
        peer = self.host.receiver

        def write():
            result = radio.write_light(peer, upload) if peer else upload.send()
            if upload.keys is not None:
                background.stop_motion()
            return result

        if not peer:
            self.host.run(tr("Writing lighting…"), write, done)
            return

        def accepted(level):
            if self.host.receiver == peer:
                self.host.show_receiver_charge(level)
            self.host.message(tr("The receiver acknowledged the lighting. Check the keys."))

        self.host.run(
            tr("Saving over 2.4 GHz…"),
            write,
            accepted,
            receiver=peer,
        )

    def save_onboard(self):
        if self.host.worker or not self.host.connected or not self.stream_scene():
            return
        revision = self.host.revision
        upload = choose_onboard(self, self.profile())
        if upload is None or self.host.closing:
            return

        def done(colors):
            self.snapshot = colors
            if colors is None:
                self.host.message(
                    tr("Command sent, but color readback failed. Check the keyboard."), True
                )
            else:
                self.host.message(
                    tr("Saved to the keyboard. Your animation stays in Studio.")
                )

        self.send_upload(upload, done, revision)

    def update_animation(self):
        playing = self.running and self.zone == self.playing_zone
        animated = (self.zone == 0 and self.presets.animated) or (
            self.zone == 1
            and (self.scene.groups or self.touches)
            and self.paint_bright.slider.value()
        )
        if self.isVisible() and not self.previewing and not playing and animated:
            if not self.animation.isActive():
                self.animation.start()
        else:
            self.animation.stop()

    def showEvent(self, event):
        self.update_animation()

    def hideEvent(self, event):
        self.animation.stop()

    def frame(self, t):
        if self.zone == 1:
            return self.scene.frame(t, self.touches)
        if self.zone == 2:
            return self.snapshot or {}
        return self.presets.frame(t)

    def render_preview(self):
        self.board.side_mode = self.bar.currentData() if self.zone == 2 else None
        if (
            self.running
            and self.zone == self.playing_zone
            and self.player
            and self.player.last is not None
        ):
            self.board.set_colors(self.player.last)
            return
        now = time.monotonic() - self.started
        if self.zone == 1 and self.touches:
            self.touches = {
                i: at
                for i, at in self.touches.items()
                if i in self.scene.triggers and now - at <= 2.2
            }
            if not self.scene.groups and not self.touches:
                self.animation.stop()
        self.board.set_colors(self.frame(now))

    def _paint_state(self):
        return self.colors.copy(), self.effects.copy(), self.paint_bright.slider.value()

    def _restore_paint(self, state):
        self.editor.saved_colors.clear()
        self.colors, self.effects, brightness = state
        self.touches.clear()
        self.paint_bright.slider.blockSignals(True)
        self.paint_bright.slider.setValue(brightness)
        self.paint_bright.slider.blockSignals(False)
        self.paint_bright.value.setText(f"{brightness} / 5")
        self._brightness = brightness

    def begin_slider_edit(self):
        self._slider_edit = True
        self._slider_recorded = False

    def end_slider_edit(self):
        self._slider_edit = False
        if self.running:
            self.setFocus(Qt.FocusReason.MouseFocusReason)

    def dimmer_changed(self, value):
        self.remember((self.colors.copy(), self.effects.copy(), self._brightness))
        self._brightness = value
        self.changed()

    def remember(self, previous=None):
        if self._slider_edit and self._slider_recorded:
            return
        self._slider_recorded = self._slider_edit
        self.history.append(previous or self._paint_state())
        self.history = self.history[-80:]
        self.future.clear()

    def undo(self):
        if self.history:
            self.future.append(self._paint_state())
            self._restore_paint(self.history.pop())
            self.changed()

    def redo(self):
        if self.future:
            self.history.append(self._paint_state())
            self._restore_paint(self.future.pop())
            self.changed()

    def preview_presses(self, keys):
        pulses = self.scene.triggers.intersection(keys)
        if self.running or self.previewing or not pulses:
            return
        self.touches.update(dict.fromkeys(pulses, time.monotonic() - self.started))
        self.render_preview()
        if not self.animation.isActive():
            self.update_animation()

    def update_keys(self, updates):
        skipped = False
        changes = {}
        for i, (color, fx) in updates.items():
            if i == FN and fx and fx.mode in REACTIVE:
                skipped = True
            elif (color, fx) != (self.colors.get(i), self.effects.get(i)):
                changes[i] = (color, fx)
        if changes:
            self.remember()
            for i, (color, fx) in changes.items():
                self.touches.pop(i, None)
                if color is None:
                    self.colors.pop(i, None)
                else:
                    self.colors[i] = color
                if fx is None:
                    self.effects.pop(i, None)
                else:
                    self.effects[i] = fx
            self.changed()
        else:
            self.editor.refresh()
        self.preview_presses(updates.keys())
        if skipped:
            if len(self.editor.selection) > 1:
                self.editor.select(self.editor.selection - {FN})
            self.host.message(tr("Skipped Fn. The keyboard does not report it separately."))

    def clear_all(self):
        self.update_keys(dict.fromkeys(self.colors, (None, None)))

    def mix_example(self):
        self.remember()
        self.touches.clear()
        self.colors = dict.fromkeys(KEYS, (55, 227, 223))
        self.effects = {i: KeyEffect(16, 2, True, 1) for i in KEYS}
        for i in range(2, 14):
            self.effects[i] = KeyEffect(6, 4, True)
        for i in (39, 56, 57, 58, 94, 99, 100, 101, 102):
            self.colors[i] = (255, 115, 64)
            self.effects[i] = KeyEffect(2, 3)
        self.changed()
        self.editor.select({39})

    def gradient(self):
        start = self.editor.default_color
        if len(self.editor.selection) == 1:
            start = self.colors.get(next(iter(self.editor.selection)), start)
        self.remember()
        self.effects.clear()
        self.touches.clear()
        for i, r in RECTS.items():
            f = r.center().x() / W
            self.colors[i] = tuple(
                round(a + (b - a) * f) for a, b in zip(start, (154, 82, 255), strict=True)
            )
        self.changed()

    def capture(self):
        def done(colors):
            self.remember()
            self.snapshot = colors.copy()
            self._restore_paint((colors, {}, 5))
            self.switch(1)
            self.host.message(
                tr("Captured all 80 colors. Ctrl+Z restores the previous draft.")
            )

        self.host.run(tr("Reading colors…"), read_colors, done)

    def set_previewing(self, enabled):
        self.previewing = enabled
        self.cancel_key.setEnabled(enabled)
        self.undo_key.setEnabled(not enabled and self.zone == 1)
        self.redo_key.setEnabled(not enabled and self.zone == 1)
        for widget in [
            self.tools,
            self.paint_bright,
            self.onboard,
            self.apply,
            self.read,
            self.profiles,
            *self.zones.buttons(),
        ]:
            widget.setEnabled(not enabled)
        self.board.editable = not enabled and self.zone == 1
        self.test.setEnabled(self.host.connected)
        self.test.setText(tr("Stop playback") if enabled else tr("Preview"))
        self.test.setAccessibleName(self.test.text())
        self.test.setToolTip(
            tr("Stop playback • Esc")
            if enabled
            else tr("Try this effect for 3 seconds, then restore the previous lighting")
        )
        set_symbol(self.test, "stop" if enabled else "play")
        if enabled:
            self.animation.stop()
            if self.player:
                self.setFocus(Qt.FocusReason.OtherFocusReason)
        else:
            self.preview_frames = []
            self.player = None
            self.render_preview()
            self.update_animation()

    def set_running(self, enabled):
        self.running = enabled
        self.cancel_key.setEnabled(enabled)
        self.test.setVisible(not enabled and self.zone != 2)
        self.read.setEnabled(not enabled and self.host.connected)
        self.apply.setEnabled(self.host.connected)
        if enabled:
            self.setFocus(Qt.FocusReason.OtherFocusReason)
        else:
            self.player = None
        self.changed()

    def preview_progress(self, index):
        if not self.previewing and not self.running:
            return
        if index < 0:
            self.host.message(tr("Restoring lighting…"))
            self.cancel_key.setEnabled(False)
            if self.running:
                self.apply.setEnabled(False)
                self.host.stop_mix.setEnabled(False)
            else:
                self.test.setEnabled(False)
            return
        if self.player:
            if (
                self.zone == self.playing_zone
                and self.player.last is not None
                and self.isVisible()
            ):
                self.board.set_colors(self.player.last)
            if self.running:
                return
        elif index < len(self.preview_frames):
            self.board.set_colors(self.preview_frames[index])
        count = self.player.PREVIEW_FRAMES if self.player else len(self.preview_frames)
        if count:
            self.host.feedback.setText(
                tr("Preview   ·   {percent}%", percent=(index + 1) * 100 // count)
            )

    def try_live(self, *, continuous=False):
        if self.previewing or self.running:
            self.stop_preview.set()
            return
        if self.host.worker or self.zone == 2:
            return
        if self.host.receiver:
            self.host.edit_background(wireless=True)
            return
        if not self.host.wired:
            return
        self.stop_preview.clear()
        self.pending_frame = None
        player = None
        self.playing_zone = self.zone
        scene = self.stream_scene()
        if scene is not None:
            player = MixPlayer(scene, self.started)
        else:
            phase = time.monotonic() - self.started
            frames = [self.frame(phase + i * 0.083) for i in range(32)]
            self.preview_frames = frames
        self.player = player
        stop = self.stop_preview

        def preview(report):
            with Controller() as c:
                if player:
                    return player.play(c, stop, report, continuous=continuous)
                return c.preview(frames, stop, report)

        def done(result):
            pending, self.pending_frame = self.pending_frame, None
            if pending and result.restored in ("static", "effect", "snapshot"):
                self.choose_still(*pending)
                return
            if result.restored == "changed":
                self.host.message(
                    tr("The profile changed on the keyboard. Kept the new settings.")
                )
            elif result.restored == "snapshot":
                self.host.message(tr("Colors restored. Motion will resume within 5 seconds."))
            elif result.restored == "cancelled":
                self.host.message(tr("Preview canceled."))
            elif result.restored == "timeout":
                self.host.message(
                    tr(
                        "The keyboard is busy. Previous lighting will return in a few seconds."
                    )
                )
            else:
                self.host.message(tr("Previous lighting restored."))
            self.host.flash.start(5200 if result.restored == "snapshot" else 2200)

        if not self.host.run(
            "" if continuous else tr("Previewing…"),
            preview,
            done,
            self.preview_progress,
            preview=True,
            continuous=continuous,
        ):
            self.player = None
            self.preview_frames = []

    def both(self):
        if self.presets.scene is not None or self.zone == 1 or not self.host.wired:
            return
        p = self.profile()
        if not confirm(
            self,
            tr("Apply both zones?"),
            tr(
                "Keys — {keys}. Case — {case}. The top strip will stay unchanged.",
                keys=self.presets.mode.currentText(),
                case=self.bar.currentText(),
            ),
        ):
            return

        upload = LightUpload.preset(p, include_case=True)
        self.send_upload(
            upload,
            lambda _: self.host.message(tr("Sent key and case lighting.")),
            self.host.revision,
        )

    def commit(self):
        if self.running:
            self.stop_preview.set()
            return
        revision = self.host.revision
        if self.stream_scene() is not None:
            if self.host.receiver:
                self.save_onboard()
            else:
                self.try_live(continuous=True)
            return
        p = self.profile()
        if self.zone == 1 or (self.zone == 0 and self.presets.color_picker.multiple):
            if not confirm(
                self,
                tr("Replace key colors?"),
                tr(
                    "Write all 80 colors? Unassigned keys will go dark. Key bindings will stay unchanged."
                ),
            ):
                return
            colors = (
                self.colors if self.zone == 1 else gradient(self.presets.color_picker.stops)
            )
            upload = LightUpload.static(colors, p["brightness"])
        elif self.zone == 2:
            if not self.host.wired:
                return
            upload = LightUpload(case=p["bar"])
        else:
            if self.host.receiver and not confirm(
                self,
                tr("Save to the S75 Pro receiver?"),
                tr(
                    "Use only the receiver paired with your S75 Pro. This replaces the key lighting with the selected built-in effect."
                ),
                tr("Save to keyboard"),
            ):
                return
            upload = LightUpload.preset(p)

        def done(colors):
            self.snapshot = colors
            if colors is None:
                self.host.message(
                    tr("Command sent, but color readback failed. Check the keyboard."),
                    True,
                )
            elif self.zone == 2:
                self.host.message(
                    tr("Case mode sent. Check the lights along the bottom edge.")
                )
                self.render_preview()
            else:
                self.host.message(tr("Lighting written. Read back 80 key colors."))

        self.send_upload(upload, done, revision)
