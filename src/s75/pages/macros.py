from PySide6.QtWidgets import QListWidget, QSpinBox, QWidget

from s75.device.bindings import map_block
from s75.device.macros import SLOTS, MacroUpload, macro_mapping_block, validate_project
from s75.i18n import tr
from s75.keymap import LAYERS, TARGET_NAMES, TARGETS, mapping_data
from s75.layout import FN, KEYS, indexed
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
)

EVENT_NAMES = {
    "Key down": tr("Press key"),
    "Key up": tr("Release key"),
    "Delay": tr("Delay"),
    "Mouse down": tr("Press mouse button"),
    "Mouse up": tr("Release mouse button"),
}
MOUSE = {1: tr("Left button"), 2: tr("Right button"), 3: tr("Middle button")}


class Macros(QWidget):
    def __init__(self, host):
        super().__init__()
        self.host = host
        self.library = {}
        self.maps: list[dict[int, int | dict[str, int]]] = [{}, {}]
        root = col(self, gap=15)
        top = row()
        top.addWidget(label(tr("Macros"), "title"))
        top.addStretch()
        top.addWidget(
            button(
                tr("Open project or layer"),
                lambda: import_file(self, self.load),
                "quiet",
                "open",
            )
        )
        top.addWidget(button(tr("Save project"), self.save, "quiet", "save"))
        root.addLayout(top)
        body = row(gap=16)
        left, a = panel()
        title = row()
        title.addWidget(label(tr("Sequence"), "section"))
        title.addStretch()
        title.addWidget(label(tr("Slot")))
        self.slot = QSpinBox()
        self.slot.setAccessibleName(tr("Slot"))
        self.slot.setRange(1, SLOTS)
        self.slot.setMinimumWidth(85)
        self.slot.valueChanged.connect(self.refresh)
        title.addWidget(self.slot)
        a.addLayout(title)
        self.events = QListWidget()
        self.events.setAccessibleName(tr("Sequence"))
        self.events.setMinimumHeight(105)
        a.addWidget(self.events, 1)
        self.empty = label(
            tr("Add an action on the right. Use Tap to add a press and a matching release."),
            "muted",
            True,
        )
        a.addWidget(self.empty)
        tools = row()
        tools.addWidget(button(tr("Up"), lambda: self.move_step(-1), glyph="up"))
        tools.addWidget(button(tr("Down"), lambda: self.move_step(1), glyph="down"))
        tools.addStretch()
        tools.addWidget(button(tr("Delete"), self.remove, glyph="trash"))
        a.addLayout(tools)
        body.addWidget(left, 6)
        right, b = panel(gap=10)
        right.setMinimumWidth(354)
        b.addWidget(label(tr("Action"), "section"))
        self.kind = Combo(EVENT_NAMES.items())
        self.kind.setAccessibleName(tr("Action"))
        self.kind.currentIndexChanged.connect(self.choices)
        b.addWidget(self.kind)
        line = row()
        self.key = Combo()
        self.key.setAccessibleName(tr("Key or mouse button"))
        line.addWidget(self.key, 1)
        self.duration = QSpinBox()
        self.duration.setRange(10, 65535)
        self.duration.setValue(100)
        self.duration.setSuffix(tr(" ms"))
        self.duration.setToolTip(tr("Length of a delay or a tap"))
        self.duration.setAccessibleName(tr("Duration"))
        self.duration.setMinimumWidth(124)
        line.addWidget(self.duration)
        b.addLayout(line)
        line = row()
        line.addWidget(button(tr("Add"), self.add), 1)
        self.tap = button(tr("Tap"), self.add_tap)
        line.addWidget(self.tap, 1)
        b.addLayout(line)
        b.addSpacing(3)
        b.addWidget(rule())
        b.addWidget(label(tr("Slot binding"), "section"))
        line = row()
        self.layer = Combo(enumerate(LAYERS))
        self.layer.setAccessibleName(tr("Target layer"))
        self.layer.currentIndexChanged.connect(self.refresh_bindings)
        line.addWidget(self.layer, 3)
        self.dest = Combo((i, n) for i, (n, _) in KEYS.items() if i != FN)
        self.dest.setAccessibleName(tr("Bind a macro to a key"))
        line.addWidget(self.dest, 2)
        b.addLayout(line)
        line = row()
        line.addWidget(button(tr("Assign"), self.bind), 1)
        line.addWidget(button(tr("Unbind"), self.unbind), 1)
        b.addLayout(line)
        self.bindings = label("", "muted", True)
        b.addWidget(self.bindings)
        b.addStretch()
        body.addWidget(right, 5)
        root.addLayout(body, 1)
        bottom = row()
        bottom.addWidget(
            label(
                tr(
                    "Writing replaces the macro library. Open your layer file first to keep other bindings."
                ),
                "muted",
                True,
            ),
            1,
        )
        self.send_macros = button(tr("Macros only"), lambda: self.apply(False))
        bottom.addWidget(self.send_macros)
        self.send_layer = button(tr("Macros and layer"), lambda: self.apply(True), "primary")
        bottom.addWidget(self.send_layer)
        root.addLayout(bottom)
        self.choices()
        self.refresh()
        self.refresh_bindings()

    def choices(self, *_):
        k = self.kind.currentData()
        self.key.clear()
        for v, name in MOUSE.items() if k.startswith("Mouse") else TARGETS:
            self.key.addItem(name, v)
        self.key.setEnabled(k != "Delay")
        self.tap.setEnabled(k != "Delay")

    def steps(self):
        return self.library.setdefault(self.slot.value() - 1, [])

    def refresh(self, *_):
        self.events.clear()
        for i, (kind, code) in enumerate(self.library.get(self.slot.value() - 1, [])):
            name = (
                str(code) + tr(" ms")
                if kind == "Delay"
                else (MOUSE if kind.startswith("Mouse") else TARGET_NAMES)[code]
            )
            self.events.addItem(f"{i + 1:02}      {EVENT_NAMES[kind]}     ·     {name}")
        self.empty.setVisible(not self.events.count())

    def add(self):
        k = self.kind.currentData()
        self.steps().append(
            [k, self.duration.value() if k == "Delay" else self.key.currentData()]
        )
        self.refresh()
        self.events.setCurrentRow(self.events.count() - 1)

    def add_tap(self):
        k = self.kind.currentData().split()[0]
        v = self.key.currentData()
        self.steps().extend(
            [[k + " down", v], ["Delay", self.duration.value()], [k + " up", v]]
        )
        self.refresh()
        self.events.setCurrentRow(self.events.count() - 1)

    def remove(self):
        i = self.events.currentRow()
        if i >= 0:
            self.steps().pop(i)
            self.refresh()
            self.events.setCurrentRow(min(i, self.events.count() - 1))

    def move_step(self, delta):
        i = self.events.currentRow()
        j = i + delta
        actions = self.steps()
        if 0 <= i < len(actions) and 0 <= j < len(actions):
            actions[i], actions[j] = actions[j], actions[i]
            self.refresh()
            self.events.setCurrentRow(j)

    def save(self):
        export_file(
            self,
            {
                "schema": 1,
                "kind": "macro-project",
                "macros": self.library,
                "maps": self.maps,
            },
            "S75-Macros.json",
        )

    def load(self, p):
        if not isinstance(p, dict):
            raise ValueError(tr("Choose a macro project or keymap"))
        if p.get("kind") == "macro-project":
            maps = mapping_data(p, macro_mapping_block)
            library = indexed(p.get("macros"), range(SLOTS))
            validate_project(library)
            self.library = library
        elif p.get("kind") == "mapping":
            maps = mapping_data(p, map_block)
        else:
            raise ValueError(tr("Choose a macro project or keymap"))
        self.maps = maps
        self.refresh()
        self.refresh_bindings()

    def refresh_bindings(self, *_):
        m = self.maps[self.layer.currentIndex()]
        text = [
            f"{KEYS[i][0]} → {v['macro'] + 1}" for i, v in m.items() if isinstance(v, dict)
        ]
        self.bindings.setToolTip(",  ".join(text))
        self.bindings.setText(
            tr("Bindings   ")
            + ",  ".join(text[:4])
            + (f"  +{len(text) - 4}" if len(text) > 4 else "")
            if text
            else tr("No macro bindings on this layer yet.")
        )

    def bind(self):
        if not self.steps():
            self.host.message(tr("Add actions to the selected slot first."), True)
            return
        self.maps[self.layer.currentIndex()][self.dest.currentData()] = {
            "macro": self.slot.value() - 1,
            "mode": 0,
            "loops": 1,
        }
        self.refresh_bindings()

    def unbind(self):
        m = self.maps[self.layer.currentIndex()]
        if isinstance(m.get(self.dest.currentData()), dict):
            del m[self.dest.currentData()]
        self.refresh_bindings()

    def apply(self, bind):
        idx = self.layer.currentIndex()
        m = self.maps[idx]
        lib = self.library
        try:
            upload = MacroUpload.prepare(lib, m if bind else None, idx == 1)
        except ValueError as e:
            self.host.message(str(e), True)
            return
        prompt = tr("Replace all macros on the keyboard with this project?")
        if not any(lib.values()):
            prompt = tr("This project is empty. Delete all macros from the keyboard?")
        if bind:
            prompt += tr(
                " This also replaces the entire “{layer}” layer. Assignments missing from this project will reset.",
                layer=LAYERS[idx],
            )
        if confirm(self, tr("Write macros?"), prompt):
            self.host.run(
                tr("Writing macros…"),
                upload.send,
                lambda _: self.host.message(tr("Project written to the keyboard.")),
            )
