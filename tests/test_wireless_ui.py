from unittest.mock import patch

import hidraw
from PySide6.QtCore import QTimer

from s75.device import radio, usb
from s75.rgb.palette import GARLAND
from s75.rgb.presets import studio_profile
from s75.rgb.profiles import DEFAULT
from tests.gui import StudioTest
from tests.test_radio import CONFIG, RadioPort


class WirelessUi(StudioTest):
    def setUp(self):
        super().setUp()
        self.peer = radio.Receiver(CONFIG["path"], 0x05AC, 0x024F, 2, 1)
        self.port.side_effect = usb.UsbError("wire unplugged")
        self.rf = RadioPort()
        self.lookup = self.enterContext(
            patch.object(radio, "find_receiver", return_value=self.peer)
        )
        self.enterContext(patch.object(hidraw, "device", return_value=self.rf))
        self.window.detect()
        self.flush()

    def test_hotplug_prefers_usb_and_keeps_radio_only_actions_separate(self):
        self.assertIn("2,4", self.window.connection.text())
        self.assertTrue(self.window.charge.isEnabled())
        self.assertTrue(self.lights.apply.isEnabled())
        self.assertFalse(self.lights.read.isEnabled())
        self.assertFalse(self.window.mapping.send.isEnabled())
        self.assertFalse(self.window.macros.send_macros.isEnabled())
        self.assertFalse(self.window.macros.send_layer.isEnabled())
        self.assertTrue(self.window.display.clock_button.isEnabled())
        self.assertFalse(self.rf.sent or self.device.packets)
        self.port.side_effect = None
        self.window.detect()
        self.assertIn("USB", self.window.connection.text())
        self.assertTrue(self.lights.read.isEnabled())
        self.assertTrue(self.window.mapping.send.isEnabled())
        self.assertTrue(self.window.macros.send_macros.isEnabled())
        self.assertFalse(self.rf.sent or self.device.packets)

    def test_receiver_charge_uses_percentage_and_clears_on_cable_switch(self):
        self.window.charge.click()
        self.wait(lambda: self.window.worker is None)
        self.assertEqual(self.window.charge.text(), "87%")
        self.assertFalse(self.device.packets)
        self.port.side_effect = None
        self.window.detect()
        self.assertNotEqual(self.window.charge.text(), "87%")

    def test_receiver_is_never_used_for_a_usb_task(self):
        called = []
        self.assertFalse(self.window.run("write", lambda: called.append(1), lambda _: None))
        self.assertFalse(called or self.rf.sent or self.device.packets)

    def test_radio_clock_uses_a_single_wireless_transaction(self):
        self.window.display.clock_button.click()
        self.wait(lambda: self.window.worker is None)
        self.assertEqual([m[0] for m in self.rf.sent], [32, 2, 12])
        self.assertEqual(self.rf.sent[-1][1:6], bytes([16, 0, 0, 1, 90]))
        self.assertEqual(self.rf.sent[-1][17:19], bytes([170, 85]))
        self.assertFalse(self.device.packets)

    def test_clicking_a_native_preset_over_radio_needs_confirmation_and_uses_no_usb(self):
        self.lights.load({**DEFAULT, "mode": 7, "rainbow": False, "color": "#b9d1ef"})
        with patch("s75.pages.lighting.confirm", return_value=False):
            self.lights.apply.click()
            self.flush()
            self.assertFalse(self.rf.sent)
        with patch("s75.pages.lighting.confirm", return_value=True):
            self.lights.apply.click()
            self.wait(lambda: self.window.worker is None)
        self.assertEqual([p[0] for p in self.rf.sent], [32, 2, 5])
        self.assertEqual(self.rf.sent[-1][3:7], bytes([7, 185, 209, 239]))
        self.assertFalse(self.window.feedback.property("error"))
        self.assertFalse(self.device.packets)

    def test_replug_during_confirmation_never_redirects_to_the_cable(self):
        self.lights.load(DEFAULT)

        def reconnect(*_args):
            self.port.side_effect = None
            self.window.detect()
            return True

        with patch("s75.pages.lighting.confirm", side_effect=reconnect):
            self.lights.apply.click()
            self.flush()
        self.assertFalse(self.window.worker or self.device.packets or self.rf.sent)

    def test_still_is_exactly_one_persistent_write_and_keeps_the_animation(self):
        self.lights.use_studio_profile(studio_profile(GARLAND))
        self.flush()
        self.assertTrue(self.lights.still.isEnabled())
        saved = self.lights.profile()

        def choose():
            dialog = self.app.activeModalWidget()
            dialog.timeline.setValue(49)
            dialog.save.click()

        QTimer.singleShot(0, choose)
        self.lights.still.click()
        self.wait(lambda: self.window.worker is None)
        self.assertEqual([b[0] for b in self.rf.sent], [32, 2, 5] + [20] * 21)
        self.assertFalse(self.device.packets)
        self.assertFalse(self.window.feedback.property("error"))
        self.assertEqual(saved, self.lights.profile())

    def test_radio_main_action_saves_native_reactive_mode_after_explicit_choice(self):
        from tests.test_onboard import reactive_profile

        self.lights.load(reactive_profile())
        self.flush()
        before = self.lights.profile()
        self.assertTrue(self.lights.apply.isEnabled())
        self.assertIn("память", self.lights.apply.text())
        chosen = []

        def select():
            dialog = self.app.activeModalWidget()
            dialog.tabs.button(1).click()
            chosen.append(dialog.mode.currentData())
            dialog.color.setData(1)
            dialog.save.click()

        QTimer.singleShot(0, select)
        self.lights.apply.click()
        self.wait(lambda: self.window.worker is None)
        self.assertEqual(chosen, [2])
        self.assertEqual([p[0] for p in self.rf.sent], [32, 2, 5])
        self.assertEqual(self.rf.sent[-1][3:7], bytes([2, 4, 192, 230]))
        self.assertEqual(self.rf.sent[-1][12:14], bytes([3, 4]))
        self.assertEqual(before, self.lights.profile())
        self.assertFalse(self.device.packets)

    def test_choose_eight_colors_on_radio_after_replug_never_writes_to_a_new_peer(self):
        from tests.test_onboard import STOPS

        self.lights.use_studio_profile(studio_profile(GARLAND, STOPS))
        self.flush()
        self.assertTrue(self.lights.apply.isEnabled())

        def change_peer():
            dialog = self.app.activeModalWidget()
            self.lookup.return_value = radio.Receiver(CONFIG["path"], 0x05AC, 0x024F, 5, 1)
            dialog.save.click()

        QTimer.singleShot(0, change_peer)
        self.lights.apply.click()
        self.flush()
        self.assertFalse(self.rf.sent or self.device.packets)
        self.assertTrue(self.window.feedback.property("error"))

    def open_animation(self):
        from PIL import Image

        self.window.switch(3)
        page = self.window.display
        path = self.root / "wireless.gif"
        images = [Image.new("RGB", (135, 240), (i, 30, 200)) for i in range(24)]
        images[0].save(path, save_all=True, append_images=images[1:], duration=80)
        page.open_image(path)
        self.wait(lambda: page.decoder is None)
        self.assertTrue(page.send.isEnabled())
        return page

    def test_wireless_display_can_choose_one_frame_without_sending_the_whole_animation(self):
        page = self.open_animation()
        page.sampling.setData(0)
        page.timeline.setValue(15)
        self.assertEqual(page.index, 15)
        self.assertTrue(page.paused)
        self.assertIn("2,4", page.send.text())
        with (
            patch("s75.pages.display.confirm", return_value=True) as consent,
            patch("s75.device.radio_display.pace", return_value=None),
        ):
            page.send.click()
            self.wait(lambda: self.window.worker is None)
        self.assertIn("2,4", consent.call_args.args[1])
        self.assertEqual([p[0] for p in self.rf.sent[:3]], [32, 2, 127])
        self.assertEqual(len(self.rf.sent), 2327)
        data = b"".join(p[3:31] for p in self.rf.sent[3:])
        from s75.device.display import encode

        self.assertEqual(data, encode([page.frames[15]], chunk=28))
        self.assertTrue(page.send.isEnabled())
        self.assertEqual(page.progress.value(), 100)
        self.assertFalse(self.device.packets)

    def test_smaller_wireless_clip_matches_preview_and_switching_to_usb_restores_all_frames(
        self,
    ):
        page = self.open_animation()
        page.sampling.setData(4)
        self.assertEqual(page.timeline.maximum(), 5)
        self.assertEqual(len(page.playlist), 6)
        self.assertEqual(len(page.frames), 24)
        with (
            patch("s75.pages.display.confirm", return_value=True),
            patch("s75.device.radio_display.upload", return_value=80) as send,
        ):
            page.send.click()
            self.wait(lambda: self.window.worker is None)
        self.assertEqual(send.call_args.args[:2], (self.peer, tuple(page.playlist)))
        self.assertEqual(sum(m for _, m in page.playlist), 1920)
        self.port.side_effect = None
        self.window.detect()
        self.flush()
        self.assertTrue(page.sampling.isHidden())
        self.assertEqual(len(page.playlist), 24)
        self.assertEqual(page.timeline.maximum(), 23)
        self.assertFalse(self.rf.sent or self.device.packets)

    def test_display_rejects_replug_and_cancel_before_sending_any_data(self):
        page = self.open_animation()
        with patch("s75.pages.display.confirm", return_value=False):
            page.send.click()
        self.assertFalse(self.rf.sent or self.device.packets or self.window.worker)

        def unplug(*_args):
            self.port.side_effect = None
            self.window.detect()
            return True

        with patch("s75.pages.display.confirm", side_effect=unplug):
            page.send.click()
            self.flush()
        self.assertFalse(self.rf.sent or self.device.packets or self.window.worker)
        self.assertTrue(self.window.feedback.property("error"))
