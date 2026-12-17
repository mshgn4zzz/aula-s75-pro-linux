from PySide6.QtWidgets import QCheckBox, QDialog, QFormLayout

from s75.device.usb import Controller, tagged
from s75.i18n import tr
from s75.storage import DATA, read_json, write_json
from s75.widgets.common import (
    Combo,
    button,
    col,
    confirm,
    label,
    row,
    rule,
)

DEFAULTS = {"win": False, "f4": False, "tab": False, "fn": 0, "sleep": 0, "response": 1}


def settings_packet(opts):
    if not isinstance(opts, dict) or not DEFAULTS.keys() <= opts.keys():
        raise ValueError(tr("Invalid keyboard settings"))
    if any(type(opts[k]) is not bool for k in ("win", "f4", "tab")):
        raise ValueError(tr("Invalid shortcut lock"))
    for key, allowed in [
        ("fn", range(2)),
        ("sleep", range(4)),
        ("response", range(1, 6)),
    ]:
        if type(opts[key]) is not int or opts[key] not in allowed:
            raise ValueError(tr("Invalid keyboard settings"))
    return tagged(
        [
            0,
            1,
            opts["win"],
            opts["f4"],
            opts["tab"],
            opts["fn"],
            opts["sleep"],
            0,
            opts["response"],
        ]
    )


class Settings(QDialog):
    def __init__(self, parent, host):
        super().__init__(parent)
        self.host = host
        self.setWindowTitle(tr("S75 Pro settings"))
        self.setMinimumWidth(496)
        root = col(self, 22, 14)
        root.addWidget(label(tr("Keyboard settings"), "title"))
        root.addWidget(
            label(
                tr("These are local values. Writing replaces every setting in this window."),
                "muted",
                True,
            )
        )
        self.fields: dict[str, Combo | QCheckBox] = {}
        form = QFormLayout()
        form.setSpacing(12)
        for k, title, options in [
            (
                "sleep",
                tr("Sleep"),
                [
                    tr("Never"),
                    tr("After 1 minute"),
                    tr("After 5 minutes"),
                    tr("After 30 minutes"),
                ],
            ),
            ("fn", tr("Fn layer"), [tr("While holding Fn"), tr("Toggle on press")]),
            (
                "response",
                tr("Debounce"),
                [tr("1  ·  Fast response"), "2", "3", "4", tr("5  ·  Strong filter")],
            ),
        ]:
            combo = Combo(enumerate(options, 1 if k == "response" else 0))
            combo.setAccessibleName(title)
            combo.setMinimumWidth(230)
            self.fields[k] = combo
            form.addRow(title, combo)
        root.addLayout(form)
        root.addWidget(rule())
        root.addWidget(label(tr("Lock shortcuts"), "section"))
        for k, title in [("win", "Win"), ("f4", "Alt + F4"), ("tab", "Alt + Tab")]:
            self.fields[k] = QCheckBox(title)
            root.addWidget(self.fields[k])
        root.addWidget(rule())
        foot = row()
        foot.addWidget(button(tr("Default"), lambda: self.load(DEFAULTS), "quiet"))
        foot.addStretch()
        foot.addWidget(button(tr("Cancel"), self.reject))
        self.write_button = button(tr("Write…"), self.send, "primary")
        self.write_button.setEnabled(bool(host.connected and not host.worker))
        foot.addWidget(self.write_button)
        root.addLayout(foot)
        self.path = DATA / "settings.json"
        try:
            self.load(read_json(self.path))
        except (OSError, ValueError, TypeError, KeyError):
            self.load(DEFAULTS)

    def load(self, opts):
        settings_packet(opts)
        for k, w in self.fields.items():
            (w.setChecked if isinstance(w, QCheckBox) else w.setData)(opts[k])

    def send(self):
        opts = {
            k: w.isChecked() if isinstance(w, QCheckBox) else w.currentData()
            for k, w in self.fields.items()
        }
        data = settings_packet(opts)
        if not confirm(
            self,
            tr("Write all settings?"),
            tr(
                "This replaces sleep, Fn, debounce and shortcut locks. Key bindings and lighting will stay unchanged."
            ),
        ):
            return

        def send():
            with Controller() as c:
                c.write(0x17, data, b2=1, apply=False)

        def done(_):
            try:
                write_json(self.path, opts)
                self.host.message(tr("Sent settings to the keyboard."))
            except OSError:
                self.host.message(tr("Settings sent. Couldn’t save the local copy."), True)

        self.accept()
        self.host.run(tr("Sending settings…"), send, done)
