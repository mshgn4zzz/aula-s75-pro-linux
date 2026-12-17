import io
import os
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

import hidraw

from s75.__main__ import main

CONFIG = {
    "interface_number": 3,
    "usage_page": 0xFF60,
    "usage": 0x61,
    "path": b"/dev/hidraw735",
    "product_string": "2.4G Dongle",
}


class ReceiverSetup(unittest.TestCase):
    def setUp(self):
        self.devices = [CONFIG]
        self.enterContext(patch.object(hidraw, "enumerate", side_effect=self.enumerate))
        stat = os.stat
        access = os.access

        def describe(path, *args, **kwargs):
            if os.fsencode(path).startswith(b"/dev/hidraw"):
                return stat(os.devnull)
            return stat(path, *args, **kwargs)

        def allowed(path, *args, **kwargs):
            if os.fsencode(path).startswith(b"/dev/hidraw"):
                return True
            return access(path, *args, **kwargs)

        self.enterContext(patch("os.stat", side_effect=describe))
        self.enterContext(patch("os.access", side_effect=allowed))

    def enumerate(self, vendor_id=0, product_id=0):
        return self.devices if (vendor_id, product_id) == (0x05AC, 0x024F) else []

    def test_diagnostics_recognize_the_receiver_without_sending_anything(self):
        out = io.StringIO()
        with patch.object(hidraw, "device", side_effect=AssertionError), redirect_stdout(out):
            result = main(["--diagnose"])
        self.assertIn("2.4 GHz", out.getvalue())
        self.assertIn("/dev/hidraw735", out.getvalue())
        self.assertEqual(result, 0)

    def test_diagnostics_do_not_accept_apple_input_endpoints_or_ambiguous_receivers(self):
        for devices in (
            [CONFIG | {"usage_page": 0xFF59, "interface_number": 4}],
            [CONFIG | {"usage": 1}],
            [CONFIG | {"usage_page": 1}],
            [CONFIG | {"product_string": "Apple Keyboard"}],
            [CONFIG, CONFIG | {"path": b"/dev/hidraw736"}],
        ):
            self.devices = devices
            out = io.StringIO()
            with self.subTest(devices=devices), redirect_stdout(out):
                self.assertEqual(main(["--diagnose"]), 1)
                self.assertNotIn("/dev/hidraw735  OK", out.getvalue())


def response(payload):
    data = bytes(payload).ljust(31, b"\0")
    return data + bytes([sum(data) & 255])


class RadioPort:
    def __init__(self):
        self.opened = False
        self.sent = []
        self.pending = []
        self.level = 87
        self.identity = bytes.fromhex("40 30 00 00 45 0c 0a 80 10 01 ff ff") + bytes(16)
        self.transform = lambda packet: [packet]

    def open_path(self, path):
        if path != CONFIG["path"] or self.opened:
            raise OSError("Unrecognized path")
        self.opened = True

    def close(self):
        self.opened = False

    def write(self, data):
        if not self.opened or len(data) != 33 or data[0] or data[32] != sum(data[1:32]) & 255:
            raise AssertionError("Invalid output report")
        packet = data[1:]
        self.sent.append(packet)
        if packet[0] == 0x20:
            packet = response([0x20, 1, 0, self.level])
        elif packet[0] == 2:
            packet = response(packet[:3] + self.identity)
        self.pending.extend(self.transform(packet))
        return 33

    def read(self, length, timeout_ms):
        if length not in (32, 33) or timeout_ms <= 0 or timeout_ms > 1600:
            raise AssertionError("Invalid read bounds")
        return list(self.pending.pop(0)) if self.pending else []


class RadioTransport(unittest.TestCase):
    def setUp(self):
        from s75.device import radio

        self.radio = radio
        self.device = RadioPort()
        self.peer = radio.Receiver(CONFIG["path"], 0x05AC, 0x024F, 2, 1)
        self.lookup = self.enterContext(
            patch.object(radio, "find_receiver", return_value=self.peer)
        )
        self.enterContext(patch.object(hidraw, "device", return_value=self.device))

    def test_wireless_charge_is_a_percentage_and_uses_the_captured_packet(self):
        self.device.level = 100
        out = self.radio.read_charge(self.peer)
        self.assertEqual(out, 100)
        self.assertEqual(self.device.sent, [b"\x20\x01" + bytes(29) + b"\x21"])
        self.assertFalse(self.device.opened)

    def test_replug_does_not_redirect_a_job_to_another_receiver(self):
        self.lookup.return_value = self.radio.Receiver(CONFIG["path"], 0x05AC, 0x024F, 3, 1)
        with self.assertRaises(self.radio.RadioError):
            self.radio.read_charge(self.peer)
        self.assertFalse(self.device.sent)

    def test_stale_reports_are_skipped_and_bad_checksums_do_not_pass(self):
        self.device.transform = lambda p: [response([0x05, 16, 0]), b"\0" + p]
        self.assertEqual(self.radio.read_charge(self.peer), 87)
        self.device.transform = lambda p: [p[:-1] + bytes([p[-1] ^ 1])]
        with self.assertRaises(self.radio.RadioError):
            self.radio.read_charge(self.peer)
        self.assertFalse(self.device.opened)

    def test_no_answer_or_unknown_battery_blocks_a_write(self):
        from s75.device.lighting import LightUpload
        from s75.rgb.profiles import DEFAULT

        upload = LightUpload.preset(DEFAULT)
        for option in ("silent", 0, 101, 255):
            self.device.sent.clear()
            self.device.level = 100 if option == "silent" else option
            self.device.transform = (lambda _p: []) if option == "silent" else (lambda p: [p])
            with self.subTest(option=option), self.assertRaises(self.radio.RadioError):
                self.radio.write_light(self.peer, upload)
            self.assertEqual({p[0] for p in self.device.sent}, {0x20})
            self.assertFalse(self.device.opened)

    def test_native_lighting_is_a_single_tagged_write_not_a_stream(self):
        from s75.device.lighting import LightUpload
        from s75.rgb.profiles import DEFAULT

        upload = LightUpload.preset(
            {**DEFAULT, "mode": 16, "color": "#11AAFF", "speed": 4, "rainbow": False}
        )
        self.radio.write_light(self.peer, upload)
        self.assertEqual([p[0] for p in self.device.sent], [32, 2, 5])
        self.assertEqual(
            self.device.sent[-1],
            response([5, 16, 0, 16, 17, 170, 255, 0, 0, 0, 0, 0, 5, 4, 0, 0, 0, 170, 85]),
        )

    def test_a_single_static_layout_uses_twenty_one_ordered_chunks(self):
        from s75.device.lighting import LightUpload

        upload = LightUpload.static({1: (1, 2, 3), 102: (0, 255, 2)}, 5)
        self.radio.write_light(self.peer, upload)
        probe, model, mode, *blocks = self.device.sent
        self.assertEqual(model[0], 2)
        self.assertEqual(probe[0], 0x20)
        self.assertEqual(mode[:4], bytes([5, 16, 0, 128]))
        self.assertEqual(mode[12], 5)
        self.assertEqual(len(blocks), 21)
        self.assertEqual(
            [b[:3] for b in blocks],
            [bytes([20, 28, n]) for n in range(20)] + [bytes([20, 16, 20])],
        )
        body = b"".join(b[3 : 3 + b[1]] for b in blocks)
        self.assertEqual(body[4:8], bytes([1, 1, 2, 3]))
        self.assertEqual(body[408:412], bytes([102, 0, 255, 2]))
        self.assertEqual(body[-2:], b"\xaa\x55")
        self.assertEqual(len(body), 576)
        self.assertFalse(self.device.opened)

    def test_interruption_aborts_and_does_not_repeat_or_continue_the_partial_upload(self):
        from s75.device.lighting import LightUpload

        self.device.transform = lambda p: [] if p[:3] == bytes([20, 28, 2]) else [p]
        with self.assertRaises(self.radio.RadioError):
            self.radio.write_light(self.peer, LightUpload.static({1: (9, 9, 9)}, 4))
        self.assertEqual(
            [(b[0], b[2]) for b in self.device.sent],
            [(32, 0), (2, 0), (5, 0), (20, 0), (20, 1), (20, 2)],
        )
        self.assertFalse(self.device.opened)

    def test_case_only_writes_never_displace_key_lighting_over_radio(self):
        from s75.device.lighting import LightUpload

        with self.assertRaises(ValueError):
            self.radio.write_light(self.peer, LightUpload(case=33))
        self.assertFalse(self.device.sent)

    def test_device_info_is_read_only_and_returns_the_keyboard_firmware(self):
        self.assertEqual(self.radio.read_version(self.peer), 0x0110)
        self.assertEqual(self.device.sent, [response([2, 1, 0])])

    def test_reused_dongle_id_is_not_sufficient_for_writes(self):
        from s75.device.lighting import LightUpload
        from s75.rgb.profiles import DEFAULT

        self.device.identity = bytes.fromhex("40 30 00 00 45 0c 03 88 10 01") + bytes(18)
        for task in (
            lambda: self.radio.sync_clock(self.peer),
            lambda: self.radio.write_light(self.peer, LightUpload.preset(DEFAULT)),
        ):
            self.device.sent.clear()
            with self.assertRaises(self.radio.RadioError):
                task()
            self.assertEqual([p[0] for p in self.device.sent], [32, 2])
            self.assertFalse(self.device.opened)

    def test_another_board_with_matching_usb_ids_is_not_mistaken_for_the_s75(self):
        self.device.identity = bytes.fromhex("41 30 00 00 45 0c 0a 80 10 01") + bytes(18)
        with self.assertRaises(self.radio.RadioError):
            self.radio.sync_clock(self.peer)
        self.assertEqual([p[0] for p in self.device.sent], [32, 2])
