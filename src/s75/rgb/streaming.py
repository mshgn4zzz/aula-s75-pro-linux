import time

import hidraw as hid

from s75.device import gauge, radio, usb
from s75.i18n import tr
from s75.rgb.rhythm import Motion


class Wired:
    interval = 0.050

    def __init__(self, port: usb.Controller, motion: Motion | None, row: str):
        self.port = port
        self.motion = motion
        self.row = row
        self.changed = False
        self.refresh = 0.0

    def __enter__(self):
        self.before = self.port.colors()
        self.port.compact_frames(True)
        return self

    def __exit__(self, kind, value, traceback):
        self.port.compact_frames(False)
        if self.changed and kind is None and not self.port.live(self.before):
            raise usb.UsbError(
                tr(
                    "Colors couldn’t be restored immediately. The keyboard will end playback itself."
                )
            )

    def show(self, seconds: float, pressed: bool) -> None:
        if pressed:
            if time.monotonic() >= self.refresh:
                self.level = gauge.usb_estimate(self.port.battery())
                self.refresh = time.monotonic() + 30
            frame = gauge.digits(self.level, self.row)
        elif self.motion:
            frame = self.motion.scene.frame(seconds)
        else:
            return
        if not self.port.live(frame):
            self.port.compact_frames(False)
            time.sleep(0.055)
            if not self.port.live(frame):
                raise usb.UsbError(tr("Unstable connection. Playback stopped."))
        self.changed = True


class Wireless:
    interval = 0.065

    def __init__(self, port: hid.device, level: int, motion: Motion | None, row: str):
        self.port = port
        self.level = level
        self.motion = motion
        self.row = row
        self.refresh = time.monotonic() + 30

    def show(self, seconds: float, pressed: bool) -> None:
        if pressed:
            if time.monotonic() >= self.refresh:
                self.level = radio.charge(self.port)
                self.refresh = time.monotonic() + 30
            data = gauge.radio_gauge(self.level, self.row)
        elif self.motion:
            bars = self.motion.radio_frame(seconds)
            data = radio.music_packet(
                bars.front, bars.back, bars.heights, self.motion.brightness * 20
            )
        else:
            return
        radio.exchange(self.port, data)
