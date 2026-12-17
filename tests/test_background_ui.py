import time
from itertools import islice
from threading import Event
from unittest.mock import Mock, patch

from PySide6.QtCore import QTimer

from s75 import background
from s75.device import battery_key, gauge, radio, usb
from s75.device.bindings import apply_map
from s75.device.macros import MacroUpload
from s75.rgb.palette import GARLAND
from s75.rgb.player import MixPlayer
from s75.rgb.presets import studio_profile
from s75.rgb.profiles import DEFAULT
from tests.gui import StudioTest
from tests.test_onboard import CYAN, PINK
from tests.test_radio import CONFIG, RadioPort


class BackgroundUi(StudioTest):
    def setUp(self):
        super().setUp()
        self.current = studio_profile(GARLAND, (PINK, CYAN))
        self.lights.use_studio_profile(self.current)
        self.prefs = background.Options(True, "function", self.lights.profile(), True)

    def test_selecting_a_preset_alone_does_not_replace_the_background_but_applying_it_does(
        self,
    ):
        background.store(self.prefs)
        self.lights.load({**DEFAULT, "mode": 7})
        self.assertEqual(self.prefs, background.load())
        self.lights.apply.click()
        self.wait(lambda: self.window.worker is None)
        self.assertEqual(background.load(), background.Options(True))
        self.assertFalse(self.window.stop_mix.isVisible())

    def test_a_failed_write_leaves_the_previous_effect_running(self):
        background.store(self.prefs)
        self.lights.load(DEFAULT)
        self.device.fail = True
        self.lights.apply.click()
        self.wait(lambda: self.window.worker is None)
        self.assertTrue(self.window.feedback.property("error"))
        self.assertEqual(background.load(), self.prefs)

    def test_saving_an_effect_over_radio_also_replaces_the_background_and_keeps_fn(self):
        background.store(self.prefs)
        self.port.side_effect = usb.UsbError("disconnected")
        peer = radio.Receiver(CONFIG["path"], 0x05AC, 0x024F, 2, 1)
        with (
            patch.object(radio, "find_receiver", return_value=peer),
            patch.object(radio.hid, "device", return_value=RadioPort()),
            patch("s75.pages.lighting.confirm", return_value=True),
        ):
            self.window.detect()
            self.lights.load(DEFAULT)
            self.lights.apply.click()
            self.wait(lambda: self.window.worker is None)
        self.assertEqual(background.load(), background.Options(True))

    def test_header_stop_clears_only_the_background_effect(self):
        background.store(self.prefs)
        self.window.update_background()
        self.flush()
        self.assertTrue(self.window.stop_mix.isVisible())
        self.window.stop_mix.click()
        self.assertEqual(background.load(), background.Options(True))
        self.assertFalse(self.device.packets)

    def test_dialog_previews_live_wireless_columns_without_sending_or_claiming_full_rgb(self):
        from s75.pages.background import BackgroundDialog

        dlg = BackgroundDialog(self.window, self.lights.profile(), wireless=True)
        self.addCleanup(dlg.close)
        dlg.show()
        self.flush()
        self.assertTrue(dlg.bars.isChecked())
        self.assertTrue(dlg.board.colors)
        self.assertIn("2,4", dlg.note.text())
        self.assertEqual(
            dlg.options(), background.Options(False, "function", self.lights.profile(), True)
        )
        self.assertFalse(background.SETTINGS.exists() or self.device.packets)

    def test_dialog_switches_the_meter_row_without_rewriting_the_fn_layer(self):
        background.store(self.prefs)

        def save():
            dlg = self.app.activeModalWidget()
            dlg.row_choice.setData("numbers")
            dlg.login.setChecked(True)
            dlg.save.click()

        QTimer.singleShot(0, save)
        self.window.edit_background()
        self.flush()
        self.assertEqual(background.load().row, "numbers")
        self.assertEqual(background.load().profile, self.prefs.profile)
        self.assertTrue(background.start_at_login())
        self.assertFalse(self.device.packets)

    def test_layer_updates_preserve_the_shortcut_and_reject_macro_conflicts_before_writing(
        self,
    ):
        background.store(self.prefs)
        with patch("s75.device.bindings.Controller") as open_port:
            apply_map({1: 40}, True)
            op, data = open_port.return_value.__enter__.return_value.write.call_args.args
            self.assertEqual(op, 0x27)
            self.assertEqual(data[battery_key.SLOT], battery_key.BATTERY_ACTION)
        with (
            patch("s75.device.macros.Controller") as open_port,
            self.assertRaises(usb.UsbError),
        ):
            MacroUpload.prepare({}, {103: 40}, True).send()
        open_port.assert_not_called()

    def test_continuous_editor_mode_uses_its_current_scene_even_if_a_different_effect_was_saved(
        self,
    ):
        background.store(self.prefs)
        scene = Mock(groups=[1], triggers=frozenset())
        scene.frame.return_value = {1: (34, 44, 55)}
        player = MixPlayer(scene, time.monotonic())
        port = Mock()
        port.battery.return_value = 5
        port.preview.side_effect = lambda frames, *args, **kwargs: list(islice(frames, 5))
        with (
            patch("s75.device.trigger.BatteryTrigger.open"),
            patch(
                "s75.device.trigger.BatteryTrigger.poll",
                side_effect=[False, True, False, True, False],
            ),
        ):
            frames = player.play(port, Event(), lambda _: None, continuous=True)
        original = scene.frame.return_value
        self.assertEqual(
            frames, [original, gauge.digits(100), original, gauge.digits(100), original]
        )
        self.assertEqual(port.battery.call_count, 1)
