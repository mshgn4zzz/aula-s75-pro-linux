from collections import Counter
from dataclasses import dataclass

from s75.layout import KEYS, ROWS, Frame
from s75.rgb.palette import GARLAND, MAX_COLORS, Palette, rainbow_color, sample, scaled
from s75.rgb.profiles import DEFAULT, LEGACY_RAINBOW, read_profile, rgb, validate
from s75.rgb.render import BLACK, COORDINATES

GRID = {key: (x, y) for y, row in enumerate(ROWS) for x, (_, _, key) in enumerate(row)}
LEFT = min(x for x, _ in COORDINATES.values())
RIGHT = max(x for x, _ in COORDINATES.values())
SPECTRUM = tuple(rainbow_color(i / MAX_COLORS) for i in range(MAX_COLORS))


@dataclass(frozen=True, slots=True)
class Onboard:
    mode: int
    speed: int
    direction: int
    brightness: int
    rainbow: bool
    palette: Palette
    stops: dict[int, Palette]
    garland: bool = False

    @classmethod
    def from_profile(cls, profile: dict):
        if profile.get("kind") != "rgb":
            p = validate(profile)
            palette = tuple(map(rgb, p.get("palette", [p["color"]])))
            return cls(
                4 if p["mode"] == GARLAND else p["mode"],
                p["speed"],
                p["direction"],
                p["brightness"],
                p["rainbow"],
                palette,
                dict.fromkeys(KEYS, SPECTRUM if p["rainbow"] else palette),
                p["mode"] == GARLAND,
            )

        colors, effects, brightness = read_profile(profile)
        if not effects:
            raise ValueError("Choose an animation")
        modes = Counter(fx.mode for fx in effects.values())
        mode = modes.most_common(1)[0][0]
        settings = Counter(fx for fx in effects.values() if fx.mode == mode)
        main = settings.most_common(1)[0][0]
        palettes: dict[int, Palette] = {}
        usage: Counter = Counter()
        for key in KEYS:
            if key not in colors:
                continue
            fx = effects.get(key)
            stops = (colors[key], *fx.additional) if fx else (colors[key],)
            palettes[key] = SPECTRUM if fx and fx.rainbow else stops
            if fx:
                usage.update(stops)
        return cls(
            mode,
            main.speed,
            main.direction,
            brightness,
            main.rainbow,
            tuple(color for color, _ in usage.most_common(MAX_COLORS)),
            palettes,
        )

    @property
    def variations(self) -> int:
        return max(map(len, self.stops.values()))

    def native(self, mode: int, color: int | None) -> dict:
        if mode not in range(2, 20):
            raise ValueError("Unsupported onboard animation")
        if color is not None and color not in range(len(self.palette)):
            raise ValueError("Unknown palette color")
        return {
            **DEFAULT,
            "mode": mode,
            "color": "#" + bytes(self.palette[color or 0]).hex(),
            "rainbow": color is None or mode in LEGACY_RAINBOW,
            "speed": self.speed,
            "direction": (2 if mode == 10 else 0) + self.direction % 2,
            "brightness": self.brightness,
        }

    def layout(self, pattern: str, offset: int = 0) -> Frame:
        if pattern not in ("checkers", "columns", "gradient", "primary"):
            raise ValueError("Unknown color pattern")
        result = dict.fromkeys(KEYS, BLACK)
        for key, stops in self.stops.items():
            x, y = GRID[key]
            if pattern == "gradient":
                pos = (COORDINATES[key][0] - LEFT) / (RIGHT - LEFT)
                shift = offset % len(stops)
                colors = stops[shift:] + stops[:shift]
                result[key] = scaled(sample(colors, pos, loop=False))
            else:
                index = x + y if pattern == "checkers" else x if pattern == "columns" else 0
                result[key] = stops[(index + offset) % len(stops)]
        return result
