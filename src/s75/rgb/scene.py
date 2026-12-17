from dataclasses import dataclass, replace
from math import hypot

from PySide6.QtGui import QColor

from s75.geometry import RECTS
from s75.i18n import tr
from s75.layout import KEYS, RGB, valid_color
from s75.rgb.names import EFFECT_NAMES
from s75.rgb.palette import (
    MAX_COLORS,
    Channels,
    Palette,
    blend,
    rainbow_color,
    sample,
    scaled,
)
from s75.rgb.render import BLACK, effect

REACTIVE = {2, 3, 13, 14, 15}
PULSE_SECONDS = (1.55, 1.28, 1.00, 0.79, 0.57, 0.39)
DIRECTIONAL = {10, 11, 12, 16, 18}
DIRECTIONS = (tr("Left"), tr("Right"), tr("Up"), tr("Down"))
CENTERS = {k: (r.center().x() / 56, r.center().y() / 56) for k, r in RECTS.items()}


@dataclass(frozen=True, slots=True)
class KeyEffect:
    mode: int
    speed: int = 3
    rainbow: bool = False
    direction: int = 0
    secondary: RGB | None = None
    extra: Palette = ()

    def __post_init__(self):
        if (
            type(self.mode) is not int
            or self.mode not in range(2, 20)
            or type(self.speed) is not int
            or self.speed not in range(6)
            or type(self.rainbow) is not bool
            or type(self.direction) is not int
            or self.direction not in ((2, 3) if self.mode == 10 else (0, 1))
            or not isinstance(self.extra, tuple)
            or len(self.extra) > MAX_COLORS - 2
            or (self.extra and self.secondary is None)
            or (self.rainbow and self.secondary is not None)
            or any(not isinstance(c, tuple) or not valid_color(c) for c in self.additional)
        ):
            raise ValueError(tr("Invalid per-key effect setting"))

    @property
    def additional(self) -> Palette:
        return () if self.secondary is None else (self.secondary, *self.extra)

    def with_colors(self, colors: Palette):
        return replace(
            self,
            rainbow=False,
            secondary=colors[1] if len(colors) > 1 else None,
            extra=colors[2:],
        )

    def description(self, color):
        params = [EFFECT_NAMES[self.mode]]
        for value in self.additional:
            color += " + " + QColor(*value).name().upper()
        params.append(tr("Rainbow") if self.rainbow else color)
        params.append(tr("Speed {speed}/5", speed=self.speed))
        if self.mode in DIRECTIONAL:
            params.append(DIRECTIONS[self.direction])
        return "  ·  ".join(params)


def _pulse(index, fx, now, hits):
    duration = PULSE_SECONDS[fx.speed]
    mode = fx.mode
    if mode in (2, 3):
        age = now - hits.get(index, -float("inf"))
        strength = max(0.0, 1 - age / duration) ** 1.6 if age >= 0 else 0
        return strength if mode == 2 else 1 - strength
    x, y = CENTERS[index]
    level = 0
    for origin, at in hits.items():
        age = (now - at) / (duration * 1.4)
        if not 0 <= age < 1:
            continue
        ox, oy = CENTERS[origin]
        if mode == 14:
            if abs(ox - x) > 0.65:
                continue
            distance = abs(oy - y)
        else:
            distance = hypot(ox - x, oy - y)
        wave = distance - age * (7 if mode == 14 else 15)
        if mode == 13:
            amplitude = min(1.0, max(0.0, 1 - wave / 1.6)) * (1 - age) ** 2
        else:
            amplitude = max(0.0, 1 - abs(wave) / 1.7)
            if mode == 15:
                amplitude += 0.45 * max(0.0, 1 - abs(wave + 3.2) / 1.3)
            amplitude *= 1 - age
        level = max(level, amplitude)
    return level


def _pulse_color(primary: RGB, fx: KeyEffect, age: float, power: float) -> Channels:
    if fx.mode in (2, 3):
        elapsed = age / PULSE_SECONDS[fx.speed]
        position = (elapsed if fx.mode == 2 else 1 - elapsed) / 0.70
    else:
        position = (1 - power) / 0.75
    return sample((primary, *fx.additional), position, loop=False)


class Scene:
    def __init__(self, colors, effects, brightness):
        self.brightness = brightness
        self.base = dict.fromkeys(KEYS, BLACK)
        self.groups: dict[tuple[KeyEffect, RGB], list[int]] = {}
        self.reactions: dict[int, tuple[KeyEffect, RGB]] = {}
        if brightness:
            for i, color in colors.items():
                fx = effects.get(i)
                if fx is None:
                    self.base[i] = scaled(color, brightness=brightness)
                elif fx.mode in REACTIVE:
                    self.reactions[i] = (fx, color)
                else:
                    self.groups.setdefault((fx, color), []).append(i)
        self.triggers = frozenset(self.reactions)

    def frame(self, t, hits=None):
        out = self.base.copy()
        for (fx, color), keys in self.groups.items():
            out.update(
                effect(
                    fx.mode,
                    color,
                    fx.rainbow,
                    self.brightness,
                    fx.speed,
                    fx.direction,
                    t,
                    keys,
                    fx.secondary,
                    fx.extra,
                )
            )
        if not self.reactions:
            return out
        by_mode: dict[int, dict[int, float]] = {}
        for k, at in (hits or {}).items():
            if k in self.reactions and 0 <= t - at <= 2.2:
                by_mode.setdefault(self.reactions[k][0].mode, {})[k] = at
        for i, (fx, primary) in self.reactions.items():
            active: Channels = primary
            events = by_mode.get(fx.mode, {})
            power = _pulse(i, fx, t, events)
            if power <= 0:
                continue
            if fx.rainbow:
                hue = (i * 0.618 + events.get(i, 0) * 0.28) % 1
                active = rainbow_color(hue)
            elif fx.extra:
                active = _pulse_color(primary, fx, t - events.get(i, -float("inf")), power)
            elif fx.secondary is not None:
                active = blend(primary, fx.secondary, min(1.0, 1.6 * (1 - power)))
            out[i] = scaled(active, power, self.brightness)
        return out
