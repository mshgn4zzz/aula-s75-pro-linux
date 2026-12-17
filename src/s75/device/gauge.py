from s75.device import radio
from s75.layout import KEYS, ROWS, Frame
from s75.rgb.render import BLACK

KEY_ROWS = {
    "function": tuple(index for _, _, index in ROWS[0][1:11]),
    "numbers": tuple(index for _, _, index in ROWS[1][1:11]),
}
USB_ESTIMATES = (5, 20, 40, 60, 90, 100)


def usb_estimate(level: int) -> int:
    if type(level) is not int or level not in range(len(USB_ESTIMATES)):
        raise ValueError("Invalid USB battery range")
    return USB_ESTIMATES[level]


def _segments(percent: int) -> int:
    if type(percent) is not int or not 0 <= percent <= 100:
        raise ValueError("Invalid battery percentage")
    return (percent + 9) // 10


def digits(percent: int, row: str = "function") -> Frame:
    count = _segments(percent)
    result = dict.fromkeys(KEYS, BLACK)
    color = (
        (255, 42, 48)
        if percent <= 10
        else (255, 143, 24)
        if percent <= 30
        else (35, 241, 130)
    )
    for key in KEY_ROWS[row][:count]:
        result[key] = color
    return result


def radio_gauge(percent: int, row: str = "function") -> bytes:
    count = _segments(percent)
    color = 7 if percent <= 10 else 8 if percent <= 30 else 11
    height = {"function": 5, "numbers": 4}[row]
    levels = bytes([6] + [height] * count + [6] * (14 - count))
    return radio.music_packet(0, color, levels)
