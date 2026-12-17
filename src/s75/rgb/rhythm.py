from colorsys import rgb_to_hsv
from dataclasses import dataclass
from math import pi, sin

from s75.i18n import tr
from s75.layout import RGB, ROWS, Frame
from s75.rgb.onboard import SPECTRUM, Onboard
from s75.rgb.palette import scaled
from s75.rgb.presets import preset_scene
from s75.rgb.profiles import read_profile, validate
from s75.rgb.render import BLACK
from s75.rgb.scene import Scene

GAPS = ((), (), (), (12,), (1, 12), (3, 4, 5, 7, 8))
CELLS = {
    key: (column, 5 - row)
    for row, keys in enumerate(ROWS)
    for (_, _, key), column in zip(
        keys, (c for c in range(15) if c not in GAPS[row]), strict=False
    )
}
COLUMNS = tuple(
    sorted((height, key) for key, (x, height) in CELLS.items() if x == column)
    for column in range(15)
)
COLORS: dict[int, RGB] = {
    0: BLACK,
    6: (255, 255, 255),
    7: (255, 0, 0),
    8: (255, 127, 0),
    9: (127, 127, 0),
    10: (0, 0, 255),
    11: (0, 255, 0),
}


def nearest(rgb: RGB) -> int:
    if not any(rgb):
        return 0
    hue, saturation, _ = rgb_to_hsv(*rgb)
    if saturation < 0.25:
        return 6

    def distance(number: int) -> float:
        delta = abs(hue - rgb_to_hsv(*COLORS[number])[0])
        return min(delta, 1 - delta)

    return min(range(7, 12), key=distance)


@dataclass(frozen=True, slots=True)
class Bars:
    front: int
    back: int
    heights: tuple[int, ...]

    def preview(self) -> Frame:
        return {
            key: COLORS[self.front if height < self.heights[x] else self.back]
            for key, (x, height) in CELLS.items()
        }


def best_height(column, frame: Frame, foreground: RGB, background: RGB) -> int:
    fr, fg, fb = foreground
    br, bg, bb = background
    dr, dg, db = fr - br, fg - bg, fb - bb
    threshold = fr * fr + fg * fg + fb * fb - br * br - bg * bg - bb * bb
    score = best = result = 0
    for height, key in column:
        r, g, b = frame[key]
        score += 2 * (r * dr + g * dg + b * db) - threshold
        if score > best:
            result = height + 1
            best = score
    return result


class Motion:
    def __init__(self, profile: dict, *, wave: bool = False):
        self.wave = wave
        source = Onboard.from_profile(profile)
        scene: Scene | None
        if profile.get("kind") == "rgb":
            scene = Scene(*read_profile(profile))
        else:
            scene = preset_scene(validate(profile))
        if not scene or not scene.groups or scene.triggers or not source.brightness:
            raise ValueError(tr("Choose an animation that runs without key presses."))
        self.scene = scene
        stops = source.palette if not source.rainbow else SPECTRUM
        choices = tuple(dict.fromkeys(nearest(color) for color in stops))
        self.inks = tuple(c for c in choices if c)
        if not self.inks:
            raise ValueError(tr("All keys are dark. Adjust brightness or colors."))
        self.period = 6 - source.speed * 0.6
        self.brightness = source.brightness

    def radio_frame(self, seconds: float) -> Bars:
        inks = self.inks
        pos = int(seconds / self.period) % len(inks) if len(inks) > 2 else 0
        front = inks[pos]
        back = inks[(pos + 1) % len(inks)] if len(inks) > 1 else 0
        if self.wave:
            phase = seconds * pi / (19 * 0.065) * (4.2 / self.period)
            levels = tuple(round(3 + 3 * sin(0.61 * x - phase)) for x in range(15))
            return Bars(back, front, levels) if back else Bars(front, 0, levels)
        frame = self.scene.frame(seconds)
        fg = scaled(COLORS[front], brightness=self.brightness)
        bg = scaled(COLORS[back], brightness=self.brightness)
        heights = tuple(best_height(column, frame, fg, bg) for column in COLUMNS)
        return Bars(front, back, heights)
