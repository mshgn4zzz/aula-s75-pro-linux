from PySide6.QtWidgets import QDialog, QSizePolicy, QWidget

from s75.i18n import tr
from s75.layout import Frame
from s75.rgb.scene import Scene
from s75.widgets.board import Keyboard
from s75.widgets.colors import Track
from s75.widgets.common import button, col, label, row


class StillDialog(QDialog):
    def __init__(self, parent: QWidget, frame: Frame, scene: Scene, instant: float):
        super().__init__(parent)
        self.initial = frame
        self.scene = scene
        self.instant = instant
        self.setWindowTitle(tr("Save a still frame"))
        self.resize(690, 450)
        box = col(self, margin=20, gap=12)
        box.addWidget(label(tr("Static lighting without the cable"), "title"))
        self.board = Keyboard()
        self.board.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.board.setAccessibleName(tr("Still frame for the keyboard"))
        box.addWidget(self.board, 1)
        timeline = row()
        timeline.addWidget(label(tr("Choose a frame")))
        self.timeline = Track(200, tr("Choose a frame"))
        self.timeline.picked.connect(self.scrub)
        timeline.addWidget(self.timeline, 1)
        self.time = label("", "good")
        self.time.setMinimumWidth(66)
        timeline.addWidget(self.time)
        box.addLayout(timeline)
        self.note = label("", "muted", True)
        box.addWidget(self.note)
        actions = row()
        actions.addStretch()
        cancel = button(tr("Cancel"), self.reject)
        cancel.setDefault(True)
        actions.addWidget(cancel)
        self.save = button(tr("Write frame"), self.accept, "primary", "save")
        self.save.setAutoDefault(False)
        actions.addWidget(self.save)
        box.addLayout(actions)
        self.scrub(0)

    def scrub(self, step: int):
        delta = step / 20
        colors = self.scene.frame(self.instant + delta) if step else self.initial
        self.time.setText(tr("+{seconds:.2f} s", seconds=delta))
        self.board.set_colors(colors)
        lit = any(any(rgb) for rgb in colors.values())
        self.save.setEnabled(lit)
        self.note.setText(
            tr(
                "This replaces the lighting on all 80 keys. The animation stays in Studio. The keyboard will keep this still frame."
            )
            if lit
            else tr("All keys are dark in this frame. Choose a different frame.")
        )


def choose_frame(parent: QWidget, frame: Frame, scene: Scene, instant: float) -> Frame | None:
    dialog = StillDialog(parent, frame, scene, instant)
    try:
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.save.isEnabled():
            return dialog.board.colors.copy()
        return None
    finally:
        dialog.deleteLater()
