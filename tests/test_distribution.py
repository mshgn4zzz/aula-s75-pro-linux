import ast
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from string import Formatter
from unittest.mock import patch

from s75 import __version__, desktop
from s75.__main__ import main
from s75.device import usb
from s75.preferences import default_language, preferences


class Distribution(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def run_cli(self, *args, **env):
        return subprocess.run(
            [sys.executable, "-B", "-m", "s75", *args],
            env={
                **os.environ,
                "XDG_DATA_HOME": str(self.home),
                "XDG_CONFIG_HOME": str(self.home),
                **env,
            },
            capture_output=True,
            check=True,
            text=True,
            timeout=15,
        ).stdout

    def test_version_without_desktop_or_devices(self):
        self.assertEqual(
            self.run_cli("--version", DISPLAY="", WAYLAND_DISPLAY="").strip(),
            f"S75 Studio {__version__}",
        )
        self.assertEqual(list(self.home.iterdir()), [])

    def test_background_with_no_preferences_needs_neither_a_display_nor_input_access(self):
        state = self.home / "state"
        result = self.run_cli(
            "--background",
            DISPLAY="",
            WAYLAND_DISPLAY="",
            XDG_RUNTIME_DIR=str(self.home),
            XDG_STATE_HOME=str(state),
        )
        self.assertEqual(result, "")
        self.assertFalse((self.home / "autostart").exists())
        self.assertFalse((self.home / "aula-studio").exists())

    def test_shortcut_rule_covers_only_consumer_endpoints(self):
        rule = self.run_cli("--udev-rule", "shortcut")
        self.assertEqual(rule.count('TAG+="uaccess"'), 3)
        self.assertNotIn('"hidraw"', rule)
        self.assertNotIn('=="00"', rule)
        self.assertIn("SONiX AULA-S75Pro Consumer Control", rule)
        self.assertEqual(rule.count('ENV{ID_USB_INTERFACE_NUM}=="02"'), 2)
        self.assertNotIn("MODE=", rule)

    def test_wireless_only_diagnostics_do_not_ask_for_a_cable(self):
        out = io.StringIO()
        from s75.device.radio import Receiver

        receiver = Receiver(b"/dev/hidraw7", 0x05AC, 0x024F, 2, 1)
        with (
            patch("s75.device.radio.find_receiver", return_value=receiver),
            patch.object(usb, "find_port", side_effect=usb.UsbError("plug in USB")),
            redirect_stdout(out),
        ):
            self.assertEqual(main(["--diagnose"]), 0)
        self.assertNotIn("plug in USB", out.getvalue())
        self.assertIn("2.4 GHz  /dev/hidraw7", out.getvalue())

    def test_launcher_uses_the_installed_environment_and_packaged_icon(self):
        path = Path(self.run_cli("--install-launcher").strip())
        self.assertEqual(path, self.home / "applications/s75-studio.desktop")
        data = path.read_text()
        self.assertIn(f'Exec="{sys.executable}" -m s75', data)
        icon = Path(next(line[5:] for line in data.splitlines() if line.startswith("Icon=")))
        self.assertTrue(icon.is_file())
        if validate := shutil.which("desktop-file-validate"):
            subprocess.run([validate, path], check=True)
        self.assertEqual(self.run_cli("--install-launcher").strip(), str(path))
        self.assertEqual(data, path.read_text())

    def test_launcher_rejects_directives_in_paths(self):
        with self.assertRaises(ValueError):
            desktop.launcher(Path("/opt/bin/python\nExec=bad"), Path("/icon"))
        with self.assertRaises(ValueError):
            desktop.launcher(Path("python"), Path("/icon"))
        data = desktop.launcher(
            Path('/opt/Some Space/50% $name "here"/python'), Path("/icon")
        )
        self.assertIn("50%%", data)
        self.assertIn(r'\\$name \\"here\\"', data)

    def test_udev_rules_are_separate_and_limited(self):
        usb_rule = self.run_cli("--udev-rule", "usb")
        self.assertIn('ATTRS{bInterfaceNumber}=="02|03"', usb_rule)
        self.assertNotIn('"input"', usb_rule)
        reactive = self.run_cli("--udev-rule", "reactive")
        self.assertIn("SONiX AULA-S75Pro", reactive)
        for text in (usb_rule, reactive):
            self.assertIn('=="0c45"', text)
            self.assertIn('=="800a"', text)
            self.assertNotIn("MODE=", text)
            self.assertIn('TAG+="uaccess"', text)
        self.assertEqual(list(self.home.iterdir()), [])

    def test_receiver_access_only_applies_to_the_configuration_interface(self):
        output = subprocess.run(
            [sys.executable, "-B", "-m", "s75", "--udev-rule", "radio"],
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(output.returncode, 0, output.stderr)
        rule = output.stdout
        self.assertIn('ATTRS{idVendor}=="05ac"', rule)
        self.assertIn('ATTRS{idProduct}=="024f"', rule)
        self.assertIn('ATTRS{product}=="2.4G Dongle"', rule)
        lines = [line for line in rule.splitlines() if "TAG+=" in line]
        self.assertEqual(len(lines), 1)
        self.assertIn('ATTRS{bInterfaceNumber}=="03"', lines[0])
        self.assertIn('SUBSYSTEM=="hidraw"', lines[0])
        self.assertIn('TAG+="uaccess"', lines[0])
        self.assertNotIn("MODE=", rule)

    def test_receiver_setup_dry_run_never_requires_privileges(self):
        helper = Path(__file__).resolve().parents[1] / "scripts" / "enable-radio.sh"
        result = subprocess.run(
            ["bash", str(helper), "--dry-run"],
            cwd=self.home,
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("70-aula-s75pro-radio.rules", result.stdout)
        self.assertFalse(list(self.home.iterdir()))

    def test_diagnostics_do_not_open_or_claim_the_keyboard(self):
        out = io.StringIO()
        with (
            patch("s75.device.radio.find_receiver", return_value=None),
            patch.object(
                usb, "find_port", side_effect=[b"/dev/mock", usb.UsbError("missing")]
            ) as find,
            patch.object(usb, "open_port") as open_port,
            redirect_stdout(out),
        ):
            self.assertEqual(main(["--diagnose"]), 1)
            self.assertEqual([call.args for call in find.call_args_list], [(3,), (2,)])
            open_port.assert_not_called()
        self.assertIn("missing", out.getvalue())

    def test_language_and_theme_preference_fallbacks(self):
        for value in (None, [{}], {"language": [], "theme": {}}, "oops"):
            path = self.home / "preferences.json"
            path.write_text(json.dumps(value))
            self.assertEqual(preferences(path), {})
        with patch.dict(os.environ, {"LANG": "ru_RU.UTF-8"}, clear=True):
            self.assertEqual(default_language(), "ru")
            os.environ["S75_LANGUAGE"] = "en"
            self.assertEqual(default_language(), "en")

    def test_all_messages_are_translated_with_matching_fields(self):
        messages = set()
        for file in desktop.ROOT.rglob("*.py"):
            tree = ast.parse(file.read_bytes())
            for call in ast.walk(tree):
                if not isinstance(call, ast.Call) or getattr(call.func, "id", None) != "tr":
                    continue
                template = ast.literal_eval(call.args[0])
                messages.add(template)
                expected = {key for _, key, *_ in Formatter().parse(template) if key}
                self.assertEqual(expected, {kw.arg for kw in call.keywords}, template)
        catalog = json.loads((desktop.ROOT / "assets/ru.json").read_bytes())
        self.assertEqual(messages, set(catalog))
        for key, translation in catalog.items():
            en = sorted((k, f) for _, k, f, _ in Formatter().parse(key) if k)
            ru = sorted((k, f) for _, k, f, _ in Formatter().parse(translation) if k)
            self.assertEqual(en, ru, key)

    def test_english_and_russian_gui_load_from_the_selected_installation(self):
        code = """
from unittest.mock import patch
from s75 import app
from s75.device import usb
from s75.rgb.palette import GARLAND
qt = app.create_app()
with patch.object(app, "find_port", side_effect=usb.UsbError("offline")), patch.object(app.radio, "find_receiver", return_value=None), patch.object(usb, "open_port", side_effect=AssertionError):
    window = app.Window()
    window.resize(850, 600)
    window.show()
    window.lights.presets.mode.setData(GARLAND)
    for index in range(5):
        window.switch(index)
        qt.processEvents()
    print(window.nav.button(0).text(), window.lights.presets.mode.currentText())
    window.close()
"""
        for language, words in (
            ("en", "Lighting Garland"),
            ("ru", "Подсветка Гирлянда"),
        ):
            result = subprocess.run(
                [sys.executable, "-B", "-c", code],
                env={
                    **os.environ,
                    "S75_LANGUAGE": language,
                    "XDG_CONFIG_HOME": str(self.home),
                    "QT_QPA_PLATFORM": "offscreen",
                },
                check=True,
                capture_output=True,
                text=True,
                timeout=15,
            )
            self.assertEqual(result.stdout.strip(), words)
