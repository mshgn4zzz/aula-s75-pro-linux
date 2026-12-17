from math import atan2, cos, hypot, pi, sin

from PySide6.QtGui import QColor

from s75.geometry import RECTS, H, W
from s75.rgb.palette import blend, sample

BLACK = (0, 0, 0)
COORDINATES = {i: (rect.center().x() / W, rect.center().y() / H) for i, rect in RECTS.items()}
RADII = {i: hypot(x - 0.5, (y - 0.5) * 0.5) for i, (x, y) in COORDINATES.items()}
ANGLES = {i: atan2(y - 0.5, x - 0.5) / (2 * pi) for i, (x, y) in COORDINATES.items()}


def effect(
    mode,
    rgb,
    rainbow,
    bright,
    speed,
    direction,
    seconds,
    indices=None,
    secondary=None,
    extra=(),
):
    keys = COORDINATES if indices is None else indices
    if mode == 0 or not bright:
        return dict.fromkeys(keys, BLACK)
    if mode == 1 and not rainbow:
        return dict.fromkeys(keys, tuple(round(value * bright / 5) for value in rgb))
    t = seconds * (0.17 + speed * 0.13)
    if direction in (0, 2):
        t = -t
    stops = (rgb, secondary, *extra) if extra else ()
    result = {}
    for i in keys:
        x, y = COORDINATES[i]
        d = RADII[i]
        z = x if direction < 2 else y
        phase = (x * 0.74 + y * 0.22 - (0 if mode == 1 else t * 0.4)) % 1
        power = 1.0
        if mode in (2, 3, 4, 5):
            power = (0.5 + 0.5 * cos(2 * pi * (i * 0.617 + t * (1 + i % 4 * 0.09)))) ** (
                9 if mode != 5 else 3
            )
            if mode == 3:
                power = 1.0 - power
        elif mode == 6:
            phase = (i * 0.618 + t * 0.5) % 1
        elif mode == 7:
            power = 0.08 + 0.92 * (0.5 + 0.5 * sin(t * pi))
        elif mode == 8:
            phase = (t * 0.32) % 1
        elif mode == 9 and indices is not None:
            phase = (d * 2 - abs(t)) % 1
            power = 0.5 + 0.5 * cos(phase * 2 * pi)
        elif mode == 17 and indices is not None:
            beat = abs(t) % 1
            pulse = (0.5 + 0.5 * cos(beat * 2 * pi)) ** 16
            echo = (0.5 + 0.5 * cos((beat - 0.24) * 2 * pi)) ** 16
            power = 0.035 + 0.965 * max(pulse, 0.65 * echo)
        elif mode in (9, 13, 15, 17):
            phase = (d * (5 if mode == 15 else 2) - t) % 1
            power = (0.5 + 0.5 * cos(phase * 2 * pi)) ** (4 if mode == 13 else 1)
        elif mode in (10, 11, 16, 18):
            phase = (z + (y * 0.52 if mode == 18 else 0) - t * 0.6) % 1
            if mode == 11 and indices is not None:
                phase = (1.65 * z + 0.10 * sin(y * 2 * pi) - t * 0.78) % 1
            if (not rainbow and secondary is None) or mode == 11:
                power = 0.08 + 0.92 * (0.5 + 0.5 * cos(phase * 2 * pi)) ** 2
        elif mode == 12:
            phase = (ANGLES[i] - t * 0.6) % 1
            if not rainbow and secondary is None:
                power = 0.5 + 0.5 * cos(phase * 2 * pi)
        elif mode in (14, 19):
            u = 0.5 + 0.46 * sin(pi * t) if mode == 19 else t % 1
            power = max(0.035, 1 - abs(x - u) * 5)
        if rainbow or (indices is None and mode in (6, 8)):
            color = QColor.fromHsvF(phase, 0.87, 1.0).getRgb()[:3]
        elif stops:
            position = abs(t) * 0.24 if mode in (7, 17) else phase
            color = sample(stops, position)
        elif secondary is not None:
            if mode in (6, 8, 10, 11, 12, 16, 18):
                weight = 0.5 - 0.5 * cos(phase * 2 * pi)
            else:
                weight = min(1.0, 1.6 * (1 - power))
            color = blend(rgb, secondary, weight)
        else:
            color = rgb
            if mode in (6, 8):
                power = 0.16 + 0.84 * (0.5 + 0.5 * cos(phase * 2 * pi))
        result[i] = tuple(round(c * power * bright / 5) for c in color)
    return result
