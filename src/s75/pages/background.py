import time
from contextlib import closing

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QCheckBox, QDialog, QSizePolicy

from s75 import background
from s75.device import battery_key, gauge
from s75.device.trigger import BatteryTrigger
from s75.i18n import tr
from s75.rgb.names import EFFECT_NAMES
from s75.rgb.palette import GARLAND, scaled
from s75.rgb.rhythm import Motion
from s75.widgets.board import Keyboard
from s75.widgets.common import Combo, button, col, confirm, label, row, rule


def _name(profile: dict) -> str:
    if profile.get("kind") == "rgb":
        return tr("Per key")
    if profile["mode"] == GARLAND:
        return tr("Garland")
    return EFFECT_NAMES[profile["mode"]]


class BackgroundDialog(QDialog):
    def __init__(self, parent, profile: dict | None = None, *, wireless: bool = False):
        super().__init__(parent)
        self.old = background.load()
        self.previous_login = background.start_at_login()
        self.setWindowTitle(tr("Background playback"))
        self.resize(724, 556)
        layout = col(self, margin=20, gap=10)
        head = row()
        head.addWidget(label(tr("After closing Studio"), "title"))
        head.addStretch()
        self.login = QCheckBox(tr("Start at login"))
        self.login.setChecked(self.previous_login)
        head.addWidget(self.login)
        layout.addLayout(head)
        self.board = Keyboard()
        self.board.setAccessibleName(tr("Background preview"))
        self.board.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        layout.addWidget(self.board, 1)
        self.sources: dict[str, dict | None] = {"off": None}
        self.effect = Combo([("off", tr("Use the keyboard’s lighting"))])
        self.effect.setAccessibleName(tr("Background animation"))
        if self.old.profile:
            self.sources["saved"] = self.old.profile
            self.effect.addItem(tr("Saved · {name}", name=_name(self.old.profile)), "saved")
            self.effect.setData("saved")
        if profile:
            try:
                Motion(profile)
            except ValueError:
                pass
            else:
                self.sources["editor"] = profile
                self.effect.addItem(tr("From editor · {name}", name=_name(profile)), "editor")
                if wireless:
                    self.effect.setData("editor")
        lighting = row()
        lighting.addWidget(self.effect, 1)
        self.bars = QCheckBox(tr("Columns on 2.4 GHz"))
        self.bars.setChecked(wireless or self.old.wireless)
        lighting.addWidget(self.bars)
        self.style_choice = Combo([(True, tr("Wave")), (False, tr("Follow animation"))])
        self.style_choice.setData(self.old.wave)
        self.style_choice.setMinimumWidth(178)
        self.style_choice.setAccessibleName(tr("Column motion"))
        lighting.addWidget(self.style_choice)
        layout.addLayout(lighting)
        self.note = label("", "muted", True)
        self.note.setMinimumHeight(self.note.fontMetrics().lineSpacing() * 2 + 3)
        layout.addWidget(self.note)
        layout.addWidget(rule())
        line = row()
        self.shortcut = QCheckBox(tr("Hold Fn + Backspace for battery level"))
        self.shortcut.setChecked(self.old.shortcut)
        self.shortcut.setEnabled(parent.wired)
        line.addWidget(self.shortcut)
        line.addStretch()
        self.row_choice = Combo([("function", "F1 – F10"), ("numbers", "1 – 0")])
        self.row_choice.setMinimumWidth(132)
        self.row_choice.setData(self.old.row)
        self.row_choice.setAccessibleName(tr("Battery row"))
        self.row_choice.setEnabled(self.old.shortcut)
        line.addWidget(self.row_choice)
        layout.addLayout(line)
        layout.addWidget(
            label(
                tr(
                    "Release to return to the current effect. USB reports a battery range. Only the shortcut signal is read."
                )
                if parent.wired
                else tr(
                    "Use USB to assign or remove this shortcut. On 2.4 GHz the number row also lights the F keys."
                ),
                "muted",
                True,
            )
        )
        actions = row()
        actions.addStretch()
        cancel = button(tr("Cancel"), self.reject)
        cancel.setDefault(True)
        actions.addWidget(cancel)
        self.save = button(tr("Save"), self.accept, "primary", "save")
        self.save.setAutoDefault(False)
        actions.addWidget(self.save)
        layout.addLayout(actions)
        self.effect.currentIndexChanged.connect(self.refresh)
        self.bars.toggled.connect(self.refresh)
        self.style_choice.currentIndexChanged.connect(self.refresh)
        self.shortcut.toggled.connect(self.row_choice.setEnabled)
        self.row_choice.currentIndexChanged.connect(self.refresh)
        self.shortcut.toggled.connect(self.refresh)
        self.timer = QTimer(self)
        self.timer.setInterval(60)
        self.timer.timeout.connect(self.animate)
        self.started = time.monotonic()
        self.refresh()

    def options(self):
        profile = self.sources[self.effect.currentData()]
        return background.Options(
            self.shortcut.isChecked(),
            self.row_choice.currentData(),
            profile,
            bool(profile and self.bars.isChecked()),
            self.style_choice.currentData(),
        )

    def refresh(self):
        opts = self.options()
        self.bars.setEnabled(bool(opts.profile))
        self.style_choice.setVisible(opts.wireless)
        self.motion = Motion(opts.profile, wave=opts.wave) if opts.profile else None
        self.login.setEnabled(opts.active)
        if opts.wireless:
            text = tr(
                "2.4 GHz uses 15 moving columns with a limited palette. USB plays the original animation. The receiver uses more battery during playback."
            )
        elif opts.profile:
            text = tr(
                "USB plays the animation shown here. On 2.4 GHz the keyboard keeps its own lighting."
            )
        elif opts.shortcut:
            text = tr("Sample battery level · 70%. Each lit key represents about 10%.")
        else:
            text = tr(
                "To play an animation in the background, choose a timed effect in the editor and select it here."
            )
        self.note.setText(text)
        if self.motion:
            self.timer.start()
        else:
            self.timer.stop()
        self.animate()

    def animate(self):
        seconds = time.monotonic() - self.started
        if not self.motion:
            frame = (
                gauge.digits(70, self.row_choice.currentData())
                if self.shortcut.isChecked()
                else {}
            )
        elif self.bars.isChecked():
            colors = self.motion.radio_frame(seconds).preview()
            frame = {
                key: scaled(rgb, brightness=self.motion.brightness)
                for key, rgb in colors.items()
            }
        else:
            frame = self.motion.scene.frame(seconds)
        self.board.set_colors(frame)


def configure(host, *, wireless=False):
    if host.worker:
        return
    host.detect()
    revision = host.revision
    profile = host.lights.profile() if host.lights.zone != 2 else None
    dialog = BackgroundDialog(host, profile, wireless=wireless)
    try:
        if not dialog.exec():
            return
        prefs = dialog.options()
        login = prefs.active and dialog.login.isChecked()
        prior = dialog.old
    finally:
        dialog.deleteLater()

    def apply():
        if background.load() != prior:
            raise ValueError(tr("Background settings changed. Reopen this window."))
        if prefs.shortcut != prior.shortcut:
            if prefs.shortcut:
                with closing(BatteryTrigger()) as button:
                    button.open(None)
            battery_key.configure(prefs.shortcut)
        background.store(prefs)
        background.set_login(login)
        background.ensure_running()

    def done(_=None):
        host.update_background()
        host.message(tr("Background settings saved."))

    host.detect()
    if prefs.shortcut != prior.shortcut:
        if not host.wired or host.revision is not revision:
            host.message(
                tr("Check the connection. This action needs the original device."), True
            )
            return
        if confirm(
            host,
            tr("Change Fn + Backspace?"),
            tr(
                "This updates one shortcut in the keyboard’s Fn layer. Studio checks the other bindings before writing."
            ),
        ):
            host.run(tr("Writing bindings…"), apply, done)
    else:
        apply()
        done()
