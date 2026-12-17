import time

from s75.device.reactive import KeyPulses


class MixPlayer:
    INTERVAL = 0.050
    PREVIEW_FRAMES = 52

    def __init__(self, scene, started):
        self.scene = scene
        self.started = started
        self.last = None

    def play(self, controller, stop, progress, *, continuous):
        pulses = KeyPulses()

        def frames():
            active = None
            last_sent = -float("inf")
            while not stop.is_set():
                scene = self.scene
                if scene is not active:
                    pulses.configure(scene.triggers)
                    active = scene
                t = time.monotonic() - self.started
                frame = scene.frame(t, pulses.poll(t) if scene.triggers else None)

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
            return controller.preview(
                frames(),
                stop,
                progress,
                total=None if continuous else self.PREVIEW_FRAMES,
                interval=self.INTERVAL,
            )
        finally:
            pulses.close()
