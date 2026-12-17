from unittest.mock import patch

from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest

from s75.device import usb
from s75.device.bindings import static_packets
from s75.device.lighting import LightUpload
from s75.layout import KEYS
from s75.rgb.palette import GARLAND
from s75.rgb.presets import studio_profile
from tests.gui import StudioTest


class StillFrames(StudioTest):
    def setUp(self):
        super().setUp()
        self.lights.use_studio_profile(studio_profile(GARLAND))
        self.flush()

    def test_capture_is_only_available_for_a_connected_timed_animation(self):
        self.assertTrue(self.lights.still.isVisible() and self.lights.still.isEnabled())
        self.lights.switch(2)
        self.assertFalse(self.lights.still.isVisible())
        self.lights.switch(1)
        self.editor.select({39})
        self.assertFalse(self.lights.still.isVisible())
        self.editor.pick_mode(2)
        self.assertFalse(self.lights.still.isVisible())
        self.editor.pick_mode(16)
        self.assertTrue(self.lights.still.isVisible())
        self.port.side_effect = usb.UsbError("offline")
        self.window.detect()
        self.assertFalse(self.lights.still.isEnabled())
        self.assertFalse(self.device.packets)

    def test_scrub_and_cancel_do_not_change_either_draft_or_the_keyboard(self):
        before = self.lights.profile(), self.lights.paint_profile()
        self.lights.animation.stop()
        first = self.lights.board.colors.copy()
        captures = []

        def inspect():
            dialog = self.app.activeModalWidget()
            try:
                captures.append(dialog.board.colors.copy())
                dialog.timeline.setValue(37)
                captures.append(dialog.board.colors.copy())
                dialog.timeline.setValue(0)
                captures.append(dialog.board.colors.copy())
            finally:
                QTest.keyClick(dialog, Qt.Key.Key_Escape)

        QTimer.singleShot(0, inspect)
        self.lights.still.click()
        self.flush()
        self.assertEqual(len(captures), 3)
        self.assertEqual(captures[0], first)
        self.assertNotEqual(captures[1], first)
        self.assertEqual(captures[2], first)
        self.assertEqual((self.lights.profile(), self.lights.paint_profile()), before)
        self.assertFalse(self.device.packets)

    def test_confirm_sends_exactly_the_displayed_frame_with_brightness_already_applied(self):
        self.presets.bright.slider.setValue(2)
        profile = self.lights.profile()
        captured = {}

        def accept():
            dialog = self.app.activeModalWidget()
            dialog.timeline.setValue(51)
            captured.update(dialog.board.colors)
            dialog.save.click()

        QTimer.singleShot(0, accept)
        with patch.object(LightUpload, "send", autospec=True, return_value=captured) as send:
            self.lights.still.click()
            self.wait(lambda: self.window.worker is None)
        self.assertEqual(set(captured), set(KEYS))
        self.assertLessEqual(max(max(rgb) for rgb in captured.values()), 102)
        send.assert_called_once_with(LightUpload(*static_packets(captured, 5)))
        self.assertEqual(self.lights.profile(), profile)
        self.assertFalse(self.window.feedback.property("error"))
        self.assertTrue(self.lights.still.isEnabled())
        self.assertFalse(self.device.packets)

    def test_snapshot_during_playback_waits_for_stop_and_still_requires_confirmation(self):
        captured = []

        def cancel(parent, frame, scene, instant):
            captured.append((frame, self.window.worker is None, self.lights.running))

        with (
            patch.object(usb.Controller, "stored_light", return_value=None),
            patch("s75.pages.lighting.choose_frame", side_effect=cancel) as choose,
            patch.object(usb.Controller, "write", side_effect=AssertionError) as write,
        ):
            self.lights.apply.click()
            self.wait(lambda: self.lights.player and self.lights.player.last is not None)
            self.wait(lambda: len(self.device.packets) > 30)
            shown = self.lights.board.colors.copy()
            self.lights.still.click()
            self.wait(lambda: self.window.worker is None)
            choose.assert_called_once()
            write.assert_not_called()
        self.assertEqual(captured, [(shown, True, False)])
        self.assertTrue(self.lights.still.isEnabled())

    def test_disconnect_during_confirmation_never_opens_a_write_transaction(self):
        def disconnect():
            dialog = self.app.activeModalWidget()
            self.port.side_effect = usb.UsbError("offline")
            self.window.detect()
            dialog.save.click()

        QTimer.singleShot(0, disconnect)
        with patch.object(LightUpload, "send") as send:
            self.lights.still.click()
            self.flush()
            send.assert_not_called()
        self.assertFalse(self.lights.still.isEnabled())
        self.assertFalse(self.device.packets)

    def test_reconnecting_the_same_device_path_invalidates_the_pending_confirmation(self):
        def reconnect():
            dialog = self.app.activeModalWidget()
            self.port.side_effect = usb.UsbError("offline")
            self.window.detect()
            self.port.side_effect = None
            self.window.detect()
            dialog.save.click()

        QTimer.singleShot(0, reconnect)
        with patch.object(LightUpload, "send") as send:
            self.lights.still.click()
            self.flush()
            send.assert_not_called()
        self.assertTrue(self.window.connected)
        self.assertTrue(self.window.feedback.property("error"))
        self.assertFalse(self.device.packets)

    def test_an_unmatched_device_readback_is_not_reported_as_a_success(self):
        before = self.lights.profile()

        def confirm():
            self.app.activeModalWidget().save.click()

        QTimer.singleShot(0, confirm)
        self.lights.still.click()
        self.wait(lambda: self.window.worker is None)
        self.assertTrue(self.window.feedback.property("error"))
        self.assertEqual(self.lights.profile(), before)
        self.assertIn(usb.command(0x13, count=1), self.device.packets)
        self.assertIn(usb.command(0x23, count=9), self.device.packets)
        self.assertEqual(self.device.packets.count(usb.command(0xF5, count=9)), 1)
        self.assertFalse(
            any(usb.command(op) in self.device.packets for op in (0x20, 0x28, 0x72))
        )
