import unittest
from unittest.mock import Mock, patch

from s75.device import usb
from s75.device.bindings import map_block
from s75.layout import KEYS


class Gauge(unittest.TestCase):
    def setUp(self):
        from s75.device import gauge

        self.gauge = gauge

    def test_digits_run_from_one_through_zero_one_per_ten_percent(self):
        for percent in range(101):
            with self.subTest(percent=percent):
                frame = self.gauge.digits(percent, row="numbers")
                self.assertEqual(frame.keys(), KEYS.keys())
                lit = [KEYS[n][0] for n, rgb in frame.items() if any(rgb)]
                self.assertEqual(lit, list("1234567890")[: (percent + 9) // 10])

    def test_bad_values_are_not_shown_as_a_full_battery(self):
        for invalid in (-1, 150, 255, 0.1, None, True):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.gauge.digits(invalid)

    def test_receiver_gauge_is_volatile_and_stops_before_function_and_navigation_columns(
        self,
    ):
        for level in (1, 9, 10, 11, 40, 75, 96, 100):
            report = self.gauge.radio_gauge(level)
            self.assertEqual((len(report), report[:3]), (32, bytes([11, 28, 0])))
            self.assertEqual(report[-1], sum(report[:-1]) & 255)
            self.assertEqual(report[6], 6)
            self.assertEqual(report[17:21], bytes([6] * 4))
            count = (level + 9) // 10
            self.assertEqual(report[7:17], bytes([5] * count + [6] * (10 - count)))
            numbers = self.gauge.radio_gauge(level, row="numbers")
            self.assertEqual(numbers[7:17], bytes([4] * count + [6] * (10 - count)))

    def test_function_row_is_the_default_and_only_f1_to_f10_are_used(self):
        for percent in range(101):
            mask = self.gauge.digits(percent)
            lit = [KEYS[n][0] for n, rgb in mask.items() if any(rgb)]
            self.assertEqual(lit, [f"F{i + 1}" for i in range((percent + 9) // 10)])

    def test_usb_buckets_are_estimates_instead_of_one_percent_increments(self):
        self.assertEqual(
            [self.gauge.usb_estimate(i) for i in range(6)], [5, 20, 40, 60, 90, 100]
        )
        with self.assertRaises(ValueError):
            self.gauge.usb_estimate(6)


class ShortcutLayer(unittest.TestCase):
    def setUp(self):
        from s75.device import battery_key

        self.key = battery_key

    def test_set_and_clear_only_change_backspace_in_the_fn_layer(self):
        before = map_block({39: 40, 1: 41, 58: 225})
        data = self.key.with_shortcut(before, True)
        self.assertEqual(data[:412], before[:412])
        self.assertEqual(data[412:416], bytes([3, 0xCA, 2, 0]))
        self.assertEqual(data[416:], before[416:])
        self.assertEqual(self.key.with_shortcut(data, False), before)

    def test_refuses_to_replace_other_assignments_or_unrecognized_data(self):
        for invalid in (bytes(64), bytes(575) + b"\x01", map_block({103: 40})):
            with self.subTest(size=len(invalid)), self.assertRaises(usb.UsbError):
                self.key.with_shortcut(invalid, True)

    def test_empty_keyboard_creates_a_canonical_empty_layer_with_only_the_shortcut(self):
        for blank in (b"\xff" * 576, bytes(576)):
            data = self.key.with_shortcut(blank, True)
            self.assertEqual(self.key.with_shortcut(data, False), map_block({}))

    def test_reads_have_a_matching_checksum_and_nine_pages_before_any_write(self):
        block = map_block({56: 44})
        pages = [block[i : i + 64] for i in range(0, 576, 64)]
        for valid in (True, False):
            c = Mock()
            c.receive.side_effect = [*pages, bytes(64)]
            c.cmd.return_value = (
                b"\x04\x02\0\x01"
                + (sum(block) + int(not valid)).to_bytes(4, "little")
                + bytes(56)
            )
            if valid:
                self.assertEqual(self.key.read_layer(c), block)
            else:
                with self.assertRaises(usb.UsbError):
                    self.key.read_layer(c)
            c.send.assert_called_once_with(usb.command(0x26, count=9))
            c.write.assert_not_called()

    def test_failed_or_unverified_read_never_writes(self):
        fake = Mock()
        fake.__enter__ = Mock(return_value=fake)
        fake.__exit__ = Mock(return_value=None)
        with (
            patch.object(self.key, "Controller", return_value=fake),
            patch.object(
                self.key, "read_layer", side_effect=[map_block({1: 40}), map_block({2: 40})]
            ),
            self.assertRaises(usb.UsbError),
        ):
            self.key.configure(True)
        fake.write.assert_not_called()

    def test_control_first_read_still_includes_checksum_of_the_erased_tail(self):
        block = self.key.with_shortcut(bytes(576), True)
        c = Mock()
        ack = b"\x04\x26\0\x01" + bytes(4) + b"\x09" + bytes(55)
        c.receive.side_effect = [ack, *(block[i : i + 64] for i in range(0, 576, 64))]
        c.cmd.return_value = b"\x04\x02\0\x01\x8e\x41" + bytes(58)
        self.assertEqual(self.key.read_layer(c), block)
        c.write.assert_not_called()


class ShortcutInput(unittest.TestCase):
    def setUp(self):
        from s75.device import trigger

        self.trigger = trigger

    def test_distinct_holds_and_release_ignore_repeat_and_other_keyboard_events(self):
        trigger = self.trigger.BatteryTrigger()

        def key(code, value):
            return self.trigger.EVENT.pack(0, 0, 1, code, value)

        trigger.accept(1, key(14, 1) + key(30, 1) + key(611, 2))
        self.assertFalse(trigger.pressed)
        trigger.accept(1, key(611, 1))
        self.assertTrue(trigger.pressed)
        trigger.accept(1, key(611, 2) + key(14, 0))
        self.assertTrue(trigger.pressed)
        trigger.accept(2, key(611, 1))
        trigger.accept(1, key(611, 0))
        self.assertTrue(trigger.pressed)
        trigger.accept(2, key(611, 0))
        self.assertFalse(trigger.pressed)

    def test_configuration_fails_closed_before_reading_any_key(self):
        key = self.trigger.BatteryTrigger()
        with (
            patch.object(
                self.trigger, "endpoints", return_value=[("/dev/input/event99", 31)]
            ),
            patch.object(self.trigger.os, "open", return_value=80),
            patch.object(self.trigger.os, "fstat", return_value=Mock(st_rdev=31)),
            patch.object(self.trigger.os, "close") as close,
            patch.object(self.trigger.os, "read", side_effect=AssertionError),
            patch.object(self.trigger, "only_shortcut", side_effect=OSError("unsupported")),
            self.assertRaises(usb.UsbError),
        ):
            key.open(None)
        close.assert_called_once_with(80)
        self.assertFalse(key.pressed)
