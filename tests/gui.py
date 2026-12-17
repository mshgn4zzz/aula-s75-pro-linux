import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication

from s75 import app
from tests.support import FakeDevice


class StudioTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or app.create_app()

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch("s75.background.SETTINGS", self.root / "background.json"))
        self.enterContext(patch("s75.background.ensure_running"))
        self.enterContext(patch("s75.power._sleep_lock", return_value=None))
        self.enterContext(
            patch("s75.background._entry", return_value=self.root / "login.desktop")
        )
        self.device = FakeDevice()
        for name in ("lighting", "settings"):
            self.enterContext(patch(f"s75.pages.{name}.DATA", self.root))
        self.enterContext(patch("s75.device.usb.hid.enumerate", return_value=[]))
        self.enterContext(patch("s75.device.usb.open_port", return_value=self.device))
        self.enterContext(patch("s75.device.display.open_port", side_effect=AssertionError))
        self.port = self.enterContext(patch("s75.app.find_port", return_value=b"/dev/mock"))
        self.window = app.Window()
        self.window.poll.stop()
        self.addCleanup(self.close_studio)
        self.window.show()
        self.lights = self.window.lights
        self.editor = self.lights.editor
        self.presets = self.lights.presets
        self.flush()

    def flush(self):
        for _ in range(3):
            self.app.processEvents()

    def wait(self, ready, seconds=5):
        deadline = time.monotonic() + seconds
        while not ready() and time.monotonic() < deadline:
            self.flush()
            time.sleep(0.005)
        self.flush()
        self.assertTrue(ready(), self.window.feedback.text())

    def close_studio(self):
        self.lights.stop_preview.set()
        if self.window.display.decoder:
            self.window.display.decoder.requestInterruption()
        self.wait(lambda: self.window.worker is None and self.window.display.decoder is None)
        self.window.close()
        self.window.deleteLater()
        self.flush()
