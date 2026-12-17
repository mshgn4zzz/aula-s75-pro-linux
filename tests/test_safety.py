import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication

from s75 import app
from s75.device import usb
from s75.device.bindings import map_block, rgb_block
from s75.device.macros import encode_macros, macro_mapping_block
from s75.keymap import mapping_data
from s75.layout import KEYS
from s75.pages import lighting
from s75.storage import read_json


class PacketSafety(unittest.TestCase):
    def test_device_descriptors_must_identify_the_pro(self):
        descriptor = {"interface_number": 3, "usage_page": 0xFF13, "path": b"/dev/mock"}
        with patch("os.access", return_value=True):
            for name in (None, "", "S75", "AULA-S75", "AULA-S75ProMax", "Other-S75-Pro"):
                with (
                    self.subTest(name=name),
                    patch.object(
                        usb.hid,
                        "enumerate",
                        return_value=[dict(descriptor, product_string=name)],
                    ),
                    self.assertRaises(usb.UsbError),
                ):
                    usb.find_port()
            with patch.object(
                usb.hid,
                "enumerate",
                return_value=[{}, dict(descriptor, product_string="SONiX AULA-S75Pro")],
            ):
                self.assertEqual(usb.find_port(), descriptor["path"])

    def test_missing_usage_page_reports_permissions_without_opening_a_device(self):
        descriptor = {
            "interface_number": 3,
            "product_string": "SONiX AULA-S75Pro",
            "path": b"/dev/mock",
        }
        with patch.object(usb.hid, "device") as device:
            for entry in (descriptor, dict(descriptor, usage_page=0)):
                with patch.object(usb.hid, "enumerate", return_value=[entry]):
                    with (
                        patch("os.access", return_value=False),
                        self.assertRaisesRegex(usb.UsbError, "udev"),
                    ):
                        usb.open_port(3)
                    with (
                        patch("os.access", return_value=True),
                        self.assertRaises(usb.UsbError),
                    ):
                        usb.open_port(3)
            device.assert_not_called()

    def test_index_and_hid_usage_must_be_integers(self):
        for bad in ({True: 4}, {1: 4.0}, {96: 4}, {1: 175}, {None: 4}, {1: []}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                map_block(bad)
        for bad in ({True: (0, 0, 0)}, {1: None}, {1: (1, True, 3)}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                rgb_block(bad)

    def test_no_header_for_invalid_or_oversized_packets(self):
        controller = usb.Controller()
        frame = dict.fromkeys(KEYS, (2, 4, 8))
        with (
            patch.object(controller, "send") as send,
            patch.object(controller, "receive", return_value=bytes(64)),
        ):
            for bad in (
                {},
                {True: (1, 2, 3)} | frame,
                {1.0: (1, 2, 3)} | frame,
                frame | {1: (0, 0)},
                frame | {1: (True, 0, 1)},
                frame | {20: (256, 0, 0)},
            ):
                with self.subTest(size=len(bad)), self.assertRaises(ValueError):
                    controller.live(bad)
            send.assert_not_called()
        with self.assertRaises(ValueError):
            usb.tagged([1] * 63)
        with patch.object(controller, "cmd") as cmd, patch.object(controller, "send"):
            for op, payload in [
                (0x13, usb.tagged([0]) * 2),
                (0x23, usb.tagged([1])),
                (0x60, usb.tagged([0])),
            ]:
                with self.subTest(op=op), self.assertRaises(ValueError):
                    controller.write(op, payload)
            cmd.assert_not_called()

    def test_invalid_macros_are_rejected_before_usb(self):
        for bad in (
            {0: [[]]},
            {0: [None]},
            {0: [["Delay", True]]},
            {0: [[[], 4]]},
            {0: [], "1": []},
            {0: [["Delay", 15]] * 780},
        ):
            with self.subTest(size=len(bad)), self.assertRaises(ValueError):
                encode_macros(bad)
        for bad in (
            {1: {"macro": 0}},
            {True: {"macro": 0, "mode": 0, "loops": 1}},
            {1: {"macro": 1, "mode": 1, "loops": 0}},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                macro_mapping_block(bad)

    def test_profile_indices_are_canonical(self):
        for key in ("01", "+1", True, "١", " 1", "1.0", "0", "96"):
            data = {"schema": 1, "maps": [{key: 4}, {}]}
            with self.subTest(key=key), self.assertRaises(ValueError):
                mapping_data(data, map_block)
        for key in ("schema", "brightness", "mode", "speed", "direction", "bar"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                lighting.validate({**lighting.DEFAULT, key: True})

    def test_no_ambiguous_or_unbounded_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "profile.json"
            for value in (
                '{"schema":1,"schema":2}',
                '{"a":NaN}',
                "[1, 2]",
                "[" * 1200 + "]" * 1200,
                " " * 1048577,
            ):
                file.write_text(value)
                with self.subTest(size=len(value)), self.assertRaises(ValueError):
                    read_json(file)


class DraftSafety(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or app.create_app()

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.enterContext(patch.object(lighting, "DATA", self.root))
        self.enterContext(patch.object(app, "find_port", return_value=b"/dev/none"))
        self.enterContext(patch.object(usb, "open_port", side_effect=AssertionError))

    def window(self):
        w = app.Window()
        self.addCleanup(w.deleteLater)
        return w

    def test_opening_and_closing_never_rewrites_drafts(self):
        p = self.root / "lights.json"
        initial = json.dumps(lighting.DEFAULT)
        p.write_text(initial)
        w = self.window()
        w.lights.switch(1)
        w.lights.save_draft()
        self.assertEqual(p.read_text(), initial)
        self.assertFalse((self.root / "keys-rgb.json").exists())

    def test_broken_draft_is_preserved_even_if_other_zone_changes(self):
        p = self.root / "keys-rgb.json"
        p.write_text('{"schema":')
        w = self.window()
        w.lights.presets.mode.setData(7)
        w.lights.save_draft()
        self.assertEqual(p.read_text(), '{"schema":')
        self.assertEqual(read_json(self.root / "lights.json")["mode"], 7)

    def test_concurrent_edits_do_not_overwrite_newer_file(self):
        w = self.window()
        p = self.root / "lights.json"
        newer = json.dumps({**lighting.DEFAULT, "mode": 6})
        p.write_text(newer)
        w.lights.presets.mode.setData(7)
        w.lights.save_draft()
        self.assertEqual(p.read_text(), newer)

    def test_malformed_profiles_are_rejected_atomically(self):
        w = self.window()
        lights = w.lights
        before = lights.profile()
        for bad in (
            None,
            [],
            {"kind": "rgb", "schema": 1, "colors": {1: None}, "brightness": 1},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                lights.load(bad)
            self.assertEqual(lights.profile(), before)
