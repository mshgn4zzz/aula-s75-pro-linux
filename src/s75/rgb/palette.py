from collections.abc import Sequence
from math import cos, pi

from s75.layout import RGB

MAX_COLORS = 8
GARLAND = 20
GARLAND_COLORS = ((161, 52, 244), (4, 192, 230))
ACCENTS = (
    (255, 82, 143),
    (255, 167, 47),
    (94, 237, 130),
    (70, 127, 255),
    (254, 226, 109),
    (195, 91, 248),
    (255, 255, 255),
    (55, 227, 223),
)

Palette = tuple[RGB, ...]


def next_color(stops: Sequence[RGB]) -> RGB:
    return next((color for color in ACCENTS if color not in stops), ACCENTS[0])


def reordered(stops: Palette, source: int, target: int) -> Palette:
    items = list(stops)
    items.insert(target, items.pop(source))
    return tuple(items)


def blend(first: RGB, second: RGB, weight: float) -> tuple[float, float, float]:
    return tuple(a + (b - a) * weight for a, b in zip(first, second, strict=True))


def sample(
    stops: Palette, position: float, *, loop: bool = True
) -> tuple[float, float, float]:
    if loop:
        progress = (position % 1) * len(stops)
    else:
        progress = min(1.0, max(0.0, position)) * (len(stops) - 1)
    left = int(progress)
    weight = 0.5 - 0.5 * cos((progress - left) * pi)
    return blend(stops[left], stops[(left + 1) % len(stops)], weight)
