import tempfile
import time
import unittest
from pathlib import Path
from threading import Event
from unittest.mock import patch

from PIL import Image

import s75.pages.lighting as lighting
import s75.pages.settings as settings
from s75 import app
from s75.device import display as screen
from s75.device import usb
from s75.device.bindings import map_block, rgb_block
from s75.device.lighting import LightUpload
from s75.device.macros import encode_macros
from s75.geometry import RECTS
from s75.layout import KEYS
from tests import sandbox as temp
from tests.support import FakeDevice


class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = app.QApplication.instance() or app.create_app()

    def setUp(self):
        self.dev = FakeDevice()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for p in (
            patch("s75.pages.lighting.DATA", Path(folder.name)),
            patch("s75.pages.settings.DATA", Path(folder.name)),
            patch("s75.app.find_port", return_value=b"/dev/virtual"),
            patch("s75.device.usb.open_port", return_value=self.dev),
            patch("s75.device.usb.hid.enumerate", return_value=[]),
        ):
            p.start()
            self.addCleanup(p.stop)

    def window(self):
        window = app.Window()
        window.show()
        self.app.processEvents()
        self.addCleanup(window.close)
        return window

    def wait(self, window):
        t = time.monotonic()
        while window.worker and time.monotonic() - t < 5:
            self.app.processEvents()
            time.sleep(0.005)
        self.assertIsNone(window.worker)
        self.assertTrue(window.pages.isEnabled())

    def test_preview_busy_end_resumes_at_new_header(self):
        frame = dict.fromkeys(KEYS, (29, 63, 137))
        original = self.dev.get_feature_report
        busy = [True, False, False, True, False]

        def ack(rid, n):
            data = original(rid, n)
            if data[2] == 2 and busy.pop(0):
                return data[:4] + b"\xff" + data[5:]
            return data

        self.dev.get_feature_report = ack
        stop = Event()
        with (
            patch("time.sleep"),
            patch.object(stop, "wait", return_value=False),
            usb.Controller() as c,
        ):
            self.assertEqual(c._stream([frame] * 4, stop, lambda i: None), (3, 1))
        self.assertEqual(len(self.dev.packets), 50)
        for i in range(0, 50, 10):
            self.assertEqual(self.dev.packets[i], usb.command(0x20, 0, 8))
            self.assertEqual(self.dev.packets[i + 9], usb.command(2))
        self.assertFalse(busy)

    def test_preview_busy_header_bounded(self):
        frame = dict.fromkeys(KEYS, (15, 30, 55))
        stop = Event()

        def busy(rid, n):
            self.dev.remaining = 0
            return b"\0\x04\x20\0\xff" + bytes(60)

        self.dev.get_feature_report = busy
        with (
            patch("time.sleep"),
            patch.object(stop, "wait", return_value=False),
            usb.Controller() as c,
            self.assertRaises(usb.UsbError),
        ):
            c._stream([frame] * 32, stop, lambda i: None)
        self.assertEqual(self.dev.packets, [usb.command(0x20, 0, 8)] * 5)

    def test_preview_cancel_at_frame_boundary(self):
        stop = Event()
        frame = dict.fromkeys(KEYS, (29, 63, 137))
        with patch("time.sleep"), usb.Controller() as c:
            result = c._stream([frame] * 32, stop, lambda i: stop.set())
        self.assertEqual(result, (1, 0))
        self.assertEqual(len(self.dev.packets), 10)
        self.assertEqual(self.dev.packets[-1], usb.command(2))

    def test_preview_bad_ack_is_not_busy(self):
        frame = dict.fromkeys(KEYS, (29, 63, 137))
        with (
            patch("time.sleep"),
            usb.Controller() as c,
            patch.object(c, "receive", return_value=b"\x04\x17\0\xff" + bytes(60)),
            self.assertRaises(usb.UsbError),
        ):
            c.live(frame)
        self.assertEqual(len(self.dev.packets), 1)

    def test_saved_effect_read_both_packet_orders(self):
        block = usb.lighting(6, (255, 78, 103), True, 5, 3, 0)
        header = bytearray(usb.command(0x12, count=1))
        header[3] = 1
        end = bytearray(usb.command(2))
        end[3] = 1
        end[4:8] = (sum(block) + 64 * 255).to_bytes(4, "little")
        with patch("time.sleep"), usb.Controller() as c:
            for pair in [(header, block), (block, b"\xff" * 64)]:
                with patch.object(c, "receive", side_effect=[*pair, bytes(end)]):
                    self.assertEqual(c.stored_light(), block)
            for bad in [
                bytes(64),
                b"\xff" * 64,
                usb.tagged([34]),
                usb.tagged([6, 0, 20, 20, 0, 0, 0, 0, 1, 6]),
                usb.tagged([6]),
            ]:
                with patch.object(c, "receive", side_effect=[header, bad, bytes(end)]):
                    self.assertIsNone(c.stored_light())
        self.assertTrue(all(pkt[1] in (0x12, 2) for pkt in self.dev.packets))

    def test_preview_restores_only_verified_original_after_stop(self):
        old = usb.lighting(6, (255, 78, 103), True, 5, 3, 0)
        initial = {k: (115, k, 140) for k in KEYS}
        current = {k: (180, k, 140) for k in KEYS}
        frame = dict.fromkeys(KEYS, (0, 0, 100))
        stop = Event()
        end = bytearray(64)
        end[4:8] = sum(old).to_bytes(4, "little")
        with (
            patch("time.sleep"),
            usb.Controller() as c,
            patch.object(c, "stored_light", return_value=old) as stored,
            patch.object(c, "colors", side_effect=[initial, current]),
            patch.object(c, "write", return_value=end) as write,
        ):
            result = c.preview([frame] * 32, stop, lambda index: stop.set())
            self.assertEqual(result, usb.PreviewResult(1, 0, "effect"))
            write.assert_called_once_with(0x13, old, apply=False)
            self.assertEqual(stored.call_count, 3)

    def test_no_flash_for_static_unknown_or_changed_profile(self):
        frame = dict.fromkeys(KEYS, (0, 0, 100))
        current = {k: (115, k, 140) for k in KEYS}
        with (
            patch("time.sleep"),
            usb.Controller() as c,
            patch.object(c, "write") as write,
        ):
            for saved, result in (
                (usb.tagged([1]), "static"),
                (usb.tagged([128]), "static"),
                (None, "snapshot"),
            ):
                with (
                    patch.object(c, "stored_light", return_value=saved),
                    patch.object(c, "colors", return_value=current),
                ):
                    self.assertEqual(
                        c.preview([frame], Event(), lambda i: None).restored, result
                    )
                self.assertEqual(self.dev.packets[-9][:4], bytes([1, *current[1]]))
            old = usb.lighting(8, (10, 0, 20), True, 5, 3, 0)
            changed = usb.lighting(6, (1, 0, 0), True, 5, 4, 0)
            with patch.object(c, "stored_light", return_value=changed):
                self.assertEqual(c._restore_light(old, current), "changed")
            write.assert_not_called()

    def test_cancel_before_preview_writes_nothing(self):
        event = Event()
        event.set()
        with usb.Controller() as c:
            self.assertEqual(c.preview([{}], event, lambda _: None).restored, "cancelled")
        self.assertEqual(self.dev.packets, [])

    def test_unavailable_header_or_partial_frame_never_starts_restore(self):
        frame = dict.fromkeys(KEYS, (0, 0, 100))
        stop = Event()
        with (
            patch("time.sleep"),
            usb.Controller() as c,
            patch.object(c, "colors", return_value=frame),
            patch.object(c, "stored_light", return_value=None),
            patch.object(c, "_restore_light") as restore,
            patch.object(stop, "wait", return_value=False),
        ):
            with (
                patch.object(c, "_live_status", return_value=255),
                self.assertRaises(usb.UsbError),
            ):
                c.preview([frame] * 8, stop, lambda i: None)
            self.dev.fail = True
            with self.assertRaises(usb.UsbError):
                c.preview([frame], stop, lambda i: None)
            restore.assert_not_called()

    def test_motion_profile_guard(self):
        self.assertTrue(usb.matches_motion(8, {1: (180, 15, 0), 2: (180, 25, 0)}))
        self.assertFalse(usb.matches_motion(6, {1: (180, 15, 0), 2: (180, 25, 0)}))
        self.assertFalse(usb.matches_motion(8, {1: (255, 15, 0), 2: (0, 255, 255)}))

    def test_preview_ui_recovers_and_can_restart(self):
        window = self.window()
        lights = window.lights
        with patch.object(usb.Controller, "stored_light", return_value=None):
            for _ in range(2):
                lights.test.click()
                self.assertTrue(lights.previewing)
                window.worker.progress.connect(
                    lambda n: lights.stop_preview.set() if n >= 0 else None
                )
                self.wait(window)
                self.assertTrue(lights.test.isEnabled() and lights.apply.isEnabled())
                self.assertFalse(lights.previewing)
                self.assertNotIn("через", window.feedback.text())
                self.assertNotIn("удерживает", window.feedback.text())

    def test_device_selection(self):
        with self.assertRaises(usb.UsbError):
            usb.find_port()
        d = {
            "path": b"/stub",
            "interface_number": 3,
            "usage_page": 0xFF13,
            "product_string": "SONiX AULA-S75Pro",
        }
        with (
            patch("s75.device.usb.hid.enumerate", return_value=[d, d]),
            patch("os.access", return_value=True),
        ):
            self.assertEqual(usb.find_port(), d["path"])
        with (
            patch("s75.device.usb.hid.enumerate", return_value=[d, dict(d, path=b"/stub2")]),
            self.assertRaises(usb.UsbError),
        ):
            usb.find_port()
        with (
            patch("s75.device.usb.hid.enumerate", return_value=[d]),
            patch("os.access", return_value=False),
            self.assertRaises(usb.UsbError),
        ):
            usb.find_port()

    def test_ui_modes(self):
        window = self.window()
        lights = window.lights
        for n in range(5):
            window.switch(n)
            self.app.processEvents()
            self.assertEqual(window.pages.currentIndex(), n)
        window.switch(0)
        for i in range(20):
            lights.presets.mode.setData(i)
            f = lights.frame(0.321)
            self.assertEqual(set(f), set(KEYS))
            self.assertTrue(all(0 <= c <= 255 for color in f.values() for c in color))
        lights.presets.mode.setData(10)
        self.assertIn(lights.presets.direction.currentData(), (2, 3))
        lights.presets.mode.setData(16)
        self.assertIn(lights.presets.direction.currentData(), (0, 1))
        lights.presets.mode.setData(8)
        lights.presets.color_picker.set_color("#fa0044")
        self.assertEqual(lights.presets.mode.currentData(), 1)
        self.assertFalse(lights.presets.rainbow)
        self.assertEqual(self.dev.packets, [])

    def test_drag_undo_profile(self):
        window = self.window()
        lights = window.lights
        lights.switch(1)
        self.app.processEvents()
        self.assertEqual(len(RECTS), 80)
        for i, rect in RECTS.items():
            self.assertEqual(
                lights.board.at(lights.board.origin + rect.center() * lights.board.scale), i
            )
        lights.clear_all()
        lights.editor.select((39, 56, 57, 58))
        lights.editor.gallery.buttons[1].click()
        self.assertEqual(len(lights.colors), 4)
        lights.gradient()
        self.assertEqual(len(lights.colors), 80)
        lights.undo()
        self.assertEqual(len(lights.colors), 4)
        lights.redo()
        self.assertEqual(len(lights.colors), 80)
        p = lights.profile()
        lights.save_draft()
        self.assertTrue((lighting.DATA / "keys-rgb.json").exists())
        self.assertEqual(self.window().lights.colors, p["colors"])
        self.assertEqual(self.dev.packets, [])

    def test_solid_write_and_capture(self):
        window = self.window()
        lights = window.lights
        lights.load(dict(lighting.DEFAULT, mode=1, rainbow=False, color="#fe8711"))
        lights.commit()
        self.wait(window)
        p = self.dev.packets
        self.assertEqual(p[0], usb.command(0x18))
        self.assertEqual(p[1], usb.command(0x13, 0, 1))
        self.assertEqual(
            p[2],
            bytes.fromhex("01 fe 87 11 00 00 00 00 00 05 03 00") + bytes(50) + b"\xaa\x55",
        )
        self.assertEqual(
            p[3:],
            [
                usb.command(2),
                usb.command(0xF0),
                usb.command(0xF5, 0, 9),
                usb.command(2),
            ],
        )
        self.assertEqual(lights.snapshot[1], (1, 5, 120))
        lights.capture()
        self.wait(window)
        self.assertEqual(lights.zone, 1)
        self.assertEqual(lights.colors[119], (119, 5, 120))

    def test_disconnect(self):
        window = self.window()
        lights = window.lights
        lights.switch(1)
        lights.gradient()
        draft = lights.colors.copy()
        with patch("s75.app.find_port", side_effect=usb.UsbError("Нет USB")):
            window.detect()
            self.assertFalse(lights.apply.isEnabled())
            self.assertEqual(window.feedback.text(), "Нет USB")
            self.assertEqual(lights.colors, draft)
        window.detect()
        self.assertTrue(lights.apply.isEnabled())
        self.assertEqual(lights.colors, draft)

    def test_per_key(self):
        with patch("time.sleep"):
            LightUpload.static({57: (1, 11, 111)}, 4).send()
        p = self.dev.packets
        self.assertEqual(p[2][0], 128)
        self.assertEqual(p[2][9], 4)
        self.assertEqual(p[6], usb.command(0x23, 0, 9))
        self.assertEqual(b"".join(p[7:16])[228:232], bytes([57, 1, 11, 111]))
        self.assertEqual(
            p[16:],
            [usb.command(2), usb.command(0xF0), usb.command(0xF5, 0, 9), usb.command(2)],
        )

    def test_bad_packet_no_commit(self):
        with patch("time.sleep"), usb.Controller() as c:
            self.dev.fail = True
            with self.assertRaises(usb.UsbError):
                c.write(0x13, usb.tagged([1, 0, 0, 255]))
        self.assertNotIn(usb.command(2), self.dev.packets)
        self.assertNotIn(usb.command(0xF0), self.dev.packets)

    def test_no_concurrent_writes(self):
        with usb.Controller(), self.assertRaises(usb.UsbError), usb.Controller():
            pass

    def test_macro_and_mapping(self):
        window = self.window()
        window.mapping.select(39, False)
        window.mapping.target.setData(4)
        window.mapping.assign()
        self.assertEqual(map_block(window.mapping.layer())[156:160], b"\x02\0\x04\0")
        window.macros.key.setData(4)
        window.macros.add_tap()
        window.macros.bind()
        self.assertEqual(
            window.macros.library[0], [["Key down", 4], ["Delay", 100], ["Key up", 4]]
        )
        self.assertTrue(encode_macros(window.macros.library).endswith(b"\xaa\x55"))
        dlg = settings.Settings(window, window)
        self.assertEqual(
            settings.settings_packet(settings.DEFAULTS)[0:9],
            bytes([0, 1, 0, 0, 0, 0, 0, 0, 1]),
        )
        dlg.close()
        self.assertEqual(self.dev.packets, [])

    def test_images(self):
        name = Path(temp.name) / "stub.png"
        Image.new("RGB", (140, 200), "red").save(name)
        frames, truncated = screen.read_image(name, 0)
        self.assertFalse(truncated)
        data = screen.encode(frames)
        self.assertEqual(len(data) % 4096, 0)
        self.assertEqual(data[256:258], b"\x00\xf8")
        self.assertEqual(data[0], 1)

    def test_invalid_profiles(self):
        for bad in [
            dict(lighting.DEFAULT, brightness=10),
            dict(lighting.DEFAULT, bar=31),
            dict(lighting.DEFAULT, rainbow=1),
        ]:
            with self.assertRaises(ValueError):
                lighting.validate(bad)
        with self.assertRaises(ValueError):
            map_block({96: 4})
        with self.assertRaises(ValueError):
            rgb_block({10: (2, 1, -1)})
        with self.assertRaises(ValueError):
            encode_macros({0: [["Key down", 4]]})


if __name__ == "__main__":
    unittest.main()
