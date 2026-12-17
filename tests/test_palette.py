import json
import unittest
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest

from s75.device import usb
from s75.device.lighting import LightUpload
from s75.geometry import RECTS
from s75.layout import FN, KEYS, valid_color
from s75.rgb.palette import GARLAND, GARLAND_COLORS, MAX_COLORS, rainbow_color, sample
from s75.rgb.presets import gradient, preset_scene, studio_profile
from s75.rgb.profiles import read_profile, rgb_profile, validate
from s75.rgb.scene import KeyEffect, Scene
from tests.gui import StudioTest

TRIO = ((248, 32, 0), (12, 180, 0), (231, 141, 0))


class PaletteRendering(unittest.TestCase):
    def test_one_flash_traverses_all_eight_colors_in_order_for_every_key(self):
        palette = (
            (240, 0, 0),
            (0, 240, 0),
            (0, 0, 240),
            (240, 96, 0),
            (0, 240, 96),
            (96, 0, 240),
            (0, 220, 220),
            (220, 0, 220),
        )
        fx = KeyEffect(2, speed=3).with_colors(palette)
        scene = Scene({39: palette[0], 56: palette[0]}, {39: fx, 56: fx}, 5)
        for key, start in ((39, 0.0), (56, 13.42)):
            self.assertEqual(scene.frame(start)[key], (0, 0, 0))
            for index, stop in enumerate(palette):
                t = index / 7 * 0.70
                expected = tuple(round(v * (1 - t) ** 1.6) for v in stop)
                self.assertEqual(scene.frame(start + t * 0.79, {key: start})[key], expected)
            self.assertEqual(scene.frame(start + 1, {key: start})[key], (0, 0, 0))

    def test_an_eight_color_fade_returns_to_the_first_color_and_stays_there(self):
        palette = tuple((n * 25, 30, 180) for n in range(8))
        fx = KeyEffect(3).with_colors(palette)
        scene = Scene({39: palette[0]}, {39: fx}, 5)
        self.assertEqual(scene.frame(2.9, {39: 2.9})[39], (0, 0, 0))
        for t in (0, 4, 9.875, 10520):
            self.assertEqual(scene.frame(t)[39], palette[0])

    def test_rainbow_rounding_matches_qt_within_one_channel_step(self):
        for n in range(-130, 10200, 7):
            hue = n / 10000
            expected = QColor.fromHsvF(hue % 1, 0.87, 1).getRgb()[:3]
            actual = rainbow_color(hue)
            for channel, reference in zip(actual, expected, strict=True):
                self.assertLessEqual(abs(channel - reference), 1)

    def test_interpolation_reaches_every_stop_and_wraps(self):
        for i, stop in enumerate(TRIO):
            self.assertEqual(sample(TRIO, i / len(TRIO)), stop)
            self.assertEqual(sample(TRIO, i / 2, loop=False), stop)
        self.assertEqual(sample(TRIO, 0), sample(TRIO, 1))
        self.assertEqual(sample(TRIO, 2, loop=False), TRIO[-1])
        self.assertEqual(sample(TRIO, -0.5), sample(TRIO, 0.5))
        self.assertEqual(sample(TRIO, -1e-18), TRIO[0])
        self.assertAlmostEqual(sample(TRIO, 1 / 6)[0], 130.0)

    def test_garland_matches_the_two_color_device_demo(self):
        colors = dict.fromkeys(KEYS, GARLAND_COLORS[0])
        effects = {}
        for n, key in enumerate(KEYS):
            if key != FN:
                mode = 2 + n % 18
                effects[key] = KeyEffect(
                    mode, direction=2 if mode == 10 else 0, secondary=GARLAND_COLORS[1]
                )
        original = Scene(colors, effects, 4)
        studio = preset_scene(studio_profile(GARLAND))
        self.assertFalse(studio.triggers)
        for t in (0.0, 0.321, 1.76, 13.371):
            events = {
                key: t - (t + n * 0.13) % 1.4
                for n, key in enumerate(sorted(original.triggers))
            }
            self.assertEqual(studio.frame(t), original.frame(t, events))

    def test_every_effect_stays_inside_the_custom_palette(self):
        for mode in range(2, GARLAND + 1):
            scene = preset_scene(studio_profile(mode, TRIO))
            frames = [
                scene.frame(t / 10, dict.fromkeys(scene.triggers, (t // 8) * 0.8))
                for t in range(38)
            ]
            with self.subTest(mode=mode):
                self.assertTrue(all(f.keys() == KEYS.keys() for f in frames))
                self.assertTrue(
                    all(valid_color(c) and not c[2] for f in frames for c in f.values())
                )
                self.assertTrue(any(f != frames[0] for f in frames))
                self.assertNotIn(FN, scene.triggers)

    def test_profile_roundtrip_does_not_downgrade_a_palette(self):
        palette = KeyEffect(16).with_colors(TRIO)
        duo = KeyEffect(7, secondary=(0, 3, 5))
        profile = rgb_profile({1: TRIO[0], 2: (1, 2, 3)}, {1: palette, 2: duo}, 4)
        self.assertEqual(profile["schema"], 4)
        restored = read_profile(json.loads(json.dumps(profile)))
        self.assertEqual(restored[1], {1: palette, 2: duo})
        self.assertEqual(rgb_profile(*restored), profile)
        self.assertEqual(rgb_profile({2: TRIO[0]}, {2: duo}, 4)["schema"], 3)
        for bad in (None, {}, [], [[1, 2]], [[True, 1, 2]], [TRIO[0]] * 7):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                invalid = json.loads(json.dumps(profile))
                invalid["effects"]["1"]["extra"] = bad
                read_profile(invalid)

    def test_live_presets_cannot_reach_the_native_writer(self):
        valid = studio_profile(GARLAND)
        self.assertEqual(validate(valid), valid)
        for changes in (
            {"schema": 1},
            {"rainbow": True},
            {"mode": 0},
            {"color": "#ffffff"},
            {"palette": []},
            {"palette": ["#a134f4"] * 9},
            {"palette": ["#a134f4", 1]},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                validate(valid | changes)
        for mode in (1, 6, 8, 16, GARLAND):
            with self.assertRaises(ValueError):
                LightUpload.preset(studio_profile(mode))


class PaletteControls(StudioTest):
    def test_double_click_edits_only_the_chosen_palette_slot(self):
        self.lights.switch(1)
        self.editor.select({39})
        self.editor.pick_scheme(1)
        self.flush()
        with patch(
            "s75.widgets.picker.QColorDialog.getColor", return_value=QColor("#1afa6d")
        ) as dialog:
            QTest.mouseDClick(self.editor.picker.bar.items[0], Qt.LeftButton)
            self.flush()
            dialog.assert_called_once()
        self.assertEqual(self.lights.colors[39], (26, 250, 109))
        self.assertEqual(self.lights.effects[39].secondary, GARLAND_COLORS[1])
        self.assertEqual(self.editor.target, 0)
        self.assertFalse(self.device.packets)

    def test_a_new_project_does_not_inherit_the_last_projects_palette(self):
        self.lights.switch(1)
        self.editor.select({56})
        self.editor.pick_scheme(1)
        self.editor.add_color()
        self.editor.pick_scheme(2)
        self.lights.load(rgb_profile({56: (5, 10, 115)}, {}, 4))
        self.editor.pick_scheme(1)
        self.assertEqual(self.editor.count, 2)
        self.assertEqual(self.lights.colors[56], (5, 10, 115))

    def test_select_unlit_key_and_build_eight_colors_with_only_visible_controls(self):
        lights, editor = self.lights, self.editor
        lights.zones.button(1).click()
        self.flush()
        board = lights.board
        pos = (board.origin + RECTS[39].center() * board.scale).toPoint()
        QTest.mouseClick(board, Qt.LeftButton, Qt.NoModifier, pos)
        self.flush()
        self.assertEqual(editor.selection, {39})
        self.assertTrue(editor.color_modes[1].isVisible())
        self.assertFalse(lights.colors or lights.effects)
        QTest.mouseClick(editor.color_modes[1], Qt.LeftButton)
        self.flush()
        self.assertEqual(lights.effects[39].mode, 8)
        self.assertEqual((lights.colors[39], *lights.effects[39].additional), GARLAND_COLORS)
        bar = editor.picker.bar
        self.assertTrue(bar.isVisible())
        self.assertFalse(bar.remove.isEnabled())
        for count in range(2, 9):
            if count > 2:
                self.assertTrue(bar.add.isVisible() and bar.add.isEnabled())
                QTest.mouseClick(bar.add, Qt.LeftButton)
                self.flush()
            self.assertEqual(
                [x.isVisible() for x in bar.items], [i < count for i in range(8)]
            )
            self.assertEqual(editor.target, count - 1)
            self.assertTrue(bar.items[count - 1].isChecked())
        self.assertFalse(bar.add.isEnabled())
        expected = []
        for n, item in enumerate(bar.items):
            QTest.mouseClick(item, Qt.LeftButton)
            field = editor.picker.hex
            QTest.mouseClick(field, Qt.LeftButton)
            field.selectAll()
            value = (10 + n, 130 + n, 210 - n)
            expected.append(value)
            QTest.keyClicks(field, bytes(value).hex())
            QTest.keyClick(field, Qt.Key_Return)
            self.flush()
            self.assertEqual(item.value, value)
        self.assertEqual((lights.colors[39], *lights.effects[39].additional), tuple(expected))
        self.assertEqual(set(lights.effects), {39})
        for count in range(7, 1, -1):
            QTest.mouseClick(bar.remove, Qt.LeftButton)
            self.flush()
            self.assertEqual(len(lights.effects[39].additional) + 1, count)
        self.assertFalse(bar.remove.isEnabled())
        self.assertTrue(bar.add.isEnabled())
        self.assertFalse(self.device.packets)

    def test_static_key_becomes_a_color_cycle_and_undo_restores_the_original(self):
        self.lights.switch(1)
        self.editor.select({56})
        self.editor.set_color("#FE7E0C")
        before = self.lights.profile()
        self.assertTrue(self.editor.schemes.isVisible())
        self.editor.color_modes[1].click()
        self.assertEqual(self.lights.colors[56], (254, 126, 12))
        self.assertEqual(self.lights.effects[56].mode, 8)
        self.assertIsNotNone(self.lights.effects[56].secondary)
        self.lights.undo()
        self.assertEqual(self.lights.profile(), before)
        self.editor.color_modes[2].click()
        self.assertTrue(self.lights.effects[56].rainbow)
        self.lights.undo()
        self.assertEqual(self.lights.profile(), before)

    def test_all_keys_with_mixed_flash_colors_leave_fn_off_and_keep_the_effect(self):
        keys = set(KEYS) - {FN}
        colors = dict.fromkeys(keys, (94, 200, 190))
        effects = {k: KeyEffect(2, speed=k % 6) for k in keys}
        effects[39] = KeyEffect(2, speed=3, secondary=(245, 181, 32))
        self.lights.load(rgb_profile(colors, effects, 5))
        self.editor.select(KEYS)
        before = self.lights.profile()
        self.assertTrue(self.editor.schemes.isVisible())
        self.editor.color_modes[1].click()
        self.assertEqual(self.editor.selection, keys)
        self.assertNotIn(FN, self.lights.colors)
        self.assertEqual(self.lights.effects[39], effects[39])
        self.assertTrue(self.editor.picker.bar.isVisible())
        self.editor.picker.bar.add.click()
        self.editor.set_color("#ff2255")
        for k, fx in self.lights.effects.items():
            self.assertEqual(fx.mode, 2)
            self.assertEqual(fx.speed, effects[k].speed)
            self.assertEqual(fx.extra, ((255, 34, 85),))
        for _ in range(3):
            self.lights.undo()
        self.assertEqual(self.lights.profile(), before)
        self.assertFalse(self.device.packets)

    def test_select_all_exposes_saved_reactive_palette_and_keeps_fn_independent(self):
        reactive = set(KEYS) - {FN}
        colors = dict.fromkeys(reactive, TRIO[0])
        colors[FN] = (32, 54, 213)
        effects = dict.fromkeys(reactive, KeyEffect(2).with_colors(TRIO))
        self.lights.load(rgb_profile(colors, effects, 5))
        self.editor.groups["Все"].click()
        self.flush()
        bar = self.editor.picker.bar
        self.assertEqual(self.editor.selection, set(KEYS))
        self.assertTrue(bar.isVisible())
        self.assertEqual(self.editor.count, 3)
        self.assertTrue(self.editor.color_modes[1].isChecked())
        bar.items[0].click()
        self.editor.set_color("#1155BB")
        for _ in range(5):
            bar.add.click()
        saved = self.lights.profile()
        self.editor.select(())
        self.lights.load(saved)
        self.editor.groups["Все"].click()
        self.assertTrue(bar.isVisible())
        self.assertEqual(self.editor.count, 8)
        self.assertEqual(bar.items[0].value, (17, 85, 187))
        bar.move_stop(0, 7)
        self.assertEqual(bar.items[7].value, (17, 85, 187))
        bar.remove.click()
        self.assertEqual(self.editor.count, 7)
        self.assertEqual(self.lights.colors[FN], colors[FN])
        self.assertNotIn(FN, self.lights.effects)
        self.assertEqual(set(self.lights.effects), reactive)
        self.editor.pick_mode(0)
        self.assertFalse(self.lights.colors)
        self.assertFalse(self.device.packets)

    def test_two_colors_already_show_the_same_bar_as_eight(self):
        self.lights.switch(1)
        self.editor.select({1})
        self.editor.pick_mode(2)
        self.editor.pick_scheme(1)
        self.assertTrue(self.editor.picker.bar.isVisible())
        self.editor.picker.bar.move_stop(0, 1)
        self.assertEqual(self.lights.effects[1].secondary, (55, 227, 223))
        for _ in range(6):
            self.editor.picker.bar.add.click()
        profile = self.lights.profile()
        self.editor.pick_scheme(2)
        self.editor.pick_scheme(1)
        self.assertEqual(self.lights.profile(), profile)
        self.assertFalse(self.device.packets)

    def test_full_board_add_select_hex_remove_and_restore(self):
        panel = self.presets
        panel.mode.setData(GARLAND)
        self.assertTrue(panel.live)
        self.assertEqual(panel.color_picker.stops, GARLAND_COLORS)
        self.assertEqual(self.lights.apply.text(), "Запустить")
        bar = panel.color_picker.bar
        for count in range(3, MAX_COLORS + 1):
            bar.add.click()
            self.assertEqual(len(panel.color_picker.stops), count)
            self.assertEqual(panel.color_picker.target, count - 1)
        self.assertFalse(bar.add.isEnabled())
        bar.items[2].click()
        field = panel.color_picker.hex
        field.selectAll()
        QTest.keyClicks(field, "#123DEF")
        QTest.keyClick(field, Qt.Key_Return)
        self.assertEqual(self.lights.profile()["palette"][2], "#123def")
        self.assertEqual(panel.color_picker.stops[:2], GARLAND_COLORS)
        bar.items[1].click()
        bar.remove.click()
        self.assertEqual(panel.color_picker.stops[1], (18, 61, 239))
        saved = self.lights.profile()
        self.assertTrue(self.lights.save_draft())
        panel.select_scheme(2)
        self.assertNotIn("palette", self.lights.profile())
        self.lights.load(json.loads((self.root / "lights.json").read_text()))
        self.assertEqual(self.lights.profile(), saved)
        self.assertEqual(panel.mode.currentData(), GARLAND)
        self.assertFalse(self.device.packets)

    def test_per_key_palette_preserves_other_keys_and_history(self):
        self.lights.switch(1)
        ed = self.editor
        ed.select({39, 56, 57, 58})
        ed.pick_mode(16)
        ed.pick_scheme(1)
        ed.picker.bar.add.click()
        for _ in range(5):
            ed.picker.bar.add.click()
        self.assertEqual(ed.target, 7)
        self.assertEqual(ed.count, 8)
        ed.set_color("#112233")
        before = self.lights.profile()
        self.assertEqual(before["schema"], 4)
        self.assertEqual(before["effects"][39]["extra"][-1], (17, 34, 51))
        ed.picker.bar.items[0].click()
        ed.picker.bar.remove.click()
        self.assertEqual(len(self.lights.effects[39].extra), 5)
        self.lights.undo()
        self.assertEqual(self.lights.profile(), before)
        ed.select({39})
        ed.picker.bar.items[5].click()
        ed.picker.hex.selectAll()
        QTest.keyClicks(ed.picker.hex, "01A3DF")
        QTest.keyClick(ed.picker.hex, Qt.Key_Return)
        self.assertEqual(self.lights.effects[39].extra[3], (1, 163, 223))
        self.assertNotEqual(self.lights.effects[39], self.lights.effects[56])
        ed.pick_mode(11)
        self.assertEqual(self.lights.effects[39].extra[3], (1, 163, 223))
        ed.copy()
        ed.select({63})
        ed.paste()
        self.assertEqual(self.lights.effects[63], self.lights.effects[39])
        ed.pick_scheme(2)
        self.assertEqual(self.lights.effects[63].additional, ())
        self.assertFalse(self.device.packets)

    def test_garland_runs_without_input_access_and_changes_live(self):
        self.lights.use_studio_profile(studio_profile(GARLAND))
        with (
            patch.object(usb.Controller, "stored_light", return_value=None),
            patch("s75.device.reactive.KeyPulses._open", side_effect=AssertionError),
        ):
            self.lights.apply.click()
            self.wait(lambda: len(self.device.packets) >= 20)
            previous = self.lights.player.scene
            self.presets.color_picker.bar.add.click()
            self.assertIsNot(self.lights.player.scene, previous)
            self.assertTrue(self.lights.running)
            self.lights.switch(1)
            self.assertIs(self.lights.player.scene, self.presets.scene)
            self.lights.switch(0)
            self.window.stop_mix.click()
            self.wait(lambda: self.window.worker is None)
        self.assertFalse(self.lights.running)
        self.assertIn(usb.command(0x20, count=5), self.device.packets)
        self.assertNotIn(usb.command(0x18), self.device.packets)

    def test_static_gradient_uses_full_range_before_hardware_brightness(self):
        self.lights.use_studio_profile(studio_profile(1, TRIO))
        self.assertFalse(self.presets.live)
        self.assertFalse(self.lights.animation.isActive())
        with (
            patch("s75.pages.lighting.confirm", return_value=True),
            patch.object(LightUpload, "static", wraps=LightUpload.static) as write,
            patch.object(LightUpload, "send", return_value={}),
        ):
            self.lights.apply.click()
            self.wait(lambda: self.window.worker is None)
            write.assert_called_once_with(gradient(TRIO), 4)
        self.assertIn(TRIO[0], gradient(TRIO).values())
        self.assertIn(TRIO[-1], gradient(TRIO).values())
