import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from s75.device import gauge, radio, usb
from s75.rgb.palette import GARLAND
from s75.rgb.presets import studio_profile
from s75.rgb.rhythm import Motion
from tests.test_onboard import CYAN, PINK, reactive_profile
from tests.test_radio import CONFIG, RadioPort


class BackgroundTests(unittest.TestCase):
    def setUp(self):
        from s75 import background

        self.bg = background
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(
            patch.dict(
                os.environ,
                {"XDG_RUNTIME_DIR": str(self.home), "XDG_CONFIG_HOME": str(self.home)},
            )
        )
        self.config = self.home / "aula-studio" / "background.json"
        self.enterContext(patch.object(background, "SETTINGS", self.config))
        self.profile = studio_profile(GARLAND, (PINK, CYAN))

    def test_idle_defaults_do_not_start_or_write_anything(self):
        prefs = self.bg.load()
        self.assertFalse(prefs.active or prefs.shortcut or prefs.profile)
        self.assertFalse(self.config.exists())
        self.assertFalse(self.bg.start_at_login())

    def test_saves_software_motion_separately_and_can_stop_without_destroying_the_shortcut(
        self,
    ):
        prefs = self.bg.Options(True, "function", self.profile)
        self.bg.store(prefs)
        self.assertEqual(self.bg.load(), prefs)
        self.bg.stop_motion()
        self.assertEqual(self.bg.load(), self.bg.Options(True, "function", None))
        self.assertEqual(list(self.config.parent.iterdir()), [self.config])

    def test_a_file_cannot_select_an_unknown_input_or_start_reactive_monitoring(self):
        for value in (
            self.bg.Options(True, "all", self.profile),
            self.bg.Options(True, "numbers", reactive_profile()),
            self.bg.Options(1, "function", None),
        ):
            with self.assertRaises(ValueError):
                self.bg.store(value)
        self.assertFalse(self.config.exists())
        self.config.parent.mkdir()
        self.config.write_text(
            json.dumps({"schema": 1, "shortcut": "yes", "row": "function", "profile": None})
        )
        with self.assertRaises(ValueError):
            self.bg.load()

    def test_explicit_autostart_is_user_scoped_reversible_and_never_takes_an_unrelated_file(
        self,
    ):
        self.bg.set_login(True)
        path = self.home / "autostart" / "s75-studio-background.desktop"
        self.assertTrue(self.bg.start_at_login())
        self.assertIn("-m s75 --background", path.read_text())
        self.assertNotIn("sudo", path.read_text())
        self.bg.set_login(False)
        self.assertFalse(path.exists())
        path.write_text("custom desktop entry")
        for value in (True, False):
            with self.assertRaises(OSError):
                self.bg.set_login(value)
            self.assertEqual(path.read_text(), "custom desktop entry")

    def test_a_foreground_job_stops_background_access_until_the_job_ends(self):
        with self.bg.foreground(), self.bg.available() as keep:
            self.assertFalse(keep())
        with self.bg.available() as keep:
            self.assertTrue(keep())

    def test_a_second_helper_cannot_play_at_the_same_time(self):
        self.assertFalse(self.bg.running())
        with self.bg.singleton() as first:
            self.assertTrue(first and self.bg.running())
            with self.bg.singleton() as second:
                self.assertFalse(second)
        self.assertFalse(self.bg.running())


class Streaming(unittest.TestCase):
    def setUp(self):
        from s75.rgb import streaming

        self.stream = streaming
        self.peer = radio.Receiver(CONFIG["path"], 0x05AC, 0x024F, 2, 1)
        self.port = RadioPort()
        self.enterContext(patch.object(radio, "find_receiver", return_value=self.peer))
        self.enterContext(patch.object(radio.hid, "device", return_value=self.port))
        self.motion = Motion(studio_profile(16, (PINK, CYAN)))

    def test_releasing_a_key_returns_to_whatever_effect_was_playing_on_the_next_frame(self):
        fake = Mock()
        original = dict.fromkeys(gauge.digits(100), (20, 80, 40))
        fake.colors.return_value = original
        fake.battery.return_value = 3
        with self.stream.Wired(fake, self.motion, "function") as stream:
            for index, down in enumerate((False, True, False, True, False)):
                stream.show(index / 20, down)
        frames = [c.args[0] for c in fake.live.call_args_list]
        self.assertEqual(
            frames,
            [
                self.motion.scene.frame(0),
                gauge.digits(60),
                self.motion.scene.frame(0.10),
                gauge.digits(60),
                self.motion.scene.frame(0.20),
                original,
            ],
        )
        fake.write.assert_not_called()
        self.assertEqual(fake.battery.call_count, 1)

    def test_no_motion_press_restores_the_actual_snapshot_on_release_without_a_profile_write(
        self,
    ):
        fake = Mock()
        fake.battery.return_value = 4
        fake.colors.return_value = dict.fromkeys(gauge.digits(100), (111, 0, 9))
        with self.stream.Wired(fake, None, "function") as stream:
            stream.show(0, True)
        self.assertEqual(
            [c.args[0] for c in fake.live.call_args_list],
            [gauge.digits(90), fake.colors.return_value],
        )
        fake.write.assert_not_called()

    def test_wireless_repeat_uses_the_existing_session_and_never_writes_flash(self):
        with radio.verified(self.peer) as (port, level):
            stream = self.stream.Wireless(port, level, self.motion, "function")
            for n, pressed in enumerate((False, True, False, True, False)):
                stream.show(n / 20, pressed)
        battery, identity, *reports = self.port.sent
        self.assertEqual([battery[0], identity[0]], [32, 2])
        self.assertEqual([r[0] for r in reports], [11] * 5)
        for i in (1, 3):
            self.assertEqual(reports[i], gauge.radio_gauge(87))
        for i in (0, 2, 4):
            bars = self.motion.radio_frame(i / 20)
            self.assertEqual(
                reports[i], radio.music_packet(bars.front, bars.back, bars.heights, 80)
            )
        self.assertFalse(self.port.opened)

    def test_key_only_mode_does_not_replace_native_effects_with_a_fixed_scene(self):
        with radio.verified(self.peer) as (port, level):
            stream = self.stream.Wireless(port, level, None, "function")
            stream.show(0, True)
            stream.show(0.1, False)
            stream.show(0.101, True)
        self.assertEqual([r[0] for r in self.port.sent], [32, 2, 11, 11])

    def test_disconnected_device_is_not_given_any_further_reports(self):
        fake = Mock()
        fake.battery.return_value = 2
        fake.live.side_effect = OSError("unplugged")
        with (
            self.assertRaises(OSError),
            self.stream.Wired(fake, self.motion, "function") as stream,
        ):
            stream.show(0, False)
        fake.live.assert_called_once()
        fake.write.assert_not_called()


class Helper(unittest.TestCase):
    def setUp(self):
        from s75 import background, daemon

        self.bg, self.worker = background, daemon
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {"XDG_RUNTIME_DIR": str(self.home)}))
        self.enterContext(patch.object(background, "SETTINGS", self.home / "background.json"))
        self.opts = background.Options(True)
        self.peer = radio.Receiver(CONFIG["path"], 0x05AC, 0x024F, 2, 1)

    def test_idle_task_does_not_query_the_keyboard_or_open_inputs_without_permission(self):
        with (
            patch.object(usb, "Controller", side_effect=AssertionError),
            patch.object(self.worker.BatteryTrigger, "open", side_effect=AssertionError),
            patch.object(self.worker, "connection", side_effect=AssertionError),
        ):
            self.assertEqual(self.worker.run(), 0)

    def test_no_profile_does_no_work_before_the_chord_and_has_no_wait_after_release(self):
        button = Mock()
        button.pressed = False
        button.poll.side_effect = [True, False, True, False]
        checks = iter([True] * 4 + [False])
        timeline = []

        def record(now, down):
            timeline.append(down)

        stream = Mock(interval=0.05)
        stream.show.side_effect = record
        with patch.object(self.worker, "stream") as start:
            start.return_value.__enter__.return_value = stream
            self.worker.play(None, self.opts, button, lambda: next(checks))
        self.assertEqual(timeline, [True, True])
        self.assertEqual(start.call_count, 2)

    def test_active_scene_resumes_immediately_on_release_without_reopening_the_device(self):
        p = self.bg.Options(True, "function", studio_profile(GARLAND, (PINK, CYAN)))
        button = Mock()
        button.poll.side_effect = [False, True, False, True, False]
        checks = iter([True] * 5 + [False])
        with patch.object(self.worker, "stream") as start:
            stream = start.return_value.__enter__.return_value
            stream.interval = 0.05
            self.worker.play(None, p, button, lambda: next(checks))
        self.assertEqual(
            [x.args[1] for x in stream.show.call_args_list], [False, True, False, True, False]
        )
        start.assert_called_once()
        self.assertIsNotNone(start.call_args.args[1])

    def test_wireless_animation_is_opt_in_and_does_not_replace_the_keyboard_profile(self):
        p = self.bg.Options(True, "numbers", studio_profile(16, (PINK, CYAN)))
        button = Mock()
        button.poll.side_effect = [False, True, False]
        checks = iter([True] * 3 + [False])
        with patch.object(self.worker, "stream") as start:
            start.return_value.__enter__.return_value.interval = 0.065
            self.worker.play(self.peer, p, button, lambda: next(checks))
        start.assert_called_once_with(self.peer, None, "numbers")

    def test_foreground_has_priority_and_cannot_interleave_an_update_with_a_live_frame(self):
        import threading

        first = threading.Event()
        order = []

        def play():
            with self.bg.available() as keep:
                first.set()
                while keep():
                    first.wait(0.001)
                order.append("yield")

        thread = threading.Thread(target=play, daemon=True)
        thread.start()
        self.assertTrue(first.wait(1.0))
        with self.bg.foreground():
            order.append("apply")
        thread.join(1)
        self.assertEqual(order, ["yield", "apply"])
