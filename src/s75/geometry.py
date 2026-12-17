from PySide6.QtCore import QRectF

from s75.layout import KEYS, ROWS

W, H = 954, 404
RECTS = {}
for r, keys in enumerate(ROWS):
    x = 0.0
    for _label, _code, idx in keys:
        width = {
            103: 2,
            37: 1.5,
            67: 1.5,
            55: 1.75,
            85: 2.25,
            73: 2.25,
            84: 1.75,
            91: 1.25,
            92: 1.25,
            93: 1.25,
            94: 6.25,
        }.get(idx, 1)
        if r == 0 and idx in (2, 6, 10, 119):
            x += 0.25
        if idx in (117, 120):
            x = 15.45
        if idx in (101, 99):
            x = 14.25 if idx == 101 else 13.25
        y = r + (0.35 if r else 0) + (0.16 if idx in (99, 100, 101, 102) else 0)
        RECTS[idx] = QRectF(20 + x * 56, 21 + y * 56, width * 56 - 5, 51)
        x += width

NAMES = {i: n.replace("L ", "").replace("R ", "") for i, (n, _) in KEYS.items()}
NAMES.update({94: "", 103: "Backspace"})
