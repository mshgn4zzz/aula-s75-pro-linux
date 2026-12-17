from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QGridLayout, QStackedWidget, QWidget

from s75 import PROJECT_URL, __version__
from s75.i18n import tr
from s75.widgets.common import button, col, label, panel, row, tabs


def shortcuts(sections):
    page = QWidget()
    grid = QGridLayout(page)
    grid.setContentsMargins(0, 0, 0, 0)
    grid.setSpacing(12)
    for index, (heading, lines) in enumerate(sections):
        card, content = panel(margin=16, gap=7)
        content.addWidget(label(heading, "section"))
        for keys, action in lines:
            line = row()
            line.addWidget(label(keys, "good", True), 4)
            line.addWidget(label(action, "muted", True), 6)
            content.addLayout(line)
        grid.addWidget(card, index // 2, index % 2)
    return page


def keyboard_page():
    return shortcuts(
        [
            (
                tr("Key lighting"),
                [
                    ("Fn + \\", tr("Change effect")),
                    ("Fn + Tab", tr("Change color")),
                    ("Fn + ↑ / ↓", tr("Brighter or dimmer")),
                    ("Fn + ← / →", tr("Slower or faster")),
                ],
            ),
            (
                tr("Case lighting"),
                [
                    ("Fn + Z", tr("Top light strip")),
                    (tr("Fn + right Shift"), tr("Case effect")),
                    ("Fn + /", tr("Color in single-color mode")),
                    (tr("Fn + right Alt / Ctrl"), tr("Brightness or speed")),
                ],
            ),
            (
                tr("Keys"),
                [
                    ("Fn + Win", tr("Lock the Windows key")),
                    ("Fn + Backspace", tr("Battery level · enable in Keys")),
                    ("Fn + Home / End", "Page Up / Page Down"),
                    ("Fn + Del", "Insert"),
                    ("Fn + U / I / O", "Print Screen / Scroll Lock / Pause"),
                ],
            ),
            (
                tr("Connection and display"),
                [
                    ("Fn + 1 / 2 / 3", tr("Bluetooth slot. Hold for 3 seconds to pair")),
                    (tr("2.4 GHz"), tr("Use the paired USB receiver")),
                    (tr("Fn + knob"), tr("Hold to enter the display menu")),
                    (tr("Knob"), tr("Turn to choose, press to confirm")),
                ],
            ),
        ]
    )


def editing_page():
    return shortcuts(
        [
            (
                tr("Selecting keys"),
                [
                    (tr("Click"), tr("Edit a key’s color and effect")),
                    (tr("Ctrl + click"), tr("Toggle a key in the selection")),
                    ("Ctrl + A", tr("Select all keys")),
                    (tr("2–8 colors"), tr("Use + and −. Double-click a color to edit it.")),
                    ("Esc", tr("Deselect or stop playback")),
                ],
            ),
            (
                tr("Editing"),
                [
                    ("Ctrl + C / V", tr("Copy or paste key settings")),
                    ("Ctrl + Z", tr("Undo a change")),
                    ("Ctrl + Shift + Z", tr("Redo a change")),
                    ("Delete", tr("Turn selected keys off")),
                ],
            ),
            (
                tr("Lighting"),
                [
                    (tr("Preview"), tr("Try an effect for a few seconds")),
                    (tr("Apply"), tr("Save a preset or static colors to the keyboard")),
                    (tr("Start"), tr("Play a live animation over USB")),
                    (tr("Still frame"), tr("Keep one static frame for wireless use")),
                    (tr("Read colors"), tr("Capture one frame from the keyboard")),
                ],
            ),
            (
                tr("Application"),
                [
                    ("Alt + 1 … 5", tr("Switch pages")),
                    (tr("Battery"), tr("Check the battery range without interrupting a GIF")),
                    (tr("Profiles"), tr("Open or save lighting settings")),
                    (tr("Display"), tr("Drop a file onto the preview")),
                ],
            ),
        ]
    )


def about_page():
    page = QWidget()
    layout = col(page, gap=12)
    device, content = panel()
    content.addWidget(label(tr("USB and 2.4 GHz"), "section"))
    content.addWidget(
        label(
            tr(
                "USB takes priority. For 2.4 GHz, connect the paired receiver, unplug the cable and wake the keyboard. Check the udev rules if access is denied."
            ),
            "muted",
            True,
        )
    )
    content.addWidget(
        label(
            tr(
                "Profiles → Background playback keeps a timed effect running after you close the window. Fn + Backspace uses a separate input filter. Studio never saves keystrokes."
            ),
            "muted",
            True,
        )
    )
    layout.addWidget(device)
    project, info = panel()
    info.addWidget(label(f"S75 Studio  {__version__}", "section"))
    info.addWidget(
        label(
            tr(
                "Independent software based on AULA Studio by CESRB Creative LLC and AulaToolkit by livvaa. Unaffiliated with the keyboard manufacturer."
            ),
            "muted",
            True,
        )
    )
    info.addWidget(
        label(
            tr("Free software under GNU GPL version 3 or later. Provided without warranty."),
            "muted",
            True,
        )
    )
    links = row()
    for title, path in [
        (tr("Source code"), ""),
        (tr("Report an issue"), "/issues"),
        (tr("License"), "/blob/main/LICENSE"),
    ]:
        links.addWidget(
            button(
                title, lambda path=path: QDesktopServices.openUrl(QUrl(PROJECT_URL + path))
            )
        )
    links.addStretch()
    info.addLayout(links)
    layout.addWidget(project)
    layout.addStretch()
    return page


class Guide(QWidget):
    def __init__(self):
        super().__init__()
        box = col(self, gap=14)
        title = row()
        title.addWidget(label(tr("Help"), "title"))
        title.addStretch()
        self.pages = QStackedWidget()
        choices, self.tabs = tabs(
            self, [tr("Keyboard"), tr("Editor"), tr("About")], self.pages.setCurrentIndex
        )
        title.addLayout(choices)
        box.addLayout(title)
        for page in (keyboard_page(), editing_page(), about_page()):
            self.pages.addWidget(page)
        box.addWidget(self.pages, 1)
