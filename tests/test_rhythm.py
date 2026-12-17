import copy
import unittest

from s75.device import radio
from s75.layout import KEYS
from s75.rgb.palette import GARLAND
from s75.rgb.presets import studio_profile
from s75.rgb.profiles import DEFAULT, rgb_profile
from s75.rgb.scene import KeyEffect
from tests.test_onboard import CYAN, PINK, STOPS, reactive_profile


class Rhythm(unittest.TestCase):
    def setUp(self):
        from s75.rgb import rhythm

        self.module = rhythm

    def test_radio_music_is_the_confirmed_temporary_packet_and_never_uses_static_reports(
        self,
    ):
        levels = (3, 5, 6, 6, 5, 3, 2, 0, 0, 1, 2, 4, 6, 6, 5)
        expected = bytes.fromhex(
            "0b1c000a07260305060605030200000102040606050000000000000000000094"
        )
        self.assertEqual(radio.music_packet(10, 7, levels, 38), expected)
        for args in (
            (12, 7, levels, 38),
            (10, -1, levels, 38),
            (10, 7, levels, 101),
            (10, 7, levels[:9], 38),
            (10, 7, (*levels[:14], 7), 38),
        ):
            with self.assertRaises(ValueError):
                radio.music_packet(*args)

    def test_grid_matches_the_s75_hardware_and_bar_heights_follow_the_digit_row(self):
        cells = self.module.CELLS
        self.assertEqual(set(cells), set(KEYS))
        self.assertEqual(
            [cells[key] for key in range(20, 30)], [(n, 4) for n in range(1, 11)]
        )
        self.assertEqual((cells[94], cells[101], cells[85]), ((6, 0), (14, 1), (13, 2)))
        self.assertEqual(len(set(cells.values())), 80)

    def test_original_usb_garland_and_radio_bars_are_both_animated(self):
        p = studio_profile(GARLAND, (PINK, CYAN))
        preserved = copy.deepcopy(p)
        effect = self.module.Motion(p)
        frames = [effect.radio_frame(n / 15) for n in range(90)]
        self.assertEqual(len({(v.front, v.back) for v in frames}), 1)
        self.assertEqual({frames[0].front, frames[0].back}, {7, 10})
        self.assertGreater(len({v.heights for v in frames}), 35)
        self.assertEqual(p, preserved)
        self.assertNotEqual(effect.scene.frame(0), effect.scene.frame(1))
        for bar in frames:
            self.assertTrue(all(0 <= h <= 6 for h in bar.heights))
            self.assertEqual(len(bar.heights), 15)
            self.assertEqual(bar.preview().keys(), KEYS.keys())

    def test_larger_palette_cycles_between_available_colors_over_time(self):
        effect = self.module.Motion(studio_profile(16, STOPS))
        frames = [effect.radio_frame(t) for t in range(40)]
        self.assertGreaterEqual(len({f.front for f in frames}), 3)
        self.assertTrue(all(f.front != f.back for f in frames))

    def test_static_or_key_listening_scenes_cannot_start_continuous_background_playback(self):
        for p in (
            DEFAULT,
            studio_profile(1),
            reactive_profile(),
            {**studio_profile(GARLAND), "brightness": 0},
        ):
            with self.assertRaises(ValueError):
                self.module.Motion(p)

    def test_local_per_key_animation_stays_unchanged_on_usb(self):
        profile = rgb_profile({1: PINK, 2: CYAN}, {2: KeyEffect(7, 3)}, 5)
        motion = self.module.Motion(profile)
        self.assertEqual(motion.scene.frame(2)[1], PINK)
        self.assertEqual(motion.scene.frame(2)[3], (0, 0, 0))
        self.assertEqual(motion.radio_frame(2).back, 0)

    def test_wave_replays_the_temporal_pattern_verified_on_the_receiver(self):
        motion = self.module.Motion(studio_profile(GARLAND, (PINK, CYAN)), wave=True)
        a = motion.radio_frame(0)
        self.assertEqual((a.front, a.back), (10, 7))
        self.assertEqual(a.heights, (3, 5, 6, 6, 5, 3, 2, 0, 0, 1, 2, 4, 6, 6, 5))
        self.assertEqual(
            motion.radio_frame(0.065 * 19).heights, tuple(6 - n for n in a.heights)
        )
        self.assertEqual(motion.radio_frame(0.065 * 38).heights, a.heights)
        self.assertNotEqual(a.heights, motion.radio_frame(0.065).heights)
        self.assertEqual(
            motion.scene.frame(1.0),
            self.module.Motion(studio_profile(GARLAND, (PINK, CYAN))).scene.frame(1.0),
        )
