import logging
import os
from collections.abc import Callable
from functools import partial

from PySide6.QtCore import QLibraryInfo, QSize, Qt, QThread, QTimer, QTranslator, Signal, Slot
from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFrame,
    QMenu,
    QSizePolicy,
    QStackedWidget,
    QToolButton,
    QWidget,
)

from s75 import __version__, background
from s75.device import radio
from s75.device.usb import Controller, UsbError, battery_text, find_port
from s75.i18n import tr
from s75.pages.background import configure
from s75.pages.display import Display
from s75.pages.guide import Guide
from s75.pages.lighting import Lights
from s75.pages.macros import Macros
from s75.pages.mapping import Mapping
from s75.preferences import LANGUAGE, LANGUAGES, default_theme, remember
from s75.widgets.common import button, col, confirm, label, row, rule
from s75.widgets.theme import ASSETS, apply_theme, colors, repolish, set_symbol

PAGES = (
    (tr("Lighting"), "lighting"),
    (tr("Keys"), "keyboard"),
    (tr("Macros"), "macros"),
    (tr("Display"), "display"),
    (tr("Help"), "help"),
)


def read_charge() -> int:
    with Controller() as controller:
        return controller.battery()


class Worker(QThread):
    progress = Signal(int)

    def __init__(
        self,
        task: Callable,
        preview: bool,
        continuous: bool,
        progress: Callable[[int], None] | None,
    ):
        super().__init__()
        self.setObjectName("S75 device")
        self.task: Callable = task
        if progress is not None:
            self.progress.connect(progress)
            self.task = partial(task, self.progress.emit)
        self.error = ""
        self.result = None
        self.preview = preview
        self.continuous = continuous

    def run(self):
        try:
            with background.foreground():
                self.result = self.task()
        except Exception as exc:
            logging.getLogger(__name__).exception("Device operation failed")
            if isinstance(exc, OSError):
                self.error = tr("USB connection lost. Check the cable and try again.")
            else:
                self.error = str(exc) or tr("The operation failed.")


class Window(QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName("root")
        self.setWindowTitle("S75 Studio — AULA S75 Pro")
        self.resize(1176, 792)
        self.setMinimumSize(850, 600)
        self.worker: Worker | None = None
        self.callback: Callable | None = None
        self.requested_language = LANGUAGE
        self.connected = None
        self.receiver: radio.Receiver | None = None
        self.revision: tuple[bytes | radio.Receiver | None, str] = (None, "")
        self.closing = False
        self.flash = QTimer(self)
        self.flash.setSingleShot(True)
        self.flash.timeout.connect(lambda: self.message(""))
        self.nav = QButtonGroup(self)
        root = col(self, gap=0)
        root.addWidget(self.header())
        body = row(gap=0)
        self.rail = self.navigation()
        body.addWidget(self.rail)
        self.pages = QStackedWidget()
        self.pages.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.lights = Lights(self)
        self.stop_mix.clicked.connect(self.stop_playback)
        self.mapping = Mapping(self)
        self.macros = Macros(self)
        self.display = Display(self)
        for page in (self.lights, self.mapping, self.macros, self.display, Guide()):
            self.pages.addWidget(page)
        body.addWidget(self.pages, 1)
        root.addLayout(body, 1)
        self.switch(0)
        self.poll = QTimer(self)
        self.poll.setInterval(2500)
        self.poll.timeout.connect(self.detect)
        self.poll.start()
        self.detect()
        self.update_background()
        if self.lights.restore_error:
            self.message(self.lights.restore_error, True)

    def header(self):
        header = QFrame()
        header.setObjectName("top")
        header.setFixedHeight(58)
        top = row(header, gap=8)
        top.setContentsMargins(19, 0, 16, 0)
        logo = label("")
        logo.setPixmap(QApplication.windowIcon().pixmap(35, 35))
        top.addWidget(logo)
        self.brand = label("S75 Studio", "brand")
        top.addWidget(self.brand)
        self.divider = rule(True)
        self.divider.setFixedHeight(19)
        top.addSpacing(5)
        top.addWidget(self.divider)
        top.addSpacing(5)
        self.model = label("AULA S75 Pro", "model")
        top.addWidget(self.model)
        self.feedback = label("", "feedback", True)
        self.feedback.setContentsMargins(8, 3, 8, 3)
        self.feedback.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.feedback.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.feedback.hide()
        status = QWidget()
        center = row(status, gap=0)
        center.addWidget(self.feedback)
        top.addWidget(status, 1)
        self.connection = label(tr("Checking…"), "connection")
        top.addWidget(self.connection)
        self.stop_mix = button(
            tr("Stop"),
            None,
            "quiet",
            "stop",
            tr("Stop USB playback and restore the previous lighting"),
        )
        self.stop_mix.hide()
        top.addWidget(self.stop_mix)
        self.charge = button(
            tr("Battery"),
            self.check_charge,
            "quiet",
            "battery",
            tr("Read the battery level"),
        )
        top.addWidget(self.charge)
        divider = rule(True)
        divider.setFixedHeight(19)
        top.addWidget(divider)
        self.language_button = button(
            LANGUAGE.upper(), self.language_menu, "quiet", "language", "Язык / Language"
        )
        top.addWidget(self.language_button)
        self.theme_button = button("", self.toggle_theme, "quiet", tip=tr("Switch theme"))
        self.theme_button.setFixedWidth(40)
        top.addWidget(self.theme_button)
        self.update_theme_icon()
        return header

    def navigation(self):
        rail = QFrame()
        rail.setObjectName("rail")
        self.rail_layout = col(rail, gap=7)
        for index, (title, symbol) in enumerate(PAGES):
            if index == len(PAGES) - 1:
                self.rail_layout.addStretch()
            item = QToolButton()
            item.setObjectName("nav")
            item.setText(title)
            item.setAccessibleName(title)
            item.setToolTip(f"{title}  ·  Alt+{index + 1}")
            item.setCheckable(True)
            item.setIconSize(QSize(23, 23))
            set_symbol(item, symbol)
            item.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            item.setCursor(Qt.CursorShape.PointingHandCursor)
            item.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            self.nav.addButton(item, index)
            self.rail_layout.addWidget(item)
            shortcut = QShortcut(QKeySequence(f"Alt+{index + 1}"), self)
            shortcut.activated.connect(item.click)
        self.nav.idClicked.connect(self.switch)
        return rail

    def resizeEvent(self, event):
        compact = self.width() < 980
        self.model.setVisible(not compact and self.feedback.isHidden())
        self.divider.setVisible(not compact and self.feedback.isHidden())
        self.rail.setFixedWidth(56 if compact else 97)
        self.rail_layout.setContentsMargins(6, 14, 7, 14)
        for item in self.nav.buttons():
            if not isinstance(item, QToolButton):
                continue
            item.setToolButtonStyle(
                Qt.ToolButtonStyle.ToolButtonIconOnly
                if compact
                else Qt.ToolButtonStyle.ToolButtonTextUnderIcon
            )
            item.setFixedHeight(46 if compact else 66)
        margin = 14 if compact else 24
        self.pages.setContentsMargins(
            margin, 12 if compact else 16, margin, 13 if compact else 18
        )
        super().resizeEvent(event)

    def switch(self, index):
        self.nav.button(index).setChecked(True)
        for n, item in enumerate(self.nav.buttons()):
            set_symbol(item, PAGES[n][1], "focus" if n == index else "muted")
        self.pages.setCurrentIndex(index)
        self.message("")

    def language_menu(self):
        menu = QMenu(self)
        for code, title in LANGUAGES.items():
            action = menu.addAction(title)
            action.setCheckable(True)
            action.setChecked(code == self.requested_language)
            action.setData(code)
        chosen = menu.exec(
            self.language_button.mapToGlobal(self.language_button.rect().bottomLeft())
        )
        if chosen:
            try:
                remember(language=chosen.data())
                self.requested_language = chosen.data()
                self.message(
                    "Новый язык появится после перезапуска. Restart to change the language."
                )
            except OSError as exc:
                self.message(str(exc), True)
        menu.deleteLater()

    def update_theme_icon(self):
        set_symbol(self.theme_button, "moon" if colors["action"] == "#ffffff" else "sun")

    def toggle_theme(self):
        choice = "dark" if colors["action"] == "#ffffff" else "light"
        app = QApplication.instance()
        if not isinstance(app, QApplication):
            return
        apply_theme(app, choice)
        self.update_theme_icon()
        self.lights.editor.gallery.refresh_icons()
        self.lights.paint_bright.refresh_icon()
        try:
            remember(theme=choice, language=self.requested_language)
        except OSError as exc:
            self.message(str(exc), True)

    @property
    def wired(self) -> bool:
        return bool(self.connected and self.receiver is None)

    def show_receiver_charge(self, level):
        self.charge.setText(f"{level}%")
        self.charge.setAccessibleName(self.charge.text())

    def update_background(self):
        if self.worker and self.worker.continuous:
            return
        try:
            active = bool(background.load().profile)
        except (ValueError, OSError) as exc:
            self.message(str(exc), True)
            active = False
        self.stop_mix.setVisible(active)
        self.stop_mix.setEnabled(not self.worker)
        self.stop_mix.setToolTip(tr("Stop background lighting and keep the battery shortcut"))

    def stop_playback(self):
        if self.worker:
            if self.worker.continuous:
                self.lights.stop_preview.set()
            return
        try:
            background.stop_motion()
        except (ValueError, OSError) as exc:
            self.message(str(exc), True)
            return
        self.update_background()
        self.message(tr("Background playback stopped."))

    def edit_background(self, *, wireless=False):
        try:
            configure(self, wireless=wireless)
        except (OSError, ValueError) as exc:
            self.message(str(exc), True)

    def check_charge(self):
        self.detect()
        peer = self.receiver

        def show(level):
            if self.receiver != peer:
                return
            if peer:
                self.show_receiver_charge(level)
                self.message(tr("Battery reported by the keyboard over 2.4 GHz."))
                return
            self.charge.setText(battery_text(level))
            self.charge.setAccessibleName(self.charge.text())
            self.message(tr("The keyboard reports a battery range. Click again to refresh."))

        task = partial(radio.read_charge, peer) if peer else read_charge
        self.run(tr("Checking battery…"), task, show, receiver=peer)

    def detect(self):
        if self.worker:
            return
        peer = None
        try:
            port = find_port()
            reason = ""
        except (UsbError, OSError) as exc:
            port = None
            reason = str(exc)
            try:
                peer = radio.find_receiver()
                if peer:
                    reason = ""
            except (radio.RadioError, OSError) as error:
                reason = str(error)
        if self.revision == (port or peer, reason):
            return
        self.revision = (port or peer, reason)
        self.receiver = peer
        self.connected = bool(port or peer)
        status = tr("●  2.4 GHz") if peer else "●  USB"
        self.connection.setText(status if self.connected else tr("○  Offline"))
        self.connection.setProperty("offline", not self.connected)
        repolish(self.connection)
        tip = tr("Receiver detected. Tap Shift to wake the keyboard before applying changes.")
        self.connection.setToolTip(tip if peer else os.fsdecode(port) if port else reason)
        self.charge.setText(tr("Battery"))
        self.charge.setAccessibleName(self.charge.toolTip())
        self.lights.snapshot = None
        self.lights.refresh_action()
        self.lights.update_hint()
        self.update_availability()
        self.message(reason, not self.connected)

    def update_availability(self):
        idle = self.worker is None and bool(self.connected)
        self.lights.update_still_button()
        self.charge.setEnabled(idle)
        self.display.clock_button.setEnabled(idle)
        for control in (
            self.mapping.send,
            self.macros.send_macros,
            self.macros.send_layer,
        ):
            control.setEnabled(idle and self.wired)
        self.display.refresh_connection()

    def message(self, msg, error=False):
        self.flash.stop()
        if not msg and self.connected is False:
            msg, error = self.revision[1], True
        self.feedback.setText(msg)
        self.feedback.setToolTip(msg)
        if self.feedback.property("error") != error:
            self.feedback.setProperty("error", error)
            repolish(self.feedback)
        self.feedback.setVisible(bool(msg))
        self.model.setVisible(self.width() >= 980 and not msg)
        self.divider.setVisible(self.width() >= 980 and not msg)
        if msg and not error and (not self.worker or self.worker.continuous):
            self.flash.start(5200)

    def run(
        self,
        msg,
        task,
        done,
        progress=None,
        *,
        finished=None,
        preview=False,
        continuous=False,
        receiver=None,
    ):
        if self.worker:
            if self.worker.continuous:
                self.message(tr("Stop USB playback before writing to the keyboard."))
            return False
        self.detect()
        if not self.connected:
            self.message(self.revision[1], True)
            return False
        if receiver != self.receiver:
            self.message(
                tr("Check the connection. This action needs the original device."), True
            )
            return False
        self.worker = Worker(task, preview, continuous, progress)
        if finished is not None:
            self.worker.finished.connect(finished)
        self.callback = done
        self.worker.finished.connect(self.complete)
        self.update_availability()
        if continuous:
            self.connection.hide()
            self.stop_mix.setEnabled(True)
            self.stop_mix.setToolTip(
                tr("Stop USB playback and restore the previous lighting")
            )
            self.stop_mix.show()
            self.lights.set_running(True)
        elif preview:
            self.lights.set_previewing(True)
        else:
            self.pages.setEnabled(False)
        if not continuous:
            self.stop_mix.setEnabled(False)
            for item in self.nav.buttons():
                item.setEnabled(False)
        self.message(msg)
        self.worker.start()
        return True

    @Slot()
    def complete(self):
        worker, callback = self.worker, self.callback
        if worker is None or callback is None:
            return
        self.worker = self.callback = None
        if worker.continuous:
            self.stop_mix.hide()
            self.connection.show()
            self.lights.set_running(False)
        elif worker.preview:
            self.lights.set_previewing(False)
        else:
            self.pages.setEnabled(True)
        for item in self.nav.buttons():
            item.setEnabled(True)
        self.detect()
        self.update_availability()
        self.update_background()
        if worker.error:
            self.message(worker.error, True)
        else:
            callback(worker.result)
        worker.deleteLater()
        if self.closing:
            QTimer.singleShot(0, self.close)

    def closeEvent(self, event):
        if self.worker:
            if self.worker.preview:
                self.closing = True
                self.lights.stop_preview.set()
            else:
                self.message(tr("Wait for the transfer to finish."), True)
            event.ignore()
            return
        if self.display.decoder is not None:
            self.closing = True
            self.display.decoder.requestInterruption()
            event.ignore()
            return
        self.closing = False
        if not self.lights.save_draft() and not confirm(
            self,
            tr("Couldn’t save draft"),
            tr("Close without saving the latest edits?"),
            tr("Close"),
        ):
            event.ignore()
            return
        self.poll.stop()
        event.accept()


def create_app():
    app = QApplication(["s75-studio"])
    app.setApplicationName("S75 Studio")
    app.setApplicationVersion(__version__)
    app.setDesktopFileName("s75-studio")
    app.setWindowIcon(QIcon(str(ASSETS / "studio.svg")))
    app.setStyle("Fusion")
    apply_theme(app, default_theme())
    translation = QTranslator(app)
    if LANGUAGE != "en" and translation.load(
        f"qtbase_{LANGUAGE}", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    ):
        app.installTranslator(translation)
    return app
