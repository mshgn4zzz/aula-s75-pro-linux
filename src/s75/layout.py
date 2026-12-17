from typing import TypeAlias

RGB: TypeAlias = tuple[int, int, int]
Frame: TypeAlias = dict[int, RGB]
FN = 96

ROWS = [
    [("Esc", 41, 1)] + [(f"F{i}", 57 + i, i + 1) for i in range(1, 13)] + [("Del", 76, 119)],
    [("`", 53, 19)]
    + [(str(i), 29 + i, 19 + i) for i in range(1, 10)]
    + [
        ("0", 39, 29),
        ("-", 45, 30),
        ("=", 46, 31),
        ("Backspace", 42, 103),
        ("Home", 74, 117),
    ],
    [("Tab", 43, 37)]
    + [(k, ord(k) - 61, 38 + i) for i, k in enumerate("QWERTYUIOP")]
    + [("[", 47, 48), ("]", 48, 49), ("\\", 49, 67), ("End", 77, 120)],
    [("Caps", 57, 55)]
    + [(k, ord(k) - 61, 56 + i) for i, k in enumerate("ASDFGHJKL")]
    + [(";", 51, 65), ("'", 52, 66), ("Enter", 40, 85)],
    [("L Shift", 225, 73)]
    + [(k, ord(k) - 61, 74 + i) for i, k in enumerate("ZXCVBNM")]
    + [
        (",", 54, 81),
        (".", 55, 82),
        ("/", 56, 83),
        ("R Shift", 229, 84),
        ("↑", 82, 101),
    ],
    [
        ("L Ctrl", 224, 91),
        ("Win", 227, 92),
        ("L Alt", 226, 93),
        ("Space", 44, 94),
        ("R Alt", 230, 95),
        ("Fn", 175, 96),
        ("R Ctrl", 228, 98),
        ("←", 80, 99),
        ("↓", 81, 100),
        ("→", 79, 102),
    ],
]
KEYS = {index: (name, code) for row in ROWS for name, code, index in row}

USAGES = frozenset(code for index, (_, code) in KEYS.items() if index != FN)


def valid_color(value: object) -> bool:
    return (
        isinstance(value, (tuple, list))
        and len(value) == 3
        and all(type(channel) is int and 0 <= channel <= 255 for channel in value)
    )


def indexed(mapping: object, allowed) -> dict:
    if not isinstance(mapping, dict):
        raise ValueError("Invalid profile entries")
    result = {}
    for key, value in mapping.items():
        text = str(key)
        if (
            type(key) not in (str, int)
            or len(text) > 3
            or not text.isascii()
            or not text.isdecimal()
        ):
            raise ValueError("Invalid index")
        index = int(text)
        if index not in allowed or text != str(index) or index in result:
            raise ValueError("Invalid index")
        result[index] = value
    return result
