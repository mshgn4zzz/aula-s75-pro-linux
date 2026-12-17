import json
import threading
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from PySide6.QtCore import QMimeData, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtTest import QTest

from s75.device import display, usb
from s75.device.macros import MacroUpload
from s75.layout import FN, KEYS
from s75.pages import settings
from s75.rgb.palette import GARLAND
from s75.widgets.theme import apply_theme
from tests.gui import StudioTest


def drag_event(pos, mime):
    try:
        return QDragEnterEvent(
            pos.toPointF(), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier
        )
    except TypeError:
        return QDragEnterEvent(pos, Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)


class Interface(StudioTest):
    def test_navigation_shortcuts_select_the_matching_section(self):
        for index in (1, 2, 3, 4, 0):
            QTest.keyClick(self.window, str(index + 1), Qt.AltModifier)
            self.flush()
            self.assertEqual(self.window.pages.currentIndex(), index)
            self.assertEqual(self.window.nav.checkedId(), index)
        usb.open_port.assert_not_called()

    def test_discovery_and_changing_pages_never_open_usb(self):
        for index in range(5):
            self.window.nav.button(index).click()
            self.flush()
            self.assertEqual(self.window.pages.currentIndex(), index)
        help_page = self.window.pages.currentWidget()
        for index in range(3):
            help_page.tabs.button(index).click()
            self.assertEqual(help_page.pages.currentIndex(), index)
        self.assertFalse(self.lights.animation.isActive())
        usb.open_port.assert_not_called()
        display.open_port.assert_not_called()

    def test_cable_removal_disables_every_write_and_preserves_drafts(self):
        window = self.window
        self.presets.mode.setData(GARLAND)
        profile = self.lights.profile()
        controls = [
            self.lights.test,
            self.lights.apply,
            self.lights.read,
            window.mapping.send,
            window.macros.send_macros,
            window.macros.send_layer,
            window.display.clock_button,
            window.charge,
        ]
        self.port.side_effect = usb.UsbError("offline")
        window.detect()
        self.assertTrue(all(not item.isEnabled() for item in controls))
        self.assertEqual(window.feedback.text(), "offline")
        dialog = settings.Settings(window, window)
        self.assertFalse(dialog.write_button.isEnabled())
        dialog.close()
        self.port.side_effect = None
        window.detect()
        self.assertTrue(all(item.isEnabled() for item in controls))
        self.assertFalse(window.display.send.isEnabled())
        self.assertEqual(profile, self.lights.profile())
        self.assertFalse(self.device.packets)

    def test_charge_is_requested_only_by_the_user(self):
        self.window.detect()
        self.assertFalse(self.device.packets)
        self.window.charge.click()
        self.wait(lambda: self.window.worker is None)
        self.assertEqual(self.device.packets, [usb.command(0xF6)])
        self.assertEqual(self.window.charge.text(), "0–5%")
        self.window.detect()
        self.assertEqual(len(self.device.packets), 1)

    def test_picker_does_not_cover_text_after_theme_switch(self):
        palette = self.presets.color_picker
        self.addCleanup(apply_theme, self.app, "light")
        for theme in ("light", "dark"):
            apply_theme(self.app, theme)
            for width, height in ((850, 600), (980, 658), (1176, 792), (1540, 900)):
                self.window.resize(width, height)
                for mode in (16, GARLAND, 1):
                    self.presets.mode.setData(mode)
                    self.flush()
                    self.assertLess(
                        palette.sample.geometry().right(), palette.hex.geometry().left()
                    )
                    self.assertGreaterEqual(
                        palette.hex.width(),
                        palette.hex.fontMetrics().horizontalAdvance(palette.hex.text()) + 4,
                    )
                    self.assertGreaterEqual(
                        self.lights.tools.height(), self.presets.minimumSizeHint().height()
                    )
                    self.assertLess(
                        self.lights.board.geometry().bottom(),
                        self.lights.tools.geometry().top(),
                    )
                    self.assertLess(
                        self.lights.tools.geometry().bottom(),
                        self.lights.apply.geometry().top(),
                    )
                    for choice in self.presets.schemes_group.buttons():
                        self.assertGreaterEqual(
                            choice.width(),
                            choice.fontMetrics().horizontalAdvance(choice.text()) + 4,
                        )

    def test_reorder_palette_by_pointer_and_keyboard(self):
        self.presets.mode.setData(GARLAND)
        palette = self.presets.color_picker
        palette.bar.add.click()
        self.flush()
        a, b, c = palette.stops
        first, second, third = palette.bar.items[:3]
        end = first.mapFromParent(third.geometry().center())
        QTest.mousePress(first, Qt.LeftButton)
        QTest.mouseMove(first, end)
        QTest.mouseRelease(first, Qt.LeftButton, Qt.NoModifier, end)
        self.assertEqual(palette.stops, (b, c, a))
        QTest.keyClick(third, Qt.Key_Left, Qt.AltModifier)
        self.assertEqual(palette.stops, (b, a, c))
        self.assertTrue(second.isChecked())
        self.lights.switch(1)
        self.editor.select({39})
        self.editor.pick_mode(6)
        self.editor.pick_scheme(1)
        self.editor.picker.bar.add.click()
        before = self.lights.profile()
        self.editor.picker.bar.move_stop(0, 2)
        self.assertEqual(self.lights.effects[39].extra[0], before["colors"][39])
        self.lights.undo()
        self.assertEqual(self.lights.profile(), before)

    def test_macro_project_can_be_edited_before_it_is_safe_to_send(self):
        self.window.switch(2)
        page = self.window.macros
        self.assertEqual(page.dest.count(), len(KEYS) - 1)
        self.assertEqual(page.dest.findData(FN), -1)
        page.key.setData(4)
        page.add()
        page.bind()
        with patch("s75.pages.macros.export_file") as save:
            page.save()
        project = json.loads(json.dumps(save.call_args.args[1]))
        page.library.clear()
        page.load(project)
        self.assertEqual(page.library, {0: [["Key down", 4]]})
        with self.assertRaises(ValueError):
            MacroUpload.prepare(page.library, page.maps[0])
        page.kind.setData("Key up")
        page.key.setData(4)
        page.add()
        upload = MacroUpload.prepare(page.library, page.maps[0])
        self.assertEqual(len(upload.layer), 576)
        self.assertFalse(self.device.packets)

    def test_invalid_key_project_does_not_replace_open_work(self):
        page = self.window.macros
        page.key.setData(4)
        page.add_tap()
        page.bind()
        for bad in (
            {
                "schema": 1,
                "kind": "mapping",
                "maps": [{"1": {"macro": 1, "mode": 0, "loops": 1}}, {}],
            },
            {
                "schema": 1,
                "kind": "macro-project",
                "maps": [{}, {}],
                "macros": {"0": [["Key up", 190]]},
            },
            {"schema": 1, "kind": "macro-project", "maps": [{}, {}], "macros": {"333": []}},
        ):
            with self.assertRaises(ValueError):
                page.load(bad)
            self.assertEqual(len(page.maps[0]), 1)
            self.assertEqual(len(page.library[0]), 3)
        self.assertFalse(self.device.packets)


class MediaInterface(StudioTest):
    def setUp(self):
        super().setUp()
        self.window.switch(3)
        self.page = self.window.display
        self.flush()

    def loaded(self):
        self.wait(lambda: self.page.decoder is None)

    def test_display_upload_delivers_progress_to_the_ui_thread(self):
        main_thread = threading.get_ident()
        workers, updates = [], []
        self.page.frames = [(Image.new("RGB", display.SIZE, "blue"), 100)]
        self.window.update_availability()

        def transfer(frames, report):
            workers.append(threading.get_ident())
            report(30)
            report(100)

        self.page.progress.valueChanged.connect(
            lambda n: updates.append((n, threading.get_ident()))
        )
        with (
            patch("s75.pages.display.confirm", return_value=True),
            patch("s75.pages.display.upload", side_effect=transfer),
        ):
            self.page.send.click()
            self.wait(lambda: self.window.worker is None)
        self.assertEqual(len(workers), 1)
        self.assertNotEqual(workers[0], main_thread)
        self.assertEqual(updates, [(30, main_thread), (100, main_thread)])
        self.assertTrue(self.page.progress.isHidden())
        self.assertTrue(self.page.send.isEnabled())
        self.assertFalse(self.device.packets)

    def test_drop_scrub_pause_and_replace(self):
        path = self.root / "example.gif"
        frames = [Image.new("RGB", (135, 240), color) for color in ("red", "green", "blue")]
        frames[0].save(path, save_all=True, append_images=frames[1:], duration=120)
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(path))])
        pos = self.page.rect().center()
        enter = drag_event(pos, mime)
        self.page.dragEnterEvent(enter)
        self.assertTrue(enter.isAccepted())
        drop = QDropEvent(pos.toPointF(), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
        self.page.dropEvent(drop)
        self.assertTrue(drop.isAccepted())
        self.loaded()
        self.assertEqual(len(self.page.frames), 3)
        self.assertTrue(self.page.timer.isActive())
        self.assertTrue(self.page.send.isEnabled())
        self.assertGreaterEqual(self.page.preview.width(), self.page.preview.pixmap().width())
        self.assertGreaterEqual(
            self.page.preview.height(), self.page.preview.pixmap().height()
        )
        self.page.timeline.setValue(2)
        self.assertTrue(self.page.paused)
        self.assertEqual(self.page.index, 2)
        self.assertFalse(self.page.timer.isActive())
        self.page.play.click()
        self.assertTrue(self.page.timer.isActive())
        self.window.switch(0)
        self.assertFalse(self.page.timer.isActive())
        self.window.switch(3)
        self.assertTrue(self.page.timer.isActive())
        self.page.open_image(self.root / "missing.png")
        self.loaded()
        self.assertFalse(self.page.send.isEnabled())
        self.assertFalse(self.page.frames)
        self.assertFalse(self.device.packets)

    def test_no_network_urls_or_multiple_files(self):
        for urls in (
            ["https://example.invalid/a.gif"],
            ["file://other/tmp/a.png"],
            ["file:///a.png", "file:///b.png"],
        ):
            mime = QMimeData()
            mime.setUrls([QUrl(url) for url in urls])
            event = drag_event(self.page.rect().center(), mime)
            self.page.dragEnterEvent(event)
            self.assertFalse(event.isAccepted())
            self.assertIsNone(self.page.decoder)

    def test_only_latest_requested_file_is_displayed(self):
        started = threading.Event()
        release = threading.Event()
        calls = []

        def decode(path, fit, cancelled):
            calls.append((path.name, fit))
            if len(calls) == 1:
                started.set()
                release.wait(3)
                if cancelled():
                    return [], False
            return [(Image.new("RGB", display.SIZE), 80)], False

        with patch("s75.pages.display.read_image", side_effect=decode):
            self.page.open_image(Path("first.png"))
            self.assertTrue(started.wait(1))
            self.page.open_image(Path("second.png"))
            self.page.fit.setData(1)
            self.page.open_image(Path("last.png"))
            release.set()
            self.loaded()
        self.assertEqual(calls, [("first.png", False), ("last.png", True)])
        self.assertIn("last.png", self.page.filename.text())
        self.assertFalse(self.page.transport.isVisible())
        self.assertTrue(self.page.send.isEnabled())

    def test_close_cancels_decoder_before_destroying_window(self):
        started = threading.Event()

        def decode(path, fit, cancelled):
            started.set()
            for _ in range(200):
                if cancelled():
                    break
                threading.Event().wait(0.005)
            return [], False

        with patch("s75.pages.display.read_image", side_effect=decode):
            self.page.open_image(Path("example.png"))
            self.assertTrue(started.wait(1))
            self.window.close()
            self.wait(lambda: not self.window.isVisible())
            self.assertIsNone(self.page.decoder)
