import time

from s75 import background
from s75.device import gauge
from s75.device.reactive import KeyPulses
from s75.device.trigger import BatteryTrigger


class MixPlayer:
    INTERVAL = 0.050
    PREVIEW_FRAMES = 52

    def __init__(self, scene, started):
        self.scene = scene
        self.started = started
        self.last = None

    def play(self, controller, stop, progress, *, continuous):
        pulses = KeyPulses()
        meter = BatteryTrigger()
        options = background.load() if continuous else background.Options()

        def frames():
            active = None
            last_sent = -float("inf")
            refresh = 0.0
            level = 0
            while not stop.is_set():
                scene = self.scene
                if scene is not active:
                    pulses.configure(scene.triggers)
                    active = scene
                t = time.monotonic() - self.started
                hits = pulses.poll(t) if scene.triggers else None
                if options.shortcut and meter.poll():
                    if time.monotonic() >= refresh:
                        level = gauge.usb_estimate(controller.battery())
                        refresh = time.monotonic() + 30
                    frame = gauge.digits(level, options.row)
                else:
                    frame = scene.frame(t, hits)

                if (
                    continuous
                    and not scene.groups
                    and t - last_sent < 1
                    and frame == self.last
                ):
                    stop.wait(0.012 if scene.triggers else 0.04)
                    continue
                self.last = frame
                last_sent = t
                yield self.last

        try:
            if options.shortcut:
                meter.open(None)
            return controller.preview(
                frames(),
                stop,
                progress,
                total=None if continuous else self.PREVIEW_FRAMES,
                interval=self.INTERVAL,
            )
        finally:
            meter.close()
            pulses.close()
