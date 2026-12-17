import unittest
from unittest.mock import patch

from s75.device import usb


class Hardware(unittest.TestCase):
    def test_radio_profile_can_be_restored_over_usb_only_after_a_full_checksum(self):
        controller = usb.Controller()
        expected = usb.tagged([128, 255, 255, 255, 0, 0, 0, 0, 0, 5])
        stored = expected[:14] + b"\xaa\x55" + bytes([255]) * 48
        self.assertEqual(sum(stored + usb.ERASED_LIGHT), 0x7411)
        for sample, checksum, result in (
            (stored, 0x7411, expected),
            (stored, 0x7412, None),
            (stored[:-1] + b"\0", 0x7411 - 255, None),
        ):
            end = b"\x04\x02\0\x01" + checksum.to_bytes(4, "little") + bytes(56)
            with (
                patch.object(controller, "send"),
                patch.object(controller, "receive", side_effect=[sample, usb.ERASED_LIGHT]),
                patch.object(controller, "cmd", return_value=end),
            ):
                self.assertEqual(controller.stored_light(), result)

    def test_exact_f6_status_ranges(self):
        c = usb.Controller()
        for value, text in enumerate(
            ("0–5%", "6–25%", "26–50%", "51–75%", "76–95%", "96–100%")
        ):
            reply = bytes((4, 246, 0, 1, value)) + bytes(59)
            with patch.object(c, "cmd", return_value=reply) as cmd:
                self.assertEqual(c.battery(), value)
                self.assertEqual(usb.battery_text(value), text)
                self.assertEqual(cmd.call_count, 1)
                self.assertEqual(cmd.call_args.args[0], 0xF6)

    def test_invalid_f6_is_not_empty_battery(self):
        for p in (
            bytes(64),
            b"\x04\xf6\0\1",
            b"\x04\xf5\0\1\5" + bytes(59),
            b"\x04\xf6\0\1\6" + bytes(59),
            b"\x04\xf6\0\1\5" + bytes(58) + b"\x55",
            b"\x04\xf6\0\xff\4" + bytes(59),
        ):
            c = usb.Controller()
            with (
                patch.object(c, "cmd", return_value=p),
                self.assertRaises(usb.UsbError),
            ):
                c.battery()

    def test_empty_page_requires_checksum(self):
        header = usb._reply(0x12, 1, 1)
        end = bytearray(usb._reply(2, 1))
        empty = b"\xff" * 64
        c = usb.Controller()
        for checksum, result in [(0, None), (0x7F80, empty)]:
            end[4:8] = checksum.to_bytes(4, "little")
            with (
                patch("time.sleep"),
                patch.object(c, "send"),
                patch.object(c, "receive", side_effect=[header, empty, bytes(end)]),
            ):
                self.assertEqual(c.stored_light(allow_empty=True), result)

    def test_case_mode_keeps_the_main_profile_intact(self):
        main = usb.lighting(6, (255, 78, 103), True, 5, 3, 0)
        empty = b"\xff" * 64
        for mode in range(32, 37):
            stored = [main]
            writes = []

            def write(op, data, apply=True, writes=writes, stored=stored):
                self.assertEqual(op, 0x13)
                writes.append(data)
                stored[0] = empty if data[0] >= 32 and data[0] <= 36 else data
                return bytes(4) + sum(data).to_bytes(4, "little") + bytes(56)

            c = usb.Controller()
            with (
                patch.object(
                    c, "stored_light", side_effect=lambda stored=stored, **kw: stored[0]
                ),
                patch.object(c, "write", side_effect=write),
                patch("time.sleep"),
            ):
                c.set_case(mode)
            self.assertEqual(writes, [usb.tagged([mode]), main])
            self.assertEqual(stored[0], main)

    def test_body_does_not_restore_unknown_profiles(self):
        c = usb.Controller()
        with (
            patch.object(c, "stored_light", return_value=None),
            patch.object(c, "write") as send,
        ):
            with self.assertRaises(usb.UsbError):
                c.set_case(34)
            for x in (0, 37, 255, 31, 32.0):
                with self.assertRaises(ValueError):
                    c.set_case(x)
            send.assert_not_called()


class Guard(unittest.TestCase):
    def test_never_commits_ff_and_does_not_duplicate_preserved_page(self):
        c = usb.Controller()
        for start in (usb.ERASED_LIGHT, usb.lighting(5, (4, 2, 7), False, 5, 4, 0)):
            with (
                patch.object(c, "stored_light", return_value=start),
                patch.object(c, "write") as send,
                patch("time.sleep"),
            ):
                c.set_case(36)
                send.assert_called_once_with(0x13, usb.tagged([36]))

    def test_changed_page_is_not_overwritten(self):
        c = usb.Controller()
        main = usb.lighting(5, (4, 2, 7), False, 5, 4, 0)
        changed = usb.lighting(1, (7, 2, 7), False, 5, 4, 0)
        for after in (None, changed):
            with (
                patch.object(c, "stored_light", side_effect=[main, after]),
                patch.object(c, "write") as send,
                patch("time.sleep"),
            ):
                with self.assertRaises(usb.UsbError):
                    c.set_case(33)
                send.assert_called_once_with(0x13, usb.tagged([33]))

    def test_apply_both_last_write_verified_even_when_case_checksum_is_special(self):
        c = usb.Controller()
        main = usb.lighting(7, (11, 22, 33), False, 4, 1, 0)
        for good in (True, False):
            ack = bytes(4) + (sum(main) if good else 0).to_bytes(4, "little") + bytes(56)
            with (
                patch.object(
                    c,
                    "stored_light",
                    side_effect=[usb.ERASED_LIGHT, usb.ERASED_LIGHT, main],
                ),
                patch.object(c, "write", side_effect=[bytes(64), ack]) as write,
                patch("time.sleep"),
            ):
                if good:
                    c.set_case(32, keys=main)
                else:
                    with self.assertRaisesRegex(usb.UsbError, "подтвердить"):
                        c.set_case(32, keys=main)
                self.assertEqual(
                    [v.args for v in write.call_args_list],
                    [(0x13, usb.tagged([32])), (0x13, main)],
                )
        with patch.object(c, "write") as send:
            for data in (bytes(64), usb.ERASED_LIGHT, usb.tagged([34])):
                with self.assertRaises(ValueError):
                    c.set_case(33, keys=data)
            send.assert_not_called()
