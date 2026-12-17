import copy
import unittest
from unittest.mock import patch

from PySide6.QtCore import QTimer

from s75.device.lighting import LightUpload
from s75.layout import FN, KEYS
from s75.rgb.palette import GARLAND, scaled
from s75.rgb.presets import studio_profile
from s75.rgb.profiles import rgb_profile
from s75.rgb.render import BLACK
from s75.rgb.scene import KeyEffect
from tests.gui import StudioTest

PINK = (255, 78, 103)
CYAN = (4, 192, 230)
STOPS = (
    PINK,
    CYAN,
    (106, 49, 255),
    (56, 240, 26),
    (128, 43, 111),
    (12, 4, 117),
    (14, 70, 56),
    (9, 68, 208),
)


def reactive_profile():
    colors = dict.fromkeys(KEYS.keys() - {FN}, PINK)
    effects = dict.fromkeys(colors, KeyEffect(2, 4, secondary=CYAN))
    return rgb_profile(colors, effects, 3)


class Projection(unittest.TestCase):
    def make(self, profile):
        from s75.rgb.onboard import Onboard

        return Onboard.from_profile(profile)

    def test_all_palette_sizes_keep_exact_colors_and_do_not_mutate_the_draft(self):
        for count in range(2, 9):
            with self.subTest(count=count):
                profile = studio_profile(GARLAND, STOPS[:count])
                original = copy.deepcopy(profile)
                source = self.make(profile)
                frame = source.layout("checkers")
                self.assertEqual(frame.keys(), KEYS.keys())
                self.assertEqual(set(frame.values()), set(STOPS[:count]))
                self.assertEqual((frame[1], frame[2], frame[19]), (PINK, CYAN, CYAN))
                self.assertEqual(source.layout("columns")[19], PINK)
                self.assertEqual(source.layout("checkers", 1)[1], CYAN)
                self.assertEqual(source.brightness, 4)
                self.assertEqual(source.mode, 4)
                self.assertEqual(source.palette, STOPS[:count])
                self.assertEqual(profile, original)

    def test_native_movement_keeps_settings_and_drops_the_software_only_fields(self):
        source = self.make({**studio_profile(16), "direction": 1, "speed": 5})
        p = source.native(16, 1)
        self.assertEqual((p["schema"], p["mode"], p["rainbow"]), (1, 16, False))
        self.assertEqual((p["direction"], p["speed"], p["brightness"]), (1, 5, 4))
        self.assertNotIn("palette", p)
        self.assertEqual(p["color"], "#04c0e6")
        self.assertEqual(source.native(10, 0)["direction"], 3)
        self.assertTrue(source.native(7, None)["rainbow"])
        for mode in (6, 8):
            self.assertTrue(source.native(mode, 0)["rainbow"])
        for mode in range(2, 20):
            self.assertEqual(LightUpload.preset(source.native(mode, 0)).keys[0], mode)

    def test_unpressed_reactive_keys_are_not_lost_and_fn_stays_dark(self):
        source = self.make(reactive_profile())
        self.assertEqual((source.mode, source.speed, source.brightness), (2, 4, 3))
        self.assertEqual(source.palette, (PINK, CYAN))
        self.assertEqual(source.layout("checkers")[FN], BLACK)
        self.assertEqual(set(source.layout("checkers").values()), {PINK, CYAN, BLACK})
        self.assertEqual(source.native(2, 1)["color"], "#04c0e6")

    def test_per_key_palette_offsets_leave_solid_and_unassigned_keys_alone(self):
        p = rgb_profile({1: PINK, 2: CYAN}, {1: KeyEffect(16, secondary=CYAN)}, 5)
        source = self.make(p)
        for style in ("checkers", "columns", "gradient", "primary"):
            frame = source.layout(style, 1)
            self.assertEqual(frame[2], CYAN)
            self.assertEqual(frame[3], BLACK)
            self.assertEqual(frame[1], CYAN)
        self.assertEqual(source.layout("primary")[1], PINK)

    def test_invalid_inputs_cannot_make_a_hardware_preset(self):
        source = self.make(studio_profile(GARLAND))
        for mode in (0, 1, 20, -1):
            with self.assertRaises(ValueError):
                source.native(mode, 0)
        with self.assertRaises(ValueError):
            source.layout("anything")
        with self.assertRaises(ValueError):
            self.make({**reactive_profile(), "brightness": 500})


class OnboardUi(StudioTest):
    def test_a_usb_user_can_write_the_variant_and_keep_the_original_animation(self):
        self.lights.use_studio_profile(studio_profile(GARLAND, STOPS))
        before = self.lights.profile()
        self.flush()
        self.assertTrue(self.lights.onboard.isVisible())
        records = []

        def accept():
            dialog = self.app.activeModalWidget()
            dialog.tabs.button(0).click()
            dialog.pattern.setData("checkers")
            records.append(dialog.board.colors.copy())
            dialog.save.click()

        QTimer.singleShot(0, accept)
        with patch.object(LightUpload, "send", autospec=True, return_value={}) as send:
            self.lights.onboard.click()
            self.wait(lambda: self.window.worker is None)
        self.assertEqual(set(records[0].values()), {scaled(c, brightness=4) for c in STOPS})
        self.assertEqual(self.lights.profile(), before)
        self.assertEqual(send.call_count, 1)
        self.assertEqual(send.call_args.args[0].keys[0], 128)
        self.assertEqual(send.call_args.args[0].keys[9], 4)
        self.assertFalse(self.device.packets)

    def test_cancel_does_not_save_a_native_variant_or_change_a_reactive_draft(self):
        self.lights.load(reactive_profile())
        self.flush()
        before = self.lights.paint_profile()
        self.assertTrue(self.lights.onboard.isVisible())

        def cancel():
            dialog = self.app.activeModalWidget()
            dialog.tabs.button(1).click()
            dialog.mode.setData(6)
            dialog.reject()

        QTimer.singleShot(0, cancel)
        self.lights.onboard.click()
        self.flush()
        self.assertFalse(self.window.worker or self.device.packets)
        self.assertEqual(before, self.lights.paint_profile())

    def test_saving_garland_opens_a_named_builtin_animation_instead_of_defaulting_to_a_still(
        self,
    ):
        from s75.pages.onboard import OnboardDialog
        from s75.rgb.onboard import Onboard

        dlg = OnboardDialog(
            self.window, Onboard.from_profile(studio_profile(GARLAND, (PINK, CYAN)))
        )
        self.addCleanup(dlg.close)
        self.assertEqual(dlg.tabs.checkedId(), 1)
        self.assertEqual(dlg.mode.currentData(), 4)
        self.assertIn("Гирлянда", dlg.note.text())
        self.assertIn("Мерцание", dlg.note.text())
        dlg.mode.setData(11)
        self.assertIn("Волна", dlg.note.text())
        self.assertNotIn("Мерцание", dlg.note.text())
        dlg.mode.setData(4)
        self.assertEqual(dlg.upload().keys[0], 4)
        self.assertIsNone(dlg.upload().pixels)
        dlg.switch(0)
        self.assertIn("Статич", dlg.tabs.button(0).text())
        self.assertIn("Гирлянда", dlg.note.text())
        self.assertEqual(dlg.upload().keys[0], 128)
