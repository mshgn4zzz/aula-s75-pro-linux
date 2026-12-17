import argparse
import os
import tempfile
import time
from pathlib import Path
from unittest.mock import patch


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def verify(seconds: int) -> None:
    from PySide6.QtCore import QEventLoop

    from s75 import app
    from s75.device import usb
    from s75.layout import FN, KEYS
    from s75.pages import lighting
    from s75.rgb import player
    from s75.rgb.palette import GARLAND, GARLAND_COLORS, MAX_COLORS
    from s75.rgb.presets import studio_profile
    from s75.rgb.profiles import rgb_profile
    from s75.rgb.scene import KeyEffect
    from s75.storage import DATA

    check(DATA.parent == Path(os.environ["XDG_CONFIG_HOME"]), "Test configuration escaped")
    allowed = {
        usb.command(0x12, count=1),
        usb.command(0xF5, count=9),
        usb.command(0xF6),
        usb.command(0x20, count=5),
        usb.command(0x20, count=8),
        usb.command(2),
    }
    gui = app.create_app()

    def until(ready, timeout):
        limit = time.monotonic() + timeout
        while not ready():
            check(time.monotonic() < limit, "Timed out waiting for the USB task")
            gui.processEvents(QEventLoop.AllEvents, 25)
            time.sleep(0.005)

    class Probe(usb.Controller):
        blocks = ()
        sent = 0
        missed = 0
        verified = 0
        restoring = False
        restored = False

        def send(self, data):
            if data not in allowed:
                check(self.blocks and data == self.blocks[0], "Blocked a non-preview report")
                self.blocks = self.blocks[1:]
            super().send(data)

        def write(self, *args, **kwargs):
            raise RuntimeError("Blocked a persistent write")

        def stored_light(self, *, allow_empty=False):
            result = super().stored_light(allow_empty=True)
            check(result is not None, "Could not verify the stored lighting block")
            return result if allow_empty else None

        def live(self, frame):
            raw = b"".join(bytes((key, *frame[key])) for key in KEYS)
            if not self._fast_frames:
                raw = raw.ljust(512, b"\0")
            self.blocks = [raw[i : i + 64] for i in range(0, len(raw), 64)]
            try:
                accepted = super().live(frame)
                if accepted:
                    check(not self.blocks, "Incomplete RGB upload")
            finally:
                self.blocks = ()
            if not accepted:
                self.missed += 1
                phase = "restoration" if self.restoring else "playback"
                ack = self._live_ack
                print(
                    f"Refusal during {phase} after {self.sent} accepted frames, "
                    f"command {ack[1]:02X}, status {ack[3]:02X}"
                )
                return False
            if self.restoring:
                check(self.colors() == frame, "Snapshot did not match after stop")
                self.restored = True
            else:
                self.sent += 1
                if self.sent % 11 == 1:
                    check(self.colors() == frame, "RGB readback did not match the live frame")
                    self.verified += 1
            return True

        def _restore_light(self, saved, snapshot):
            self.restoring = True
            return super()._restore_light(saved, snapshot)

    class SyntheticPresses:
        def configure(self, keys):
            self.keys = sorted(keys)

        def poll(self, now):
            return {key: now - (now + n * 0.13) % 1.4 for n, key in enumerate(self.keys)}

        def close(self):
            pass

    with Probe() as device:
        baseline = device.stored_light(allow_empty=True)
        a = device.colors()
        b = device.colors()
        check(len(a) == len(b) == len(KEYS), "Wrong key count")
        level = device.battery()
        print(f"USB connected, {len(a)} keys, battery bucket {usb.battery_text(level)}")
        print("Verified lighting block, initial motion", a != b)
    if not seconds:
        return

    with (
        patch.object(player, "KeyPulses", SyntheticPresses),
        patch.object(
            usb.Controller, "write", side_effect=RuntimeError("Persistent write blocked")
        ),
        patch.object(app, "Controller", Probe),
    ):
        window = app.Window()
        window.show()
        window.poll.stop()
        lights = window.lights
        gui.processEvents()
        check(window.connected, window.feedback.text())

        def finish():
            until(lambda: window.worker is None, 18)
            check(not window.feedback.property("error"), window.feedback.text())

        def preview(label: str, continuous: bool):
            probe = Probe()
            started = time.monotonic()
            with patch.object(lighting, "Controller", return_value=probe):
                (lights.apply if continuous else lights.test).click()
                check(window.worker is not None, f"{label} did not start")
                if continuous:
                    until(
                        lambda: (
                            window.worker is None or time.monotonic() - started > seconds / 2
                        ),
                        seconds + 2,
                    )
                    if window.worker and lights.zone == 1:
                        lights.editor.select({39, 56, 57, 58})
                        lights.editor.gallery.buttons[16].click()
                        lights.editor.set_color("#35aaff")
                        lights.editor.picker.bar.add.click()
                        check(lights.editor.count == 3, "Could not add a per-key color")
                        window.switch(4)
                    elif window.worker:
                        for _ in range(MAX_COLORS - 2):
                            lights.presets.color_picker.bar.add.click()
                        check(
                            len(lights.presets.color_picker.stops) == MAX_COLORS,
                            "Palette incomplete",
                        )
                        window.switch(4)
                    until(
                        lambda: window.worker is None or time.monotonic() - started > seconds,
                        seconds + 2,
                    )
                    lights.cancel_key.activated.emit()
                finish()
                window.switch(0)
            elapsed = time.monotonic() - started
            print(
                f"{label} in {elapsed:.2f} s, {probe.sent} frames, {probe.missed} misses, {probe.verified} full readbacks, restored {probe.restored}"
            )
            check(
                probe.restored and probe.verified > 0, "Restoration or readback not confirmed"
            )
            check(probe.sent > 0 and probe.missed == 0, "Unreliable frame delivery")

        try:
            window.charge.click()
            finish()
            check(window.charge.text() in usb.BATTERY_RANGES, "No battery reading in the app")
            preview("Preset", False)
            colors = dict.fromkeys(KEYS, GARLAND_COLORS[0])
            effects = {}
            for n, key in enumerate(KEYS):
                if key != FN:
                    mode = 2 + n % 18
                    effects[key] = KeyEffect(
                        mode, direction=2 if mode == 10 else 0, secondary=GARLAND_COLORS[1]
                    )
            lights.load(rgb_profile(colors, effects, 4))
            preview("Per-key preview", False)
            preview("All effects, live edit and stop", True)
            keys = set(KEYS) - {FN}
            colors = dict.fromkeys(keys, GARLAND_COLORS[0])
            effects = dict.fromkeys(keys, KeyEffect(2))
            effects[39] = KeyEffect(2, secondary=GARLAND_COLORS[1])
            lights.load(rgb_profile(colors, effects, 4))
            editor = lights.editor
            editor.groups["All"].click()
            check(editor.color_modes[1].isVisible(), "Palette not available with Fn selected")
            editor.color_modes[1].click()
            for _ in range(MAX_COLORS - 2):
                check(editor.picker.bar.add.isVisible(), "Add color control is hidden")
                editor.picker.bar.add.click()
            check(
                editor.selection == keys
                and FN not in lights.colors
                and all(
                    fx.mode == 2 and len(fx.additional) == 7 for fx in lights.effects.values()
                ),
                "Flash palette or Fn selection changed unexpectedly",
            )
            editor.groups["All"].click()
            check(
                editor.picker.bar.isVisible() and editor.count == MAX_COLORS,
                "Selecting all keys hid the eight-color palette",
            )
            preview("Flash, eight colors and synthetic presses", False)
            lights.use_studio_profile(studio_profile(GARLAND))
            check(lights.presets.live, "Garland must use volatile playback")
            preview("Garland, two to eight colors", True)
        finally:
            lights.stop_preview.set()
            until(lambda: window.worker is None, 18)
            window.close()
            gui.processEvents()

    time.sleep(5.8)
    with Probe() as device:
        check(device.stored_light(allow_empty=True) == baseline, "Stored profile changed")
        resumed = device.colors() != device.colors()
        if a != b:
            check(resumed, "Initial motion has not resumed")
    print("Stored profile unchanged, final motion", resumed)


def main():
    parser = argparse.ArgumentParser(
        description="Check one wired AULA S75 Pro. The default check only reads status and lighting."
    )
    parser.add_argument(
        "--preview",
        action="store_true",
        help="temporarily change the keys' LEDs and verify them by reading back RGB frames",
    )
    parser.add_argument(
        "--seconds", type=int, default=8, help="length of the live part in seconds, 3 to 180"
    )
    args = parser.parse_args()
    if not 3 <= args.seconds <= 180:
        parser.error("--seconds must be between 3 and 180")
    with tempfile.TemporaryDirectory() as temp:
        os.environ.update(
            QT_QPA_PLATFORM="offscreen", XDG_CONFIG_HOME=temp, S75_LANGUAGE="en"
        )
        from s75.background import foreground

        with foreground():
            verify(args.seconds if args.preview else 0)


if __name__ == "__main__":
    main()
