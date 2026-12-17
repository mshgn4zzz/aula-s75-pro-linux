from collections.abc import Mapping

from s75.device.usb import Controller, tagged
from s75.layout import FN, KEYS, RGB, USAGES, valid_color

BLOCK_BYTES = 576
LAYER_OPS = (0x11, 0x27)


def rgb_block(colors: Mapping[int, RGB]) -> bytes:
    data = bytearray(BLOCK_BYTES)
    for index, rgb in colors.items():
        if type(index) is not int or index not in KEYS or not valid_color(rgb):
            raise ValueError("Invalid RGB entry")
        offset = index * 4
        data[offset : offset + 4] = bytes([index, *rgb])
    data[-2:] = b"\xaa\x55"
    return bytes(data)


def map_block(mapping: Mapping[int, int]) -> bytes:
    data = bytearray(BLOCK_BYTES)
    for index, code in mapping.items():
        if (
            type(index) is not int
            or index not in KEYS
            or index == FN
            or type(code) is not int
            or code not in USAGES
        ):
            raise ValueError("Invalid mapping")
        modifier = 1 << (code - 224) if 224 <= code <= 231 else 0
        offset = index * 4
        data[offset : offset + 4] = bytes((2, modifier, 0 if modifier else code, 0))
    data[-2:] = b"\xaa\x55"
    return bytes(data)


def static_packets(colors: Mapping[int, RGB], brightness: int) -> tuple[bytes, bytes]:
    if type(brightness) is not int or not 0 <= brightness <= 5:
        raise ValueError("Invalid brightness")
    mode = tagged([128, 255, 255, 255, 0, 0, 0, 0, 0, brightness, 0, 0])
    return mode, rgb_block(colors)


def protected_layer(data: bytes, fn: bool) -> bytes:
    if fn:
        from s75 import background
        from s75.device.battery_key import with_shortcut

        if background.load().shortcut:
            return with_shortcut(data, True)
    return data


def apply_map(mapping: Mapping[int, int], fn: bool = False) -> None:
    data = protected_layer(map_block(mapping), fn)
    with Controller() as controller:
        controller.write(LAYER_OPS[fn], data)
