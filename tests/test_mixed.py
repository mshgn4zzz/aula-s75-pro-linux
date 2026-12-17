import json
import os
import struct
import tempfile
import time
import unittest
from pathlib import Path
from threading import Event
from unittest.mock import patch

from PySide6.QtWidgets import QApplication

from s75 import app
from s75.device import usb
from s75.layout import KEYS
from tests.support import FakeDevice, sample

BLACK = (0, 0, 0)


class Mixed(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or app.create_app()

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.device = FakeDevice()
        for p in (
            patch("s75.pages.lighting.DATA", Path(folder.name)),
            patch("s75.app.find_port", return_value=b"/dev/virtual"),
            patch("s75.device.usb.open_port", return_value=self.device),
            patch("s75.device.usb.hid.enumerate", return_value=[]),
        ):
            p.start()
            self.addCleanup(p.stop)
        self.window = self.open()
        self.lights = self.window.lights
        self.lights.switch(1)
        self.app.processEvents()

    def open(self):
        window = app.Window()
        window.show()
        self.app.processEvents()
        self.addCleanup(self.close, window)
        return window

    def close(self, window):
        if window.worker:
            window.lights.stop_preview.set()
            self.wait(lambda: window.worker is None)
        window.close()
        self.app.processEvents()

    def wait(self, pred, timeout=5.0):
        end = time.monotonic() + timeout
        while not pred() and time.monotonic() < end:
            self.app.processEvents()
            time.sleep(0.003)
        self.assertTrue(pred(), self.window.feedback.text())

    def test_one_board_four_kinds_of_light(self):
        lights = self.lights
        editor = lights.editor
        editor.select((56,))
        editor.gallery.buttons[6].click()
        editor.select((57,))
        editor.gallery.buttons[16].click()
        editor.speed.setValue(4)
        editor.directions[1].click()
        editor.set_color("#00ff00")
        editor.select((58,))
        editor.gallery.buttons[2].click()
        editor.set_color("#ff3300")
        editor.select((39,))
        editor.gallery.buttons[1].click()
        editor.set_color("#112233")
        f, g = lights.frame(10), lights.frame(10.73)
        self.assertEqual(set(f), set(KEYS))
        self.assertNotEqual(f[56], g[56])
        self.assertNotEqual(f[57], g[57])
        self.assertEqual((f[57][0], g[57][2]), (0, 0))
        self.assertEqual(f[58], BLACK)
        self.assertEqual(f[39], (17, 34, 51))
        self.assertEqual(g[39], f[39])
        self.assertEqual(f[1], BLACK)
        self.assertEqual(lights.apply.text(), "Запустить")
        self.assertTrue(lights.animation.isActive())
        self.assertFalse(self.device.packets)

    def test_reactive_pixels_only_light_on_their_own_press(self):
        lights = self.lights
        lights.load(sample())
        scene = lights.scene
        self.assertEqual(set(scene.triggers), {58, 59})
        a, b = scene.frame(2.0), scene.frame(2.0, {58: 2.0})
        self.assertEqual((a[58], b[58]), (BLACK, (60, 120, 250)))
        self.assertEqual([i for i in KEYS if a[i] != b[i]], [58])
        self.assertEqual(scene.frame(2.0, {59: 2.0})[59], BLACK)
        self.assertEqual(scene.frame(6.0, {59: 2.0})[59], (255, 55, 10))
        self.assertTrue(0 < scene.frame(2.2, {58: 2.0})[58][2] < 250)
        self.assertEqual(scene.frame(6.0, {58: 2.0})[58], BLACK)
        lights.paint_bright.slider.setValue(0)
        self.assertEqual(set(lights.scene.frame(2.0, {58: 2.0}).values()), {BLACK})
        self.assertFalse(lights.scene.triggers)

    def test_mixed_roundtrip_undo_and_legacy(self):
        lights = self.lights
        lights.load(sample())
        lights.save_draft()
        other = self.open().lights
        other.switch(1)
        self.assertEqual(json.loads(json.dumps(other.profile())), sample())
        self.assertEqual(other.frame(6), lights.frame(6))
        lights.gradient()
        self.assertFalse(lights.effects)
        lights.undo()
        self.assertEqual(lights.frame(6), other.frame(6))
        lights.redo()
        self.assertFalse(lights.effects)
        lights.undo()
        lights.clear_all()
        self.assertFalse(lights.effects or lights.colors)
        lights.undo()
        lights.load(
            {
                "schema": 1,
                "kind": "rgb",
                "brightness": 4,
                "colors": {"56": [10, 25, 100]},
            }
        )
        self.assertFalse(lights.effects)
        self.assertEqual(lights.frame(1)[56], (8, 20, 80))
        self.assertEqual(lights.profile()["schema"], 1)
        self.assertEqual(lights.apply.text(), "Применить")
        lights.undo()
        self.assertEqual(lights.frame(5), other.frame(5))
        self.assertFalse(self.device.packets)

    def test_erase_solid_copy_and_paste_keep_other_keys(self):
        lights = self.lights
        lights.load(sample())
        editor = lights.editor
        editor.select((57,))
        editor.copy_button.click()
        editor.select((56, 38))
        editor.paste_button.click()
        self.assertEqual(lights.effects[56], lights.effects[57])
        self.assertEqual(lights.effects[38], lights.effects[57])
        self.assertEqual(lights.colors[38], (0, 255, 0))
        self.assertEqual(editor.speed.value(), 4)
        self.assertTrue(editor.directions[1].isChecked())
        editor.select((57,))
        editor.gallery.buttons[0].click()
        self.assertNotIn(57, lights.effects)
        self.assertNotIn(57, lights.colors)
        lights.undo()
        self.assertIn(57, lights.effects)
        self.assertTrue(editor.gallery.buttons[16].isChecked())
        editor.select((56, 57))
        editor.gallery.buttons[1].click()
        self.assertNotIn(56, lights.effects)
        self.assertNotIn(57, lights.effects)
        self.assertIn(38, lights.effects)
        lights.capture()
        self.wait(lambda: self.window.worker is None)
        self.assertFalse(lights.effects)
        lights.undo()
        self.assertIn(38, lights.effects)

    def test_invalid_effect_cannot_partially_replace_draft(self):
        lights = self.lights
        lights.load(sample())
        before = lights.profile()
        for field, value in (
            ("mode", 20),
            ("mode", True),
            ("speed", -1),
            ("speed", 6),
            ("direction", 33),
            ("rainbow", 1),
            ("mode", 0),
        ):
            p = sample()
            p["effects"]["56"][field] = value
            with self.assertRaises(ValueError):
                lights.load(p)
            self.assertEqual(before, lights.profile())
        for key in ("19", "0", "999", "-1"):
            p = sample()
            p["effects"][key] = p["effects"].pop("56")
            with self.assertRaises(ValueError):
                lights.load(p)
        p = sample()
        p["schema"] = 1
        with self.assertRaises(ValueError):
            lights.load(p)
        self.assertEqual(before, lights.profile())

    def test_every_effect_animates_in_bounds_without_ghosts(self):
        lights = self.lights
        for mode in range(1, 20):
            with self.subTest(mode=mode):
                lights.editor.select((56, 57, 58))
                lights.editor.gallery.buttons[mode].click()
                if mode == 1:
                    self.assertFalse(lights.effects)
                else:
                    self.assertEqual(lights.effects[56].mode, mode)
                for t in (0.0, 0.05, 0.2, 0.5, 2.1, 10.0):
                    frame = lights.scene.frame(t, {56: 0.0})
                    self.assertTrue(all(0 <= ch <= 255 for c in frame.values() for ch in c))
                    self.assertTrue(
                        all(frame[k] == BLACK for k in KEYS if k not in (56, 57, 58))
                    )
                if mode in (2, 13, 14, 15):
                    self.assertEqual(lights.scene.frame(0)[56], BLACK)
                    self.assertNotEqual(lights.scene.frame(0, {56: 0.0})[56], BLACK)
        lights.editor.select((56, 57))
        lights.editor.gallery.buttons[0].click()
        self.assertEqual(set(lights.effects), {58})
        self.assertEqual(set(lights.colors), {58})

    def test_continuous_mode_is_volatile_editable_and_stoppable(self):
        lights = self.lights
        lights.editor.select((56,))
        lights.editor.gallery.buttons[6].click()
        with patch.object(usb.Controller, "stored_light", return_value=None):
            lights.apply.click()
            self.wait(lambda: len(self.device.packets) >= 33)
            self.assertTrue(lights.running and lights.board.editable)
            self.assertTrue(
                lights.tools.isEnabled() and self.window.nav.button(1).isEnabled()
            )
            self.window.switch(1)
            self.app.processEvents()
            self.assertTrue(lights.running)
            self.window.switch(0)
            lights.editor.select((39,))
            lights.editor.gallery.buttons[1].click()
            lights.editor.set_color("#fa7011")
            self.wait(lambda: lights.board.colors[39] == (250, 112, 17))
            self.wait(lambda: any(b"\x27\xfa\x70\x11" in p for p in self.device.packets))
            lights.apply.click()
            self.wait(lambda: self.window.worker is None)
        self.assertFalse(lights.running)
        self.assertTrue(lights.test.isEnabled() and lights.apply.isEnabled())
        self.assertNotIn(usb.command(0x18), self.device.packets)
        self.assertNotIn(usb.command(0x23, 0, 9), self.device.packets)
        self.assertNotIn(usb.command(0xF0), self.device.packets)

    def test_trying_space_and_arrows_does_not_stop_or_repaint(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        from s75.geometry import RECTS

        lights = self.lights
        lights.mix_example()
        with (
            patch.object(usb.Controller, "stored_light", return_value=None),
            patch("s75.device.reactive.KeyPulses._open", return_value=[]),
        ):
            for button in (lights.apply, lights.test):
                QTest.mouseClick(button, Qt.LeftButton)
                self.assertIsNotNone(self.window.worker)
                self.app.processEvents()
                before = lights.profile()
                QTest.keyClick(self.app.focusWidget() or self.window, Qt.Key_Space)
                self.assertFalse(lights.stop_preview.is_set())
                self.assertEqual(before, lights.profile())
                if lights.running:
                    pos = (
                        lights.board.origin + RECTS[57].center() * lights.board.scale
                    ).toPoint()
                    QTest.mouseClick(lights.board, Qt.LeftButton, Qt.NoModifier, pos)
                    self.assertEqual(before, lights.profile())
                    self.assertEqual(lights.editor.selection, {57})
                    QTest.keyClick(self.app.focusWidget() or self.window, Qt.Key_Right)
                    QTest.keyClick(self.app.focusWidget() or self.window, Qt.Key_Space)
                    QTest.keyClick(self.app.focusWidget() or self.window, Qt.Key_Delete)
                    self.assertEqual(before, lights.profile())
                QTest.keyClick(self.app.focusWidget() or self.window, Qt.Key_Escape)
                self.wait(lambda: self.window.worker is None)

    def test_mouse_selection_and_drag_do_not_edit_until_mode_click(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        from s75.geometry import RECTS

        lights = self.lights
        editor, board = lights.editor, lights.board

        def at(i):
            return (board.origin + RECTS[i].center() * board.scale).toPoint()

        QTest.mousePress(board, Qt.LeftButton, Qt.NoModifier, at(56))
        QTest.mouseMove(board, at(57))
        QTest.mouseRelease(board, Qt.LeftButton, Qt.NoModifier, at(57))
        self.assertEqual(editor.selection, {56, 57})
        self.assertFalse(lights.history or lights.colors or lights.effects)
        self.assertTrue(all(b.isVisible() for b in editor.gallery.buttons.values()))
        editor.gallery.buttons[16].click()
        editor.directions[1].click()
        editor.speed.setValue(2)
        self.assertEqual(set(lights.effects), {56, 57})
        self.assertIn("Поток", board.details[56])
        initial = lights.profile()
        QTest.mouseClick(board, Qt.LeftButton, Qt.ControlModifier, at(56))
        self.assertEqual(lights.profile(), initial)
        self.assertEqual(editor.selection, {57})
        self.assertTrue(editor.gallery.buttons[16].isChecked())
        self.assertTrue(editor.directions[1].isChecked())
        self.assertEqual(editor.speed.value(), 2)
        editor.gallery.buttons[0].click()
        self.assertEqual(set(lights.effects), {56})
        lights.undo()
        self.assertEqual(lights.profile(), initial)
        lights.undo()
        self.assertEqual({f.speed for f in lights.effects.values()}, {3})
        lights.undo()
        lights.undo()
        self.assertFalse(lights.colors or lights.effects)

    def test_distinct_animated_effects_at_the_same_speed_and_color(self):
        from s75.rgb.scene import REACTIVE, KeyEffect, Scene

        seen = {}
        for mode in sorted(set(range(4, 20)) - REACTIVE):
            s = Scene(
                {56: (66, 222, 189)},
                {56: KeyEffect(mode, direction=2 if mode == 10 else 0)},
                5,
            )
            samples = tuple(s.frame(i / 20)[56] for i in range(120))
            self.assertGreater(len(set(samples)), 6, mode)
            self.assertNotIn(samples, seen, (mode, seen.get(samples)))
            seen[samples] = mode

    def test_reactive_input_is_scoped_and_drops_repeats(self):
        from s75.device.reactive import KeyPulses

        r = KeyPulses()
        packet = struct.Struct("@llHHi")
        with patch.object(r, "_open", return_value=[]):
            r.configure({58, 59})
            data = b"".join(
                packet.pack(0, 0, *ev)
                for ev in [(1, 30, 1), (1, 32, 1), (1, 33, 2), (1, 33, 0), (0, 0, 0)]
            )
            r.accept(data, 1.0)
            self.assertEqual(r.poll(1.0), {58: 1.0})
            r.accept(packet.pack(0, 0, 1, 32, 2), 1.1)
            self.assertEqual(r.poll(1.1), {58: 1.0})
            self.assertEqual(r.poll(5.0), {})
            r.accept(packet.pack(0, 0, 1, 33, 1), 5.2)
            self.assertEqual(r.poll(5.2), {59: 5.2})
            r.configure(set())
            self.assertEqual(r.poll(5.3), {})
            r.close()

    def test_fits_small_window_while_message_visible(self):
        lights = self.lights
        self.window.resize(850, 600)
        lights.load(sample())
        self.window.message("Идёт показ по USB")
        for mode in (2, 16, 8, 3):
            lights.editor.select((58,))
            lights.editor.gallery.buttons[mode].click()
            for _ in range(3):
                self.app.processEvents()
            self.assertLess(lights.board.geometry().bottom(), lights.tools.geometry().top())
            self.assertLess(lights.tools.geometry().bottom(), lights.apply.geometry().top())
            self.assertLess(lights.apply.geometry().bottom(), lights.height())
            self.assertLessEqual(
                lights.hint.heightForWidth(lights.hint.width()), lights.hint.height()
            )
            for b in lights.editor.gallery.buttons.values():
                self.assertTrue(b.isVisible() and b.isEnabled())
                self.assertGreaterEqual(
                    b.width(), b.fontMetrics().horizontalAdvance(b.text()) + 6
                )

    def test_idle_reactive_board_does_not_flood_usb(self):
        lights = self.lights
        lights.editor.select((39,))
        lights.editor.gallery.buttons[2].click()
        with (
            patch.object(usb.Controller, "stored_light", return_value=None),
            patch("s75.device.reactive.KeyPulses._open", return_value=[]),
        ):
            lights.apply.click()
            self.wait(lambda: self.device.packets.count(usb.command(0x20, 0, 5)) >= 1)
            end = time.monotonic() + 0.35
            self.wait(lambda: time.monotonic() > end)
            self.assertEqual(self.device.packets.count(usb.command(0x20, 0, 5)), 1)
            lights.editor.select((39,))
            lights.editor.gallery.buttons[1].click()
            lights.editor.set_color("#19308b")
            self.wait(lambda: lights.board.colors[39] == (25, 48, 139), timeout=0.4)
            self.window.stop_mix.click()
            self.wait(lambda: self.window.worker is None)

    def test_mixed_preview_reaches_smooth_cadence_and_stops_automatically(self):
        lights = self.lights
        lights.editor.select(KEYS)
        lights.editor.gallery.buttons[16].click()
        with patch.object(usb.Controller, "stored_light", return_value=None):
            lights.test.click()
            job = self.window.worker
            self.wait(lambda: self.window.worker is None)
            self.assertFalse(job.error)
            self.assertGreaterEqual(job.result.sent, 48)
            self.assertLessEqual(job.result.sent, 60)
            self.assertEqual(job.result.missed, 0)
            self.assertFalse(lights.previewing)

    def test_mix_sends_80_pixels_with_a_gap_after_the_header_ack(self):
        frame = dict.fromkeys(KEYS, (12, 45, 99))
        log = []
        send = self.device.send_feature_report

        def trace(packet):
            log.append(packet[1:])
            return send(packet)

        def read(*args):
            log.append("ack")
            return self.device.pending.pop(0)

        with (
            usb.Controller() as c,
            patch.object(self.device, "send_feature_report", trace),
            patch.object(self.device, "get_feature_report", read),
            patch("time.sleep", side_effect=log.append),
        ):
            c._fast_frames = True
            self.assertTrue(c.live(frame))
        p = self.device.packets
        self.assertEqual(p[0], usb.command(0x20, 0, 5))
        self.assertEqual(b"".join(p[1:-1]), b"".join(bytes((i, *frame[i])) for i in KEYS))
        self.assertEqual(p[-1], usb.command(2))
        self.assertGreaterEqual(log[log.index("ack") + 1], 0.003)

    def test_only_confirmed_negative_ack_can_finish_an_intact_volatile_frame(self):
        frame = dict.fromkeys(KEYS, (12, 45, 99))
        header = b"\x04\x20\0\x01" + bytes(4) + b"\x05" + bytes(55)
        refused = b"\x04\x02\0\xff" + bytes(60)
        accepted = b"\x04\x02\0\x01" + bytes(60)
        unknown = usb.command(2)
        cases = [
            ([header, refused, refused, accepted], True, 2),
            ([header, refused, refused, refused], False, 2),
            ([header, refused, accepted], True, 1),
            ([header, unknown], False, 1),
            ([header, refused, unknown], False, 1),
            ([header, refused[:-1] + b"\x01"], False, 1),
            ([header[:-1] + b"\x01", refused], False, 1),
        ]
        for replies, expected, ends in cases:
            with (
                self.subTest(acks=[(p[1], p[3], p[-1]) for p in replies]),
                usb.Controller() as c,
                patch.object(c, "receive", side_effect=replies) as receive,
                patch.object(c, "send") as send,
                patch("time.sleep"),
            ):
                c._fast_frames = True
                self.assertEqual(c.live(frame), expected)
                self.assertEqual(receive.call_count, len(replies))
                packets = [args[0] for args, _ in send.call_args_list]
                self.assertEqual(packets.count(usb.command(2)), ends)
                self.assertEqual(len(packets), 1 + 5 + ends)
                self.assertEqual(packets[0], usb.command(0x20, 0, 5))

    def test_no_extra_end_after_a_partial_report_lost_ack_or_timeout(self):
        frame = dict.fromkeys(KEYS, (12, 45, 99))
        header = b"\x04\x20\0\x01" + bytes(4) + b"\x05" + bytes(55)
        refused = b"\x04\x02\0\xff" + bytes(60)
        for lost in (False, True):
            with (
                usb.Controller() as c,
                patch.object(
                    c, "receive", side_effect=[header, refused, OSError("USB lost")]
                ),
                patch.object(c, "send") as send,
                patch("time.sleep"),
            ):
                c._fast_frames = True
                if not lost:
                    send.side_effect = [None, None, OSError("USB lost")]
                with self.assertRaises(OSError):
                    c.live(frame)
                self.assertEqual(
                    [a[0] for a, _ in send.call_args_list].count(usb.command(2)),
                    int(lost),
                )
                self.assertTrue(c._live_incomplete)
        with (
            usb.Controller() as c,
            patch.object(c, "receive", side_effect=[header, refused, refused]),
            patch.object(c, "send") as send,
            patch("time.sleep"),
            patch("time.monotonic", side_effect=[12.0, 12.151]),
        ):
            c._fast_frames = True
            self.assertFalse(c.live(frame))
            self.assertEqual([a[0] for a, _ in send.call_args_list].count(usb.command(2)), 1)

    def test_short_busy_header_retries_only_the_compact_header(self):
        frame = dict.fromkeys(KEYS, (12, 45, 99))
        header = b"\x04\x20\0\x01" + bytes(4) + b"\x05" + bytes(55)
        refused = header[:3] + b"\xff" + header[4:]
        accepted = b"\x04\x02\0\x01" + bytes(60)
        with (
            usb.Controller() as c,
            patch.object(c, "receive", side_effect=[refused, header, accepted]),
            patch.object(c, "send") as send,
            patch("time.sleep"),
        ):
            c._fast_frames = True
            self.assertTrue(c.live(frame))
            packets = [args[0] for args, _ in send.call_args_list]
            self.assertEqual(packets[:2], [usb.command(0x20, 0, 5)] * 2)
            self.assertEqual(len(packets), 8)

    def test_ambiguous_end_recovers_at_conservative_speed_no_extra_end(self):
        frame = dict.fromkeys(KEYS, (12, 45, 99))
        original = self.device.get_feature_report
        failed = 0
        pauses = []

        def busy(rid, size):
            nonlocal failed
            packet = original(rid, size)
            if (not failed and packet[2] == 2) or (failed == 1 and packet[2] == 0x20):
                failed += 1
                self.device.remaining = 0
                return packet[:4] + b"\0" + packet[5:]
            return packet

        stop = Event()
        with (
            usb.Controller() as c,
            patch.object(self.device, "get_feature_report", busy),
            patch("time.sleep"),
            patch.object(stop, "wait", side_effect=pauses.append),
        ):
            c._fast_frames = True
            self.assertEqual(c._stream([frame] * 8, stop, lambda _: None, 0.05), (6, 2))
            self.assertFalse(c._fast_frames)
        self.assertEqual(len([s for s in pauses if 2 <= s <= 2.5]), 1)
        self.assertEqual(self.device.packets.count(usb.command(2)), 7)
        self.assertEqual(self.device.packets[7], usb.command(0x20, 0, 8))
        self.assertEqual(self.device.packets[8], usb.command(0x20, 0, 8))

    def test_long_playback_can_recover_again_after_many_good_frames(self):
        frame = dict.fromkeys(KEYS, (12, 45, 99))
        stop = Event()
        pauses = []
        results = [True] * 30 + [False] * 2 + [True] * 32 + [False] * 2 + [True] * 20
        with (
            usb.Controller() as c,
            patch.object(c, "live", side_effect=results),
            patch.object(stop, "wait", side_effect=pauses.append),
        ):
            c._fast_frames = True
            self.assertEqual(
                c._stream(iter([frame] * len(results)), stop, lambda _: None, 0.05),
                (82, 4),
            )
        self.assertEqual(len([s for s in pauses if 2 <= s <= 2.5]), 2)

    def test_stop_after_refused_frame_avoids_any_further_usb_command(self):
        frame = dict.fromkeys(KEYS, (12, 45, 99))
        for failures in (1, 2, 4):
            seq = iter([True] * 3 + [False] * failures)
            stop = Event()
            sent = []

            def submit(colors, stop=stop, seq=seq, failures=failures, sent=sent):
                sent.append(colors)
                if len(sent) >= 3 + failures:
                    stop.set()
                return next(seq)

            with (
                usb.Controller() as c,
                patch.object(c, "colors", return_value=frame),
                patch.object(c, "stored_light", return_value=None),
                patch.object(c, "_restore_light") as restore,
                patch.object(c, "live", side_effect=submit),
                patch.object(stop, "wait", side_effect=lambda _, s=stop: s.is_set()),
            ):

                def mark_dirty(sample, c=c, submit=submit):
                    c._live_dirty = True
                    return submit(sample)

                c.live.side_effect = mark_dirty
                result = c.preview(iter([frame] * 20), stop, lambda _: None, interval=0.05)
                self.assertEqual(result.restored, "timeout")
                restore.assert_not_called()
                self.assertFalse(c._fast_frames)

    def test_reactive_filter_failure_never_commits_or_leaves_usb_locked(self):
        lights = self.lights
        lights.load(sample())
        with (
            patch.object(usb.Controller, "stored_light", return_value=None),
            patch("s75.device.reactive._endpoints", return_value=[]),
            self.assertLogs("s75.app", level="ERROR"),
        ):
            lights.apply.click()
            self.wait(lambda: self.window.worker is None)
        self.assertIn("S75 Pro", self.window.feedback.text())
        self.assertNotIn(usb.command(0x20, 0, 5), self.device.packets)
        self.assertNotIn(usb.command(0x20, 0, 8), self.device.packets)
        self.assertNotIn(usb.command(0x18), self.device.packets)
        self.assertTrue(
            lights.board.editable and lights.apply.isEnabled() and lights.test.isEnabled()
        )
        self.assertFalse(lights.running)
        with usb.Controller():
            pass

    def test_refused_mix_does_not_send_commands_in_recovery_on_stop_or_timeout(self):
        frame = dict.fromkeys(KEYS, (12, 45, 99))
        for cancel in (True, False):
            stop = Event()
            waits = []

            def wait(delay, waits=waits, cancel=cancel, stop=stop):
                if delay >= 2:
                    waits.append(delay)
                    if cancel:
                        stop.set()
                return stop.is_set()

            with (
                usb.Controller() as c,
                patch.object(c, "colors", return_value=frame),
                patch.object(c, "stored_light", return_value=None),
                patch.object(
                    c, "_live_status", side_effect=[1, 255, 255, 255, 255, 255]
                ) as status,
                patch.object(c, "send"),
                patch.object(c, "_restore_light") as restore,
                patch("time.sleep"),
                patch.object(stop, "wait", side_effect=wait),
            ):
                if cancel:
                    result = c.preview([frame] * 40, stop, lambda _: None, interval=0.05)
                    self.assertEqual(result.restored, "timeout")
                    self.assertEqual(status.call_count, 3)
                else:
                    with self.assertRaises(usb.UsbError):
                        c.preview([frame] * 40, stop, lambda _: None, interval=0.05)
                    self.assertEqual(status.call_count, 6)
                self.assertEqual(len(waits), 1)
                restore.assert_not_called()
                self.assertFalse(c._fast_frames)

    def test_non_directional_effect_does_not_inherit_a_hidden_direction(self):
        lights = self.lights
        lights.editor.select((56,))
        lights.editor.gallery.buttons[6].click()
        lights.editor.select((57,))
        lights.editor.gallery.buttons[16].click()
        lights.editor.directions[1].click()
        lights.editor.gallery.buttons[6].click()
        self.assertEqual(lights.effects[56], lights.effects[57])

    def test_preview_uses_press_and_drops_filter_on_cancel(self):
        from s75.device.reactive import KeyPulses

        lights = self.lights
        lights.load(sample())
        fd, writer = os.pipe2(os.O_NONBLOCK | os.O_CLOEXEC)
        self.addCleanup(os.close, writer)
        self.addCleanup(os.close, fd)
        opened = []

        def fake_open():
            opened.append(os.dup(fd))
            return opened[-1:]

        with (
            patch.object(usb.Controller, "stored_light", return_value=None),
            patch.object(KeyPulses, "_open", side_effect=fake_open),
        ):
            lights.test.click()
            self.wait(lambda: opened and lights.board.colors[58] == BLACK)
            os.write(writer, struct.pack("@llHHi", 0, 0, 1, 32, 1))
            self.wait(lambda: lights.board.colors[58][2] > 130)
            self.assertEqual(lights.board.colors[59], (255, 55, 10))
            lights.cancel_key.activated.emit()
            self.wait(lambda: self.window.worker is None)
        self.assertFalse(lights.previewing)
        with self.assertRaises(OSError):
            os.fstat(opened[0])

    def test_animations_do_not_open_input_and_closing_releases_device(self):
        from s75.device.reactive import KeyPulses

        lights = self.lights
        lights.editor.select(KEYS)
        lights.editor.gallery.buttons[16].click()
        with (
            patch.object(usb.Controller, "stored_light", return_value=None),
            patch.object(KeyPulses, "_open", side_effect=AssertionError("unexpected input")),
        ):
            lights.apply.click()
            self.wait(lambda: len(self.device.packets) > 14)
            self.assertFalse(self.window.run("Синхронизация", lambda: None, lambda _: None))
            self.assertTrue(lights.running)
            self.window.close()
            self.wait(lambda: self.window.worker is None and not self.window.isVisible())
        self.assertFalse(lights.running)
        self.assertNotIn(usb.command(0x18), self.device.packets)
        with usb.Controller():
            pass

    def test_demo_can_be_undone_and_reactive_fn_is_not_offered(self):
        lights = self.lights
        lights.mix_example()
        self.assertEqual({x.mode for x in lights.effects.values()}, {2, 6, 16})
        self.assertIn(39, lights.scene.triggers)
        self.assertEqual(len(lights.colors), 80)
        lights.undo()
        self.assertFalse(lights.colors or lights.effects)
        lights.editor.select(KEYS)
        lights.editor.gallery.buttons[2].click()
        self.assertNotIn(96, lights.effects)
        self.assertEqual(len(lights.scene.triggers), 79)
        self.assertFalse(self.device.packets)


if __name__ == "__main__":
    unittest.main()
