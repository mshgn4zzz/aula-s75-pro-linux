import unittest
from unittest.mock import patch

import hidraw
from PIL import Image

from s75.device import display, radio
from tests.test_radio import CONFIG, RadioPort, response


class WirelessDisplay(unittest.TestCase):
    def setUp(self):
        from s75.device import radio_display

        self.screen = radio_display
        self.port = RadioPort()
        self.peer = radio.Receiver(CONFIG["path"], 0x05AC, 0x024F, 2, 1)
        self.enterContext(patch.object(radio, "find_receiver", return_value=self.peer))
        self.enterContext(patch.object(hidraw, "device", return_value=self.port))
        self.enterContext(patch.object(radio_display, "pace", return_value=None))
        self.frames = [(Image.new("RGB", display.SIZE, "red"), 40)]
        self.progress = []

    def upload(self):
        return self.screen.upload(self.peer, self.frames, self.progress.append)

    def test_exact_single_frame_transfer_uses_one_header_and_no_usb_or_extra_finish(self):
        with patch.object(display, "Controller", side_effect=AssertionError):
            level = self.upload()
        self.assertEqual(level, self.port.level)
        battery, model, start, *blocks = self.port.sent
        self.assertEqual((battery[0], model[0]), (32, 2))
        self.assertEqual(start, response([0x7F, 3, 0, 1, 0x14, 9]))
        self.assertEqual(len(blocks), 2324)
        for index, block in enumerate(blocks):
            self.assertEqual(block[:3], bytes([128, index & 255, index >> 8]))
            self.assertEqual(block[-1], sum(block[:-1]) & 255)
        contents = b"".join(p[3:31] for p in blocks)
        self.assertEqual(
            contents, bytes([1, 20]) + b"\xff" * 254 + b"\0\xf8" * 32400 + b"\xff" * 16
        )
        self.assertEqual(self.progress, sorted(set(self.progress)))
        self.assertEqual(self.progress[-1], 100)
        self.assertLessEqual(len(self.progress), 101)
        self.assertFalse(self.port.opened)

    def test_index_does_not_wrap_between_frames_or_at_64k(self):
        block = bytes(range(28))
        for index in (0xFF, 0x100, 0xFFFF, 0x10000, 0x12345, 0x40000, 324009):
            packet = self.screen.image_block(index, block)
            self.assertEqual(
                packet,
                response(
                    bytes([128 | (index >> 16), index & 255, (index >> 8) & 255]) + block
                ),
            )
        for index in (-1, 324010, 1 << 20):
            with self.assertRaises(ValueError):
                self.screen.image_block(index, block)
        with self.assertRaises(ValueError):
            self.screen.image_block(0, bytes(27))

    def test_two_frames_have_the_same_header_and_pixels_as_usb_only_padding_changes(self):
        self.frames.append((Image.new("RGB", display.SIZE, "blue"), 76))
        self.upload()
        self.assertEqual(self.port.sent[2][4:7], (4638).to_bytes(3, "little"))
        raw = b"".join(p[3:31] for p in self.port.sent[3:])
        self.assertEqual(raw[:3], bytes([2, 20, 38]))
        self.assertEqual(raw, display.encode(self.frames)[: len(raw)])

    def test_fails_before_the_screen_command_on_wrong_device_bad_image_or_sleep(self):
        for kind in ("sleep", "identity", "oversize"):
            self.port.sent.clear()
            self.port.transform = (lambda _p: []) if kind == "sleep" else (lambda p: [p])
            if kind == "identity":
                self.port.identity = bytes(28)
            if kind == "oversize":
                self.frames *= 141
            with self.subTest(kind=kind), self.assertRaises((ValueError, radio.RadioError)):
                self.upload()
            self.assertTrue(all(b[0] in (32, 2) for b in self.port.sent))
            self.assertFalse(self.progress or self.port.opened)

    def test_lost_start_ack_never_sends_pixel_data(self):
        self.port.transform = lambda p: [] if p[0] == 0x7F else [p]
        with self.assertRaises(radio.RadioError):
            self.upload()
        self.assertEqual([p[0] for p in self.port.sent], [32, 2, 127])
        self.assertFalse(self.progress or self.port.opened)

    def test_one_missing_intermediate_ack_only_retries_the_identical_chunk(self):
        def answer(p):
            if p[:3] == bytes([128, 7, 0]) and self.port.sent.count(p) == 1:
                return []
            return [p]

        self.port.transform = answer
        self.upload()
        self.assertEqual(len(self.port.sent), 2328)
        self.assertEqual(self.port.sent[10], self.port.sent[11])
        self.assertEqual(self.progress[-1], 100)
        self.assertFalse(self.port.opened)

    def test_mid_upload_failure_stops_at_one_chunk_and_never_reports_success(self):
        self.port.transform = lambda p: [] if p[:3] == bytes([128, 99, 0]) else [p]
        with self.assertRaises(radio.RadioError):
            self.upload()
        self.assertEqual([p[1] for p in self.port.sent[-3:]], [99] * 3)
        self.assertLess(self.progress[-1], 100)
        self.assertFalse(self.port.opened)

    def test_loss_of_the_last_reply_never_restarts_or_duplicates_the_last_packet(self):
        self.port.transform = lambda p: [] if p[:3] == bytes([128, 19, 9]) else [p]
        with self.assertRaises(radio.RadioError):
            self.upload()
        self.assertEqual(len(self.port.sent), 2327)
        self.assertLess(self.progress[-1], 100)
        self.assertFalse(self.port.opened)

    def test_shorter_versions_keep_timing_and_drop_no_long_pauses(self):
        delay = [40, 40, 40, 40, 460, 110, 30, 30, 30, 30]
        frames = [
            (Image.new("RGB", display.SIZE, (n, 0, 0)), ms) for n, ms in enumerate(delay)
        ]
        for stride in (1, 2, 4, 8):
            reduced = self.screen.sample_frames(frames, stride)
            self.assertEqual(sum(m for _, m in reduced), sum(delay))
            self.assertTrue(all(30 <= m <= 500 for _, m in reduced))
            self.assertEqual(reduced[0][0], frames[0][0])
        self.assertEqual(
            [m for _, m in self.screen.sample_frames(frames, 4)], [160, 460, 200, 30]
        )
        self.assertEqual(len(self.screen.sample_frames(frames, 1)), len(frames))
        self.assertEqual([m for _, m in frames], delay)

    def test_estimates_account_for_screen_flash_time_measured_on_hardware(self):
        from s75.pages.display import estimate

        self.assertIn("56", estimate(1))
        self.assertIn("110", estimate(120))
