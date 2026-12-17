from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from s75.i18n import tr
from s75.storage import read_json, write_json
from s75.widgets.theme import set_symbol


def layout(orientation, widget=None, margin=0, gap=10):
    box = orientation(widget)
    box.setContentsMargins(margin, margin, margin, margin)
    box.setSpacing(gap)
    return box


def row(*args, **kwargs):
    return layout(QHBoxLayout, *args, **kwargs)


def col(*args, **kwargs):
    return layout(QVBoxLayout, *args, **kwargs)


def panel(horizontal=False, margin=18, gap=12):
    w = QFrame()
    w.setObjectName("panel")
    return w, (row if horizontal else col)(w, margin, gap)


def rule(vertical=False):
    w = QFrame()
    w.setObjectName("rule")
    (w.setFixedWidth if vertical else w.setFixedHeight)(1)
    return w


def label(text, style="", wrap=False):
    w = QLabel(text)
    w.setTextFormat(Qt.TextFormat.PlainText)
    w.setObjectName(style)
    w.setWordWrap(wrap)
    return w


def button(text, fn=None, style="", glyph=None, tip=None):
    b = QPushButton(text)
    b.setObjectName(style)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    if glyph:
        b.setIconSize(QSize(18, 18))
        set_symbol(b, glyph, "action" if style == "primary" else "muted")
    if fn:
        b.clicked.connect(lambda _: fn())
    if tip:
        b.setToolTip(tip)
        b.setAccessibleName(tip)
    return b


def tabs(parent, names, fn):
    box = row(gap=3)
    group = QButtonGroup(parent)
    for i, name in enumerate(names):
        b = button(name, style="tab")
        b.setCheckable(True)
        group.addButton(b, i)
        box.addWidget(b)
    group.button(0).setChecked(True)
    group.idClicked.connect(fn)
    return box, group


class Combo(QComboBox):
    def __init__(self, items=()):
        super().__init__()
        self.setMaxVisibleItems(12)
        self.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.setMinimumContentsLength(4)
        for val, name in items:
            self.addItem(name, val)

    def setData(self, value):
        idx = self.findData(value)
        if idx < 0:
            raise ValueError(tr("Unknown profile option"))
        self.setCurrentIndex(idx)

    def wheelEvent(self, e):
        if self.hasFocus():
            super().wheelEvent(e)
        else:
            e.ignore()


def confirm(parent, title, text, action=None):
    msg = QMessageBox(QMessageBox.Icon.Question, title, text, parent=parent)
    cancel = msg.addButton(tr("Cancel"), QMessageBox.ButtonRole.RejectRole)
    ok = msg.addButton(action or tr("Apply"), QMessageBox.ButtonRole.AcceptRole)
    msg.setTextFormat(Qt.TextFormat.PlainText)
    msg.setDefaultButton(cancel)
    msg.setEscapeButton(cancel)
    msg.exec()
    return msg.clickedButton() is ok


def export_file(parent, data, name):
    path, _ = QFileDialog.getSaveFileName(
        parent, tr("Save profile"), str(Path.home() / name), "JSON (*.json)"
    )
    if path:
        try:
            write_json(path, data)
        except (OSError, TypeError, ValueError) as e:
            QMessageBox.warning(parent, tr("Couldn’t save"), str(e))


def import_file(parent, load):
    path, _ = QFileDialog.getOpenFileName(
        parent, tr("Open profile"), str(Path.home()), "JSON (*.json)"
    )
    if path:
        try:
            load(read_json(path))
        except (
            OSError,
            TypeError,
            ValueError,
            KeyError,
            AttributeError,
            IndexError,
            OverflowError,
        ) as e:
            QMessageBox.warning(
                parent, tr("Check your profile file"), str(e) or tr("Unsupported format")
            )
