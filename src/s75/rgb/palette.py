from collections.abc import Sequence
from colorsys import hsv_to_rgb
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
Channels = tuple[float, float, float]


def _rainbow_color(hue: float) -> RGB:
    red, green, blue = hsv_to_rgb(hue, 0.87, 1)
    return round(red * 255), round(green * 255), round(blue * 255)


_RAINBOW = tuple(_rainbow_color(i / 3600) for i in range(3600))


def rainbow_color(hue: float) -> RGB:
    return _RAINBOW[round(hue * len(_RAINBOW)) % len(_RAINBOW)]


def scaled(color: Channels, power: float = 1.0, brightness: int = 5) -> RGB:
    red, green, blue = color
    return (
        round(red * power * brightness / 5),
        round(green * power * brightness / 5),
        round(blue * power * brightness / 5),
    )


def next_color(stops: Sequence[RGB]) -> RGB:
    return next((color for color in ACCENTS if color not in stops), ACCENTS[0])


def expand_palette(primary: RGB, additional: Palette, count: int) -> Palette:
    if not 2 <= count <= MAX_COLORS:
        raise ValueError("Invalid color count")
    if not additional:

        def distance(color: RGB) -> int:
            return sum((a - b) ** 2 for a, b in zip(primary, color, strict=True))

        additional = (max(GARLAND_COLORS, key=distance),)
    colors = (primary, *additional)
    while len(colors) < count:
        colors = (*colors, next_color(colors))
    return colors


def reordered(stops: Palette, source: int, target: int) -> Palette:
    items = list(stops)
    items.insert(target, items.pop(source))
    return tuple(items)


def blend(first: RGB, second: RGB, weight: float) -> Channels:
    r, g, b = first
    return (
        r + (second[0] - r) * weight,
        g + (second[1] - g) * weight,
        b + (second[2] - b) * weight,
    )


def sample(
    stops: Palette, position: float, *, loop: bool = True
) -> tuple[float, float, float]:
    if loop:
        progress = (position % 1) * len(stops)
    else:
        progress = min(1.0, max(0.0, position)) * (len(stops) - 1)
    left = int(progress)
    weight = 0.5 - 0.5 * cos((progress - left) * pi)
    return blend(stops[left % len(stops)], stops[(left + 1) % len(stops)], weight)
