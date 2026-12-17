import logging
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QSignalBlocker, Qt, QThread, QTimer, Slot
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QProgressBar,
    QPushButton,
    QStackedLayout,
    QWidget,
)

from s75.device.display import SIZE, DisplayFrame, read_image, sync, upload
from s75.i18n import tr
from s75.widgets.colors import Track
from s75.widgets.common import Combo, button, col, confirm, label, panel, row, rule
from s75.widgets.icons import icon
from s75.widgets.theme import set_symbol

EXTENSIONS = {".gif", ".png", ".jpg", ".jpeg", ".webp"}


class Decoder(QThread):
    def __init__(self, path: Path, fit: bool):
        super().__init__()
        self.setObjectName("S75 image decoder")
        self.path = path
        self.fit = fit
        self.result: tuple[list[DisplayFrame], bool] | None = None
        self.error = ""

    def run(self):
        try:
            self.result = read_image(self.path, self.fit, self.isInterruptionRequested)
        except (
            OSError,
            ValueError,
            Image.DecompressionBombError,
            SyntaxError,
            EOFError,
            OverflowError,
        ) as exc:
            self.error = str(exc)
        except Exception:
            logging.getLogger(__name__).exception("Image decoder failed")
            self.error = tr("Couldn’t decode this image.")


class Display(QWidget):
    def __init__(self, host):
        super().__init__()
        self.host = host
        self.frames = []
        self.path = None
        self.decoder: Decoder | None = None
        self.pending = False
        self.paused = False
        self.index = 0
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.advance)
        self.setAcceptDrops(True)
        root = row(self, gap=36)
        root.addStretch(1)
        root.addLayout(self.viewer())
        root.addLayout(self.controls(), 5)
        root.addStretch(1)

    def viewer(self):
        layout = col(gap=10)
        layout.addStretch()
        device = QFrame()
        device.setObjectName("tft")
        device.setFixedSize(222, 380)
        stack = QStackedLayout(device)
        stack.setContentsMargins(3, 3, 3, 3)
        self.preview_stack = stack
        drop = QPushButton()
        drop.setObjectName("drop")
        drop.setCursor(Qt.CursorShape.PointingHandCursor)
        drop.setAccessibleName(tr("Open file"))
        drop.clicked.connect(self.pick)
        hints = col(drop, gap=12)
        hints.addStretch()
        glyph = label("")
        glyph.setPixmap(icon("upload", "#9cbaff", 34).pixmap(34, 34))
        glyph.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hints.addWidget(glyph)
        prompt = label(tr("Drop a file here\nor click to browse"), "dropHint", True)
        prompt.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hints.addWidget(prompt)
        size = label("135 × 240", "resolution")
        size.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hints.addWidget(size)
        hints.addStretch()
        stack.addWidget(drop)
        self.preview = label("")
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        stack.addWidget(self.preview)
        layout.addWidget(device)
        self.transport = QWidget()
        transport = row(self.transport, gap=6)
        self.play = button("", self.toggle, "quiet", "pause", tr("Pause preview"))
        self.play.setFixedSize(35, 32)
        transport.addWidget(self.play)
        self.timeline = Track(1, tr("Frame"))
        self.timeline.sliderPressed.connect(lambda: self.pause(True))
        self.timeline.picked.connect(self.seek)
        transport.addWidget(self.timeline, 1)
        self.number = label("1 / 1", "muted")
        transport.addWidget(self.number)
        self.transport.setFixedWidth(222)
        self.transport.hide()
        layout.addWidget(self.transport)
        layout.addStretch()
        return layout

    def controls(self):
        settings = col(gap=14)
        settings.addStretch()
        settings.addWidget(label(tr("Keyboard display"), "title"))
        settings.addWidget(
            label(
                tr("GIF, PNG, JPEG or WebP. Up to 141 frames at 135 × 240 pixels."),
                "muted",
                True,
            )
        )
        container, form = panel()
        self.filename = label(tr("Choose an image or animation."), "muted", True)
        form.addWidget(self.filename)
        line = row()
        line.addWidget(button(tr("Open file"), self.pick, glyph="open"))
        self.fit = Combo([(0, tr("Fill")), (1, tr("Fit"))])
        self.fit.setAccessibleName(tr("Image sizing"))
        self.fit.setToolTip(tr("Fill crops the edges. Fit keeps the entire image."))
        self.fit.currentIndexChanged.connect(self.prepare)
        line.addWidget(self.fit, 1)
        self.fit.setMinimumWidth(152)
        form.addLayout(line)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setValue(0)
        self.progress.hide()
        form.addWidget(self.progress)
        self.send = button(tr("Upload to keyboard"), self.send_image, "primary", "upload")
        self.send.setEnabled(False)
        form.addWidget(self.send)
        settings.addWidget(container)
        settings.addSpacing(4)
        settings.addWidget(rule())
        settings.addWidget(label(tr("Date and time"), "section"))
        settings.addWidget(
            label(tr("Set the keyboard clock to your computer’s local time."), "muted", True)
        )
        self.clock_button = button(tr("Sync clock"), self.clock, glyph="clock")
        settings.addWidget(self.clock_button)
        settings.addStretch()
        return settings

    def clock(self):
        self.host.run(
            tr("Syncing clock…"),
            sync,
            lambda stamp: self.host.message(tr("Clock synced at {stamp}.", stamp=stamp)),
        )

    def pick(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            tr("S75 Pro display image"),
            str(Path.home()),
            tr("Images (*.gif *.png *.jpg *.jpeg *.webp *.GIF *.PNG *.JPG *.JPEG *.WEBP)"),
        )
        if path:
            self.open_image(Path(path))

    def open_image(self, path: Path):
        self.path = path
        self.prepare()

    @staticmethod
    def _dropped(event) -> Path | None:
        urls = event.mimeData().urls()
        if len(urls) != 1 or not urls[0].isLocalFile() or urls[0].host():
            return None
        path = Path(urls[0].toLocalFile())
        return path if path.suffix.lower() in EXTENSIONS and path.is_file() else None

    def dragEnterEvent(self, event):
        if self._dropped(event) and self.isEnabled():
            event.acceptProposedAction()

    def dropEvent(self, event):
        path = self._dropped(event)
        if path and self.isEnabled():
            event.acceptProposedAction()
            self.open_image(path)

    def prepare(self, *_):
        if not self.path:
            return
        self.timer.stop()
        self.progress.hide()
        self.transport.hide()
        self.frames = []
        self.index = 0
        self.send.setEnabled(False)
        self.filename.setText(tr("Preparing preview…"))
        self.filename.setToolTip("")
        self.preview.clear()
        self.preview_stack.setCurrentIndex(0)
        if self.decoder is not None:
            self.pending = True
            self.decoder.requestInterruption()
            return
        self.decoder = Decoder(self.path, bool(self.fit.currentData()))
        self.decoder.finished.connect(self.decoded)
        self.decoder.start()

    @Slot()
    def decoded(self):
        job, self.decoder = self.decoder, None
        if job is None:
            return
        job.deleteLater()
        if self.host.closing:
            QTimer.singleShot(0, self.host.close)
            return
        if self.pending:
            self.pending = False
            self.prepare()
            return
        if job.error or not job.result or not job.result[0]:
            self.filename.setText(tr("Couldn’t open this file. Choose a different image."))
            self.filename.setToolTip(job.error)
            return
        self.frames, truncated = job.result
        title = job.path.name
        self.filename.setToolTip(title)
        short = self.filename.fontMetrics().elidedText(
            title, Qt.TextElideMode.ElideMiddle, max(150, self.filename.width() - 90)
        )
        self.filename.setText(
            tr("{name}  ·  Frames: {count}", name=short, count=len(self.frames))
            + (tr(" (first 141)") if truncated else "")
        )
        self.preview_stack.setCurrentIndex(1)
        self.send.setEnabled(self.host.connected and not self.host.worker)
        self.transport.setVisible(len(self.frames) > 1)
        with QSignalBlocker(self.timeline):
            self.timeline.setRange(0, len(self.frames) - 1)
        self.pause(False)

    def pause(self, paused):
        self.paused = paused
        set_symbol(self.play, "play" if paused else "pause")
        self.play.setToolTip(tr("Resume preview") if paused else tr("Pause preview"))
        self.play.setAccessibleName(self.play.toolTip())
        self.animate()

    def toggle(self):
        self.pause(not self.paused)

    def seek(self, index):
        self.index = index
        self.pause(True)

    def advance(self):
        if self.frames:
            self.index = (self.index + 1) % len(self.frames)
            self.animate()

    def animate(self):
        self.timer.stop()
        if not self.frames:
            return
        frame, delay = self.frames[self.index]
        width, height = SIZE
        pixels = frame.tobytes()
        image = QImage(pixels, width, height, width * 3, QImage.Format.Format_RGB888)
        pixmap = QPixmap.fromImage(image).scaled(
            202,
            360,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self.preview.setPixmap(pixmap)
        with QSignalBlocker(self.timeline):
            self.timeline.setValue(self.index)
        self.number.setText(f"{self.index + 1} / {len(self.frames)}")
        if len(self.frames) > 1 and self.isVisible() and not self.paused:
            self.timer.start(delay)

    def hideEvent(self, event):
        self.timer.stop()

    def showEvent(self, event):
        self.animate()

    def send_image(self):
        if not self.frames or not confirm(
            self,
            tr("Replace display image?"),
            tr(
                "This will replace the image on your S75 Pro. Keep the cable connected until the transfer finishes."
            ),
            tr("Upload"),
        ):
            return
        frames = tuple(self.frames)
        if self.host.run(
            tr("Uploading image…"),
            lambda report: upload(frames, report),
            lambda _: self.host.message(tr("Image uploaded.")),
            self.progress.setValue,
            finished=self.progress.hide,
        ):
            self.progress.setValue(0)
            self.progress.show()
