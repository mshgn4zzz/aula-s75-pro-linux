from s75.layout import FN, KEYS, Frame
from s75.rgb.palette import GARLAND, GARLAND_COLORS, Palette, sample
from s75.rgb.profiles import DEFAULT, rgb
from s75.rgb.render import COORDINATES
from s75.rgb.scene import DIRECTIONAL, REACTIVE, KeyEffect, Scene


def studio_profile(mode: int, palette: Palette = GARLAND_COLORS) -> dict:
    colors = ["#" + bytes(color).hex() for color in palette]
    return {
        **DEFAULT,
        "schema": 2,
        "mode": mode,
        "color": colors[0],
        "palette": colors,
        "rainbow": False,
        "brightness": 4,
    }


def gradient(stops: Palette) -> Frame:
    left = min(x for x, _ in COORDINATES.values())
    right = max(x for x, _ in COORDINATES.values())
    return {
        key: tuple(
            round(channel)
            for channel in sample(stops, (x - left) / (right - left), loop=False)
        )
        for key, (x, _) in COORDINATES.items()
    }


def sparks(keys, now: float) -> dict[int, float]:
    return {key: now - (now + n * 0.13) % 1.4 for n, key in enumerate(keys)}


class Garland(Scene):
    def __init__(self, colors, effects, brightness):
        super().__init__(colors, effects, brightness)
        self.spark_keys = sorted(self.triggers)
        self.triggers = frozenset()

    def frame(self, t, hits=None):
        return super().frame(t, sparks(self.spark_keys, t))


def preset_scene(profile: dict) -> Scene | None:
    if profile["schema"] == 1:
        return None
    stops = tuple(map(rgb, profile.get("palette", [profile["color"]])))
    mode, brightness = profile["mode"], profile["brightness"]
    if mode == 1:
        return Scene(gradient(stops), {}, brightness)
    colors = dict.fromkeys(KEYS, stops[0])
    effects = {}
    for n, key in enumerate(KEYS):
        selected = 2 + n % 18 if mode == GARLAND else mode
        if key == FN and (mode == GARLAND or selected in REACTIVE):
            continue
        direction = profile["direction"] if mode in DIRECTIONAL else 0
        if selected == 10:
            direction = 2 + direction % 2
        else:
            direction %= 2
        effects[key] = KeyEffect(
            selected,
            profile["speed"],
            profile["rainbow"],
            direction,
            stops[1] if len(stops) > 1 else None,
            stops[2:],
        )
    kind = Garland if mode == GARLAND else Scene
    return kind(colors, effects, brightness)
