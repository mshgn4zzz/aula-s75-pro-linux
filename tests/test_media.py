import os
import struct
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock, patch

from PIL import Image

from s75.device import display
from s75.device.usb import UsbError


class DisplayTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_image_import_rejects_special_files_before_opening_them(self):
        path = self.root / "example.png"
        os.mkfifo(path)
        with (
            patch.object(display.Image, "open", side_effect=AssertionError),
            self.assertRaises(ValueError),
        ):
            display.read_image(path, False)

    def test_exact_rgb565_little_endian_and_padding(self):
        frame = Image.frombytes(
            "RGB", display.SIZE, bytes(range(256)) * 379 + bytes(range(176))
        )
        data = display.encode([(frame, 80)])
        reference = bytearray()
        pixels = frame.tobytes()
        for i in range(0, len(pixels), 3):
            r, g, b = pixels[i : i + 3]
            reference.extend(struct.pack("<H", (r >> 3) << 11 | (g >> 2) << 5 | (b >> 3)))
        self.assertEqual(data[:256], b"\x01\x28" + b"\xff" * 254)
        self.assertEqual(data[256 : 256 + len(reference)], reference)
        self.assertEqual(set(data[256 + len(reference) :]), {255})
        self.assertEqual(len(data) % 4096, 0)

    def test_frame_limits_and_duration_unit(self):
        image = Image.new("RGB", display.SIZE, "green")
        for frames in (
            [],
            [(image, 50)] * 141,
            [(image, -20)],
            [(image, True)],
            [(image.convert("RGBA"), 100)],
            [(image.resize((10, 20)), 80)],
        ):
            with self.subTest(count=len(frames)), self.assertRaises(ValueError):
                display.encode(frames)
        data = display.encode([(image, 33), (image, 500)])
        self.assertEqual(data[:3], bytes([2, 17, 250]))

    def test_alpha_and_fit(self):
        path = self.root / "example.png"
        image = Image.new("RGBA", (200, 100), (240, 0, 0, 128))
        image.save(path)
        fitted = display.read_image(path, True)[0][0][0]
        filled = display.read_image(path, False)[0][0][0]
        self.assertEqual(fitted.getpixel((0, 0)), (0, 0, 0))
        self.assertEqual(filled.getpixel((0, 0)), (120, 0, 0))
        self.assertEqual(fitted.getpixel((67, 120)), (120, 0, 0))

    def test_gif_stops_after_the_last_full_frame_in_display_memory(self):
        path = self.root / "many.gif"
        images = [Image.new("RGB", (2, 2), (i, 20, 20)) for i in range(142)]
        images[0].save(
            path, save_all=True, append_images=images[1:], duration=[10, 970] + [40] * 140
        )
        frames, truncated = display.read_image(path, False)
        self.assertTrue(truncated)
        self.assertEqual(len(frames), 140)
        self.assertEqual([delay for _, delay in frames[:3]], [30, 500, 40])
        self.assertEqual(frames[-1][0].getpixel((0, 0)), (139, 20, 20))
        self.assertLessEqual(len(display.encode(frames)), 0x1000000 - 0x750000)
        with self.assertRaises(ValueError):
            display.encode([*frames, frames[0]])

    def test_upload_abort_never_commits_partial_image(self):
        image = Image.new("RGB", display.SIZE, "white")
        for written, ack in ((0, [1]), (4097, [])):
            screen = Mock()
            screen.write.return_value = written
            screen.read.side_effect = [[], ack]
            progress = Mock()
            with (
                patch.object(display, "Controller") as controller,
                patch.object(display, "open_port", return_value=screen),
                self.assertRaises(UsbError),
            ):
                display.upload([(image, 100)], progress)
            transport = controller.return_value.__enter__.return_value
            self.assertEqual(
                [call.args[0] for call in transport.cmd.call_args_list], [0x18, 0x72]
            )
            progress.assert_not_called()
            screen.close.assert_called_once()

    def test_clock_sunday_and_monday(self):
        for day, weekday in ((6, 0), (7, 1)):
            stamp = datetime(2026, 12, day, 23, 59, 48)
            with (
                patch.object(display, "Controller") as usb,
                patch.object(display, "datetime") as clock,
            ):
                clock.now.return_value = stamp
                self.assertEqual(display.sync(), "23:59")
            args = usb.return_value.__enter__.return_value.write.call_args
            self.assertEqual(args.args[0], 0x28)
            self.assertEqual(
                args.args[1][:11], bytes([0, 1, 90, 26, 12, day, 23, 59, 48, 0, weekday])
            )
            self.assertFalse(args.kwargs["apply"])


class PowerSaving(unittest.TestCase):
    def test_external_inhibitor_ends_even_if_the_desktop_service_is_not_running(self):
        from s75 import power

        with patch.object(power.shutil, "which", return_value="/bin/false"):
            self.assertIsNone(power._sleep_lock())

    def test_absent_inhibitor_does_not_spawn_a_child(self):
        from s75 import power

        with (
            patch.object(power.shutil, "which", return_value=None),
            patch.object(power.subprocess, "Popen", side_effect=AssertionError),
            power.during_upload(),
        ):
            pass

    def test_upload_keeps_an_inhibitor_only_until_transfer_ends(self):
        from s75 import power

        for fail in (True, False):
            lock = Mock()
            with patch.object(power, "_sleep_lock", return_value=lock):
                try:
                    with power.during_upload():
                        lock.close.assert_not_called()
                        if fail:
                            raise UsbError("USB disconnected")
                except UsbError:
                    self.assertTrue(fail)
            lock.close.assert_called_once_with()

    def test_non_systemd_desktops_can_upload_without_logind(self):
        from s75 import power

        transfer = Mock()
        with patch.object(power, "_sleep_lock", return_value=None), power.during_upload():
            transfer()
        transfer.assert_called_once_with()
