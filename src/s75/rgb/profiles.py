import re
from dataclasses import asdict, replace

from s75.i18n import tr
from s75.layout import FN, KEYS, RGB, indexed, valid_color
from s75.rgb.palette import GARLAND, MAX_COLORS
from s75.rgb.scene import REACTIVE, KeyEffect

LEGACY_RAINBOW = {6, 8}

DEFAULT = {
    "schema": 1,
    "mode": 16,
    "color": "#37e3df",
    "rainbow": True,
    "brightness": 5,
    "speed": 3,
    "direction": 0,
    "bar": 32,
}


def validate(p: dict) -> dict:
    if (
        not isinstance(p, dict)
        or type(p.get("schema")) is not int
        or p["schema"] not in (1, 2)
        or "kind" in p
    ):
        raise ValueError(tr("Expected an AULA Studio lighting profile"))
    for key, limit in [
        ("mode", 21 if p["schema"] == 2 else 20),
        ("brightness", 6),
        ("speed", 6),
        ("direction", 4),
        ("bar", 37),
    ]:
        if type(p.get(key)) is not int or not (32 if key == "bar" else 0) <= p[key] < limit:
            raise ValueError(tr("Unknown lighting option"))
    if type(p.get("rainbow")) is not bool or not re.fullmatch(
        "#[0-9a-fA-F]{6}", str(p.get("color"))
    ):
        raise ValueError(tr("Check the profile color"))
    values = {k: p[k] for k in DEFAULT}
    if "palette" in p:
        palette = p["palette"]
        if (
            p["schema"] != 2
            or p["rainbow"]
            or p["mode"] == 0
            or not isinstance(palette, list)
            or not 2 <= len(palette) <= MAX_COLORS
            or not all(
                isinstance(item, str) and re.fullmatch("#[0-9a-fA-F]{6}", item)
                for item in palette
            )
            or p["color"].lower() != palette[0].lower()
        ):
            raise ValueError(tr("Invalid palette"))
        values["palette"] = list(palette)
    elif p["schema"] == 2 and p["mode"] != GARLAND:
        raise ValueError(tr("Invalid palette"))
    return values


def rgb(color: str) -> RGB:
    red, green, blue = bytes.fromhex(color.removeprefix("#"))
    return red, green, blue


def rgb_profile(colors, effects, brightness):
    p = {
        "schema": 2 if effects else 1,
        "kind": "rgb",
        "colors": colors.copy(),
        "brightness": brightness,
    }
    if effects:
        p["effects"] = {}
        for i, fx in effects.items():
            fields = asdict(fx)
            if not fx.extra:
                del fields["extra"]
            if fx.secondary is None:
                del fields["secondary"]
            if fx.secondary is not None or (fx.mode in LEGACY_RAINBOW and not fx.rainbow):
                p["schema"] = max(p["schema"], 4 if fx.extra else 3)
            p["effects"][i] = fields
    return p


def read_profile(p):
    if not isinstance(p, dict) or p.get("kind") != "rgb":
        raise ValueError(tr("Invalid RGB profile format"))
    version, level = p.get("schema"), p.get("brightness")
    if (
        type(version) is not int
        or version not in (1, 2, 3, 4)
        or type(level) is not int
        or level not in range(6)
        or not isinstance(p.get("colors"), dict)
        or (version == 1 and "effects" in p)
        or (version >= 2 and not isinstance(p.get("effects"), dict))
    ):
        raise ValueError(tr("Invalid RGB profile format"))
    colors = {}
    for i, color in indexed(p["colors"], KEYS).items():
        if i in colors or not valid_color(color):
            raise ValueError(tr("Invalid key color"))
        colors[i] = tuple(color)
    effects = {}
    for i, item in indexed(p.get("effects", {}), KEYS).items():
        value = item
        if i not in colors or i in effects or not isinstance(value, dict):
            raise ValueError(tr("Invalid effect assignment"))
        expected = {"mode", "speed", "direction", "rainbow"}
        if version >= 3 and "secondary" in value:
            expected.add("secondary")
            if not isinstance(value["secondary"], (list, tuple)):
                raise ValueError(tr("Invalid secondary color"))
            value = {**value, "secondary": tuple(value["secondary"])}
        if version == 4 and "extra" in value:
            expected.add("extra")
            extra = value["extra"]
            if (
                not isinstance(extra, (list, tuple))
                or not 1 <= len(extra) <= MAX_COLORS - 2
                or not all(valid_color(color) for color in extra)
            ):
                raise ValueError(tr("Invalid palette"))
            value = {**value, "extra": tuple(tuple(color) for color in extra)}
        if value.keys() != expected:
            raise ValueError(tr("Invalid effect assignment"))
        fx = KeyEffect(**value)

        if version == 2 and fx.mode in LEGACY_RAINBOW and not fx.rainbow:
            fx = replace(fx, rainbow=True)
        if i == FN and fx.mode in REACTIVE:
            raise ValueError(tr("The keyboard does not report Fn presses separately"))
        effects[i] = fx
    if version == 4 and not any(fx.extra for fx in effects.values()):
        raise ValueError(tr("Invalid palette"))
    return colors, effects, level
