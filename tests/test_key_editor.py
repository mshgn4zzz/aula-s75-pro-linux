import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu

from s75 import app
from s75.geometry import RECTS
from s75.layout import KEYS
from tests.support import FakeDevice, sample


class KeyEdits(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or app.create_app()

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.device = FakeDevice()
        for p in (
            patch("s75.pages.lighting.DATA", Path(folder.name)),
            patch("s75.app.find_port", return_value=b"/dev/virtual"),
            patch("s75.device.usb.open_port", return_value=self.device),
            patch("s75.device.usb.hid.enumerate", return_value=[]),
        ):
            p.start()
            self.addCleanup(p.stop)
        self.window = app.Window()
        self.addCleanup(self.window.close)
        self.window.show()
        self.lights = self.window.lights
        self.lights.zones.button(1).click()
        self.app.processEvents()
        self.editor = self.lights.editor

    def click(self, i, mods=Qt.NoModifier):
        board = self.lights.board
        pos = (board.origin + RECTS[i].center() * board.scale).toPoint()
        QTest.mouseClick(board, Qt.LeftButton, mods, pos)
        self.app.processEvents()

    def enter_color(self, s):
        field = self.editor.picker.hex
        field.setFocus()
        field.selectAll()
        QTest.keyClicks(field, s)
        QTest.keyClick(field, Qt.Key_Return)
        self.app.processEvents()

    def test_select_then_edit_switch_and_return(self):
        editor, lights = self.editor, self.lights
        self.assertFalse(editor.selection)
        self.assertTrue(editor.welcome.isVisible())
        self.click(39)
        self.assertEqual(editor.selection, {39})
        self.assertEqual(lights.board.selection, {39})
        self.assertIn("W", editor.badge.text())
        self.assertEqual(set(editor.gallery.buttons), set(range(20)))
        self.assertTrue(all(b.isVisible() for b in editor.gallery.buttons.values()))
        self.assertTrue(editor.gallery.buttons[0].isChecked())
        self.assertFalse(
            lights.history or lights.colors or lights.effects or self.device.packets
        )
        QTest.mouseClick(editor.gallery.buttons[1], Qt.LeftButton)
        self.enter_color("#A3B4C5")
        self.assertEqual(lights.colors, {39: (163, 180, 197)})
        self.assertFalse(lights.effects)
        self.click(56)
        self.assertTrue(editor.gallery.buttons[0].isChecked())
        QTest.mouseClick(editor.gallery.buttons[16], Qt.LeftButton)
        self.enter_color("1248DE")
        self.assertEqual(lights.effects[56].mode, 16)
        self.assertEqual(lights.colors[56], (18, 72, 222))
        self.assertFalse(lights.effects[56].rainbow)
        state = lights.profile()
        for i in [39, 39, 57, 57, 56]:
            self.click(i)
            self.assertEqual(lights.profile(), state)
        self.assertTrue(editor.gallery.buttons[16].isChecked())
        self.assertEqual(editor.picker.hex.text(), "#1248DE")
        self.click(39)
        self.assertEqual(editor.picker.hex.text(), "#A3B4C5")
        self.assertFalse(editor.speed.isVisible())
        self.assertFalse(self.device.packets)

    def test_color_choice_never_replaces_any_effect_with_a_solid(self):
        editor, lights = self.editor, self.lights
        self.click(56)
        for mode in range(2, 20):
            with self.subTest(mode=mode):
                editor.gallery.buttons[mode].click()
                editor.color_modes[2].click()
                self.assertTrue(lights.effects[56].rainbow)
                self.enter_color("#FF0000")
                self.assertEqual(lights.effects[56].mode, mode)
                self.assertTrue(editor.gallery.buttons[mode].isChecked())
                self.assertFalse(lights.effects[56].rainbow)
                frames = {lights.scene.frame(k / 20, {56: 0.0})[56] for k in range(100)}
                self.assertTrue(all(g == b == 0 for r, g, b in frames))
                self.assertGreater(len(frames), 3)
                editor.color_modes[1].click()
                self.enter_color("#0000FF")
                self.assertEqual(lights.colors[56], (255, 0, 0))
                self.assertEqual(lights.effects[56].secondary, (0, 0, 255))
                frames = {lights.scene.frame(k / 20, {56: 0.0})[56] for k in range(120)}
                self.assertTrue(any(r > 0 for r, g, b in frames), mode)
                self.assertTrue(any(b > 0 for r, g, b in frames), mode)
                self.assertTrue(all(g == 0 for r, g, b in frames))
                editor.picker.bar.items[0].click()
                editor.set_color("#112233")
                self.assertEqual(lights.colors[56], (17, 34, 51))
                self.assertEqual(lights.effects[56].secondary, (0, 0, 255))
                editor.color_modes[0].click()
                self.assertIsNone(lights.effects[56].secondary)
                self.assertFalse(lights.effects[56].rainbow)
        self.assertFalse(self.device.packets)

    def test_custom_automatic_modes_and_two_colors_survive_restart(self):
        lights, editor = self.lights, self.editor
        lights.load(sample())
        self.click(56)
        editor.set_color("#E05522")
        self.click(39)
        editor.gallery.buttons[8].click()
        editor.color_modes[1].click()
        self.enter_color("#1A9700")
        self.assertEqual(lights.profile()["schema"], 3)
        p = json.loads(json.dumps(lights.profile()))
        lights.save_draft()
        second = app.Window()
        self.addCleanup(second.close)
        second.lights.switch(1)
        self.assertEqual(json.loads(json.dumps(second.lights.profile())), p)
        self.assertFalse(second.lights.effects[56].rainbow)
        self.assertEqual(second.lights.frame(2.71), lights.frame(2.71))
        for bad in (
            [1, 2, 256],
            [True, 2, 3],
            [0, 1.0, 2],
            [-1, 0, 1],
            None,
            "#ff00ff",
        ):
            edited = json.loads(json.dumps(p))
            edited["effects"]["39"]["secondary"] = bad
            with self.assertRaises(ValueError):
                lights.load(edited)
            self.assertEqual(json.loads(json.dumps(lights.profile())), p)
        old = sample()
        old["effects"]["56"]["rainbow"] = False
        lights.load(old)
        self.assertTrue(lights.effects[56].rainbow)

    def test_group_only_changes_the_properties_requested(self):
        lights, editor = self.lights, self.editor
        lights.load(sample())
        state = lights.profile()
        editor.groups["WASD"].click()
        self.assertEqual(editor.selection, {39, 56, 57, 58})
        self.assertFalse(any(b.isChecked() for b in editor.gallery.buttons.values()))
        self.assertEqual(lights.profile(), state)
        editor.set_color("#9BCDEF")
        self.assertEqual({lights.colors[i] for i in editor.selection}, {(155, 205, 239)})
        self.assertEqual(
            {k: v.mode for k, v in lights.effects.items()}, {56: 6, 57: 16, 58: 2, 59: 3}
        )
        self.assertEqual(lights.effects[57].direction, 1)
        self.assertEqual(lights.effects[57].speed, 4)
        lights.undo()
        self.assertEqual(lights.profile(), state)
        editor.gallery.buttons[10].click()
        self.assertEqual({lights.effects[i].direction for i in editor.selection}, {2})
        editor.directions[3].click()
        self.assertEqual({lights.effects[i].direction for i in editor.selection}, {3})
        self.assertEqual(lights.effects[59].mode, 3)
        self.click(59, Qt.ControlModifier)
        self.assertEqual(editor.selection, {39, 56, 57, 58, 59})
        self.click(96)
        self.assertFalse(editor.gallery.buttons[2].isEnabled())
        self.assertTrue(editor.gallery.buttons[6].isEnabled())
        editor.gallery.buttons[6].click()
        editor.groups["Все"].click()
        editor.gallery.buttons[2].click()
        self.assertEqual(len(lights.scene.triggers), 79)
        self.assertEqual(lights.effects[96].mode, 6)
        self.assertEqual(editor.selection, set(KEYS) - {96})
        self.assertTrue(editor.gallery.buttons[2].isChecked())
        self.assertTrue(editor.speed.isVisible())
        editor.speed.setValue(5)
        self.assertEqual({lights.effects[i].speed for i in editor.selection}, {5})
        self.assertEqual(lights.effects[96].speed, 3)

    def test_failed_or_repeated_edits_keep_history_and_other_keys(self):
        self.click(39)
        self.enter_color("12BE34")
        editor, lights = self.editor, self.lights
        self.assertEqual(lights.colors, {39: (18, 190, 52)})
        self.assertFalse(lights.effects)
        editor.set_color("#12BE34")
        editor.gallery.buttons[1].click()
        self.enter_color("ZZZ")
        self.assertEqual(editor.picker.hex.text(), "#12BE34")
        self.assertEqual(len(lights.history), 1)
        lights.undo()
        self.assertFalse(lights.colors)
        self.click(56)
        self.click(39)
        lights.redo()
        self.assertTrue(editor.gallery.buttons[1].isChecked())
        self.assertEqual(lights.colors, {39: (18, 190, 52)})
        self.assertFalse(self.device.packets)

    def test_group_selection_does_not_leak_into_presets_or_mapping(self):
        editor, lights = self.editor, self.lights
        editor.groups["Стрелки"].click()
        self.assertEqual(editor.selection, {99, 100, 101, 102})
        editor.gallery.buttons[2].click()
        self.assertEqual(set(lights.effects), editor.selection)
        lights.switch(0)
        self.assertFalse(lights.board.selection)
        lights.switch(1)
        self.assertEqual(lights.board.selection, editor.selection)
        self.window.switch(1)
        self.app.processEvents()
        b = self.window.mapping.board
        pos = (b.origin + RECTS[57].center() * b.scale).toPoint()
        QTest.mouseClick(b, Qt.LeftButton, Qt.NoModifier, pos)
        self.assertEqual(self.window.mapping.current, 57)
        self.assertEqual(set(lights.effects), {99, 100, 101, 102})
        self.assertEqual(len(KEYS), 80)

    def test_hex_clicking_second_then_first_and_swatches(self):
        lights, editor = self.lights, self.editor
        self.click(38)
        QTest.mouseClick(editor.gallery.buttons[16], Qt.LeftButton)
        self.assertTrue(editor.color_modes[2].isChecked())
        QTest.mouseClick(editor.picker.swatches[0], Qt.LeftButton)
        self.assertTrue(editor.color_modes[0].isChecked())
        self.assertEqual(lights.colors[38], (255, 78, 103))
        QTest.mouseClick(editor.color_modes[1], Qt.LeftButton)
        self.app.processEvents()
        picker = editor.picker
        first, second = picker.bar.items[:2]
        self.assertTrue(first.isVisible() and second.isVisible())
        self.assertEqual(editor.target, 1)
        self.enter_color("#FFFFFF")
        self.assertEqual(lights.effects[38].secondary, (255, 255, 255))
        QTest.mouseClick(first, Qt.LeftButton)
        self.assertEqual(editor.target, 0)
        QTest.mouseClick(picker.hex, Qt.LeftButton)
        picker.hex.selectAll()
        QTest.keyClicks(picker.hex, "0BA5FF")
        QTest.mouseClick(second, Qt.LeftButton)
        self.assertEqual(editor.target, 1)
        self.assertEqual(lights.colors[38], (11, 165, 255))
        self.assertEqual(lights.effects[38].secondary, (255, 255, 255))
        self.enter_color("37E3DF")
        self.assertEqual(lights.colors[38], (11, 165, 255))
        self.assertEqual(lights.effects[38].secondary, (55, 227, 223))
        with patch(
            "s75.widgets.picker.QColorDialog.getColor", return_value=QColor("#145FD7")
        ):
            QTest.mouseClick(picker.edit, Qt.LeftButton)
        self.assertEqual(lights.colors[38], (11, 165, 255))
        self.assertEqual(lights.effects[38].secondary, (20, 95, 215))
        self.click(39)
        self.click(38)
        self.assertEqual(editor.target, 0)
        self.assertEqual(picker.hex.text(), "#0BA5FF")
        QTest.mouseClick(second, Qt.LeftButton)
        self.assertEqual(editor.target, 1)
        self.assertEqual(picker.hex.text(), "#145FD7")
        self.assertTrue(second.isChecked())
        self.assertFalse(first.isChecked())
        self.assertFalse(self.device.packets)

    def test_sliders_undo_a_drag_in_one_step(self):
        lights, editor = self.lights, self.editor
        self.click(39)
        editor.gallery.buttons[11].click()
        self.app.processEvents()
        for slider in [editor.picker.hue, editor.speed, lights.paint_bright.slider]:
            with self.subTest(slider=slider.accessibleName()):
                before = lights.profile()
                count = len(lights.history)

                def at(v, slider=slider):
                    return QPoint(round((slider.width() - 16) * v) + 8, slider.height() // 2)

                QTest.mousePress(slider, Qt.LeftButton, Qt.NoModifier, at(0.9))
                for v in (0.7, 0.6, 0.4, 0.2):
                    QTest.mouseMove(slider, at(v))
                QTest.mouseRelease(slider, Qt.LeftButton, Qt.NoModifier, at(0.2))
                self.assertEqual(count + 1, len(lights.history))
                after = lights.profile()
                self.assertNotEqual(before, after)
                self.assertFalse(lights._slider_edit)
                editor.back.click()
                self.assertEqual(lights.profile(), before)
                editor.forward.click()
                self.assertEqual(lights.profile(), after)
                editor.back.click()
        self.assertEqual(editor.speed.value(), 3)
        self.assertEqual(lights.paint_bright.slider.value(), 5)

    def test_hex_click_to_replace_focus_loss_commits_to_original_key(self):
        lights, editor = self.lights, self.editor
        self.click(39)
        editor.gallery.buttons[1].click()
        self.app.processEvents()
        QTest.mouseClick(editor.picker.hex, Qt.LeftButton)
        self.assertTrue(editor.picker.hex.hasSelectedText())
        QTest.keyClicks(editor.picker.hex, "#F12D36")
        self.click(57)
        self.assertEqual(lights.colors, {39: (241, 45, 54)})
        self.assertEqual(editor.selection, {57})
        self.assertFalse(lights.effects)
        self.assertEqual(editor.picker.hex.text(), "")

    def test_reactive_preview_pauses_when_idle_and_wakes_on_selection(self):
        lights, editor = self.lights, self.editor
        self.click(39)
        editor.gallery.buttons[2].click()
        self.assertTrue(lights.animation.isActive())
        self.assertNotEqual(lights.board.colors[39], (0, 0, 0))
        lights.touches[39] -= 4
        lights.render_preview()
        self.assertEqual(lights.board.colors[39], (0, 0, 0))
        self.assertFalse(lights.animation.isActive())
        self.click(39)
        self.assertTrue(lights.animation.isActive())
        self.assertNotEqual(lights.board.colors[39], (0, 0, 0))
        self.assertFalse(self.device.packets)

    def test_key_shortcuts_copy_paste_delete_select_all_and_escape(self):
        lights, editor = self.lights, self.editor
        self.click(39)
        editor.gallery.buttons[10].click()
        editor.color_modes[1].click()
        editor.set_color("#0261F0")

        def key(code, mod=Qt.NoModifier):
            QTest.keyClick(self.app.focusWidget() or lights, code, mod)
            self.app.processEvents()

        key(Qt.Key_C, Qt.ControlModifier)
        self.click(58)
        key(Qt.Key_V, Qt.ControlModifier)
        self.assertIn(58, lights.effects)
        self.assertEqual(lights.effects[58], lights.effects[39])
        key(Qt.Key_Delete)
        self.assertNotIn(58, lights.colors)
        key(Qt.Key_Z, Qt.ControlModifier)
        self.assertEqual(lights.effects[58], lights.effects[39])
        key(Qt.Key_A, Qt.ControlModifier)
        self.assertEqual(editor.selection, set(KEYS))
        key(Qt.Key_Escape)
        self.assertFalse(editor.selection)
        self.assertEqual(set(lights.effects), {39, 58})
        self.assertTrue(editor.welcome.isVisible())
        editor.intro_action.click()
        self.assertEqual(editor.selection, {39, 58})
        self.assertFalse(self.device.packets)

    def test_first_click_remains_in_place_and_controls_are_not_obscured(self):
        lights, editor = self.lights, self.editor
        for width, height in (
            (850, 600),
            (960, 680),
            (1010, 658),
            (1120, 790),
            (1550, 900),
        ):
            with self.subTest(size=(width, height)):
                self.window.resize(width, height)
                editor.select(())
                self.window.message("")
                self.app.processEvents()
                rect = lights.board.geometry()
                self.click(39)
                self.assertEqual(lights.board.geometry(), rect)
                self.assertEqual(editor.selection, {39})
                editor.gallery.buttons[16].click()
                editor.color_modes[1].click()
                self.window.message("Проверка расположения элементов")
                for _ in range(3):
                    self.app.processEvents()
                self.assertGreaterEqual(
                    editor.settings.height(), editor.settings.minimumSizeHint().height()
                )
                self.assertLess(
                    lights.board.geometry().bottom(), lights.tools.geometry().top()
                )
                self.assertLess(
                    lights.tools.geometry().bottom(), lights.apply.geometry().top()
                )
                self.assertLess(lights.apply.geometry().bottom(), lights.height())
                self.assertLessEqual(
                    lights.hint.heightForWidth(lights.hint.width()), lights.hint.height()
                )
                for b in [
                    *editor.picker.bar.items[:2],
                    editor.picker.bar.add,
                    editor.picker.hex,
                    editor.picker.sample,
                    *editor.gallery.buttons.values(),
                    editor.picker.edit,
                    editor.speed,
                    editor.picker.hue,
                    *editor.color_modes,
                    *editor.directions[:2],
                ]:
                    pt = b.mapTo(self.window, b.rect().center())
                    self.assertTrue(b.isVisible() and b.isEnabled())
                    self.assertIs(
                        self.window.childAt(pt), b, (b.objectName(), b.toolTip(), pt)
                    )
                field = editor.picker.hex
                self.assertLess(
                    editor.picker.sample.geometry().right(), field.geometry().left()
                )
                self.assertGreaterEqual(
                    field.width(), field.fontMetrics().horizontalAdvance(field.text()) + 4
                )
                first, second = editor.picker.bar.items[:2]
                self.assertLess(first.geometry().right(), second.geometry().left())
                self.assertGreaterEqual(editor.intro_action.height(), 26)
                self.window.message("")

    def test_fast_drag_and_keyboard_activation_are_non_destructive(self):
        lights, editor = self.lights, self.editor
        lights.load(sample())
        before = lights.profile()
        board = lights.board

        def pos(i):
            return (board.origin + RECTS[i].center() * board.scale).toPoint()

        QTest.mousePress(board, Qt.LeftButton, Qt.NoModifier, pos(56))
        QTest.mouseMove(board, pos(61))
        QTest.mouseRelease(board, Qt.LeftButton, Qt.NoModifier, pos(61))
        self.assertEqual(editor.selection, set(range(56, 62)))
        self.assertEqual(lights.profile(), before)
        QTest.mousePress(board, Qt.LeftButton, Qt.ControlModifier, pos(57))
        QTest.mouseMove(board, pos(59))
        QTest.mouseRelease(board, Qt.LeftButton, Qt.ControlModifier, pos(59))
        self.assertEqual(editor.selection, {56, 60, 61})
        self.click(57)
        QTest.keyClick(board, Qt.Key_Right)
        QTest.keyClick(board, Qt.Key_Return)
        self.assertEqual(editor.selection, {58})
        self.assertTrue(editor.gallery.buttons[2].isChecked())
        self.assertIn(58, lights.touches)
        self.assertEqual(lights.profile(), before)
        self.assertFalse(self.device.packets)

    def test_right_click_inspects_a_group_without_erasing_and_can_select_peers(self):
        lights, editor = self.lights, self.editor
        lights.mix_example()
        before = lights.profile()
        seen = []

        class PickPeers(QMenu):
            def exec(self, pos):
                actions = {action.text(): action for action in self.actions()}
                seen.extend(actions)
                actions["Выделить все с тем же режимом"].trigger()

        board = lights.board
        pos = (board.origin + RECTS[2].center() * board.scale).toPoint()
        with patch("s75.pages.inspector.QMenu", PickPeers):
            QTest.mouseClick(board, Qt.RightButton, Qt.NoModifier, pos)
        self.assertIn("Копировать настройки", seen)
        self.assertEqual(editor.selection, set(range(2, 14)))
        self.assertEqual(lights.profile(), before)
        self.assertTrue(editor.groups["F1–F12"].isChecked())
        self.assertFalse(self.device.packets)

    def test_black_snapshot_does_not_hide_a_new_effect(self):
        lights, editor = self.lights, self.editor
        lights.load(
            {"schema": 1, "kind": "rgb", "colors": {"39": [0, 0, 0]}, "brightness": 5}
        )
        self.click(39)
        self.assertEqual(lights.colors[39], (0, 0, 0))
        editor.gallery.buttons[7].click()
        self.assertGreater(max(lights.frame(1)[39]), 0)
        lights.undo()
        self.assertEqual(lights.colors[39], (0, 0, 0))
        self.assertFalse(lights.effects or self.device.packets)


if __name__ == "__main__":
    unittest.main()
