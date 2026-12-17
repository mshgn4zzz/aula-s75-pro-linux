from PySide6.QtWidgets import QWidget

from s75.device.bindings import apply_map, map_block
from s75.i18n import tr
from s75.keymap import LAYERS, TARGET_NAMES, TARGETS, mapping_data
from s75.layout import FN, KEYS
from s75.pages.settings import Settings
from s75.widgets.board import Keyboard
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


class Mapping(QWidget):
    def __init__(self, host):
        super().__init__()
        self.host = host
        self.maps: list[dict[int, int]] = [{}, {}]
        self.current = 1
        root = col(self, gap=12)
        top = row()
        layers, self.layers = tabs(self, LAYERS, self.refresh)
        top.addLayout(layers)
        top.addStretch()
        top.addWidget(button("Fn + Backspace", self.host.edit_background, "quiet", "battery"))
        top.addWidget(button(tr("Settings"), self.configure, "quiet", "settings"))
        top.addWidget(
            button(tr("Open"), lambda: import_file(self, self.load), "quiet", "open")
        )
        top.addWidget(button(tr("Save"), self.save, "quiet", "save"))
        root.addLayout(top)
        self.board = Keyboard()
        self.board.editable = True
        self.board.pressed.connect(self.select)
        root.addWidget(self.board, 1)
        w, h = panel(True, 16, 10)
        a = col(gap=5)
        self.key = label("", "section")
        self.summary = label("", "muted")
        a.addWidget(self.key)
        a.addWidget(self.summary)
        h.addLayout(a, 1)
        h.addWidget(rule(True))
        self.target = Combo([(None, tr("Default"))] + TARGETS)
        self.target.setMinimumWidth(178)
        self.target.setAccessibleName(tr("New binding"))
        self.target.activated.connect(self.assign)
        h.addWidget(label(tr("Assign")))
        h.addWidget(self.target)
        h.addWidget(button(tr("Reset"), self.reset))
        h.addWidget(button(tr("Clear layer"), self.clear))
        root.addWidget(w)
        footer = row()
        footer.addWidget(
            label(
                tr("Pick a key and an action. Applying replaces the entire selected layer."),
                "muted",
                True,
            ),
            1,
        )
        self.send = button(tr("Apply layer"), self.apply, "primary", "check")
        footer.addWidget(self.send)
        root.addLayout(footer)
        self.refresh()

    def configure(self):
        dialog = Settings(self, self.host)
        dialog.exec()
        dialog.deleteLater()

    def layer(self):
        return self.maps[self.layers.checkedId()]

    def select(self, i, erase):
        if i == FN:
            self.host.message(tr("Fn switches layers and cannot be remapped."), True)
            return
        self.current = i
        if erase:
            self.reset()
        else:
            self.refresh()

    def assign(self, *_):
        code = self.target.currentData()
        if code is None or (code == KEYS[self.current][1] and self.layers.checkedId() == 0):
            self.reset()
        else:
            self.layer()[self.current] = code
            self.refresh()

    def reset(self):
        self.layer().pop(self.current, None)
        self.refresh()

    def clear(self):
        if self.layer() and confirm(
            self,
            tr("Clear draft?"),
            tr(
                "Remove all bindings from this draft layer? The keyboard will stay unchanged."
            ),
        ):
            self.layer().clear()
            self.refresh()

    def refresh(self, *_):
        m = self.layer()
        self.key.setText(tr("Key  ") + KEYS[self.current][0])
        self.summary.setText(tr("Bindings on layer   {count}", count=len(m)))
        self.target.setCurrentIndex(
            0 if self.current not in m else self.target.findData(m[self.current])
        )
        self.board.overrides = {
            i: TARGET_NAMES[v]
            .replace("Backspace", "Bksp")
            .replace("Space", "Spc")
            .replace("L ", "")
            .replace("R ", "")
            for i, v in m.items()
        }
        self.board.details = {
            index: f"{KEYS[index][0]} → {TARGET_NAMES[code]}" for index, code in m.items()
        }
        self.board.selected = self.current
        self.board.set_colors(
            {**dict.fromkeys(m, (59, 220, 192)), self.current: (85, 159, 255)}
        )

    def save(self):
        export_file(
            self, {"schema": 1, "kind": "mapping", "maps": self.maps}, "S75-Keys.json"
        )

    def load(self, p):
        if not isinstance(p, dict) or p.get("kind") != "mapping":
            raise ValueError(tr("Choose a keymap profile"))
        self.maps = mapping_data(p, map_block)
        self.refresh()

    def apply(self):
        idx = self.layers.checkedId()
        m = self.layer().copy()
        if confirm(
            self,
            tr("Replace key layer?"),
            tr(
                "{layer}. This draft contains {count} bindings. Other keys will revert to factory actions, including any macro bindings.",
                layer=LAYERS[idx],
                count=len(m),
            ),
        ):
            self.host.run(
                tr("Writing bindings…"),
                lambda: apply_map(m, idx == 1),
                lambda _: self.host.message(tr("Layer written. Check the reassigned keys.")),
            )
