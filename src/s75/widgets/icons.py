from functools import lru_cache

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

PATHS = {
    "camera": "M4 6h3l2-3h6l2 3h3a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2ZM16 13a4 4 0 1 1-8 0 4 4 0 1 1 8 0Z",
    "lighting": "M9 18h6m-5 3h4M8 15c0-3-3-3.5-3-7a7 7 0 0 1 14 0c0 3.5-3 4-3 7ZM10 8l2 2 2-2m-2 2v5",
    "keyboard": "M4 5h16q2 0 2 2v10q0 2-2 2H4q-2 0-2-2V7q0-2 2-2ZM6 9h.1M10 9h.1M14 9h.1M18 9h.1M6 12.5h.1m3.9 0h.1m3.9 0h.1m3.9 0h.1M8 16h8",
    "macros": "M4 3h4q1 0 1 1v4q0 1-1 1H4q-1 0-1-1V4q0-1 1-1Zm12 12h4q1 0 1 1v4q0 1-1 1h-4q-1 0-1-1v-4q0-1 1-1ZM6 12v3a3 3 0 0 0 3 3h3m-2-2 2 2-2 2m2-14h3a3 3 0 0 1 3 3v3",
    "display": "M8 2.5h8A2.5 2.5 0 0 1 18.5 5v14a2.5 2.5 0 0 1-2.5 2.5H8A2.5 2.5 0 0 1 5.5 19V5A2.5 2.5 0 0 1 8 2.5ZM10.5 18.5h3M6 14l4-4 3 3 2-2 3 3M14 7h.1",
    "help": "M21.5 12a9.5 9.5 0 1 1-19 0 9.5 9.5 0 1 1 19 0ZM9 9a3 3 0 1 1 4.7 2.5c-1.3.8-1.7 1.1-1.7 2.6M12 17.4h.01",
    "settings": "M4 6h7m4 0h5M4 12h2m4 0h10M4 18h10m4 0h2M15 6a2 2 0 1 1-4 0 2 2 0 1 1 4 0Zm-5 6a2 2 0 1 1-4 0 2 2 0 1 1 4 0Zm8 6a2 2 0 1 1-4 0 2 2 0 1 1 4 0Z",
    "language": "M2 5h12M8 2v3M5 8q2 6 6.5 7M12 5Q10 13.5 3 16m9 5 5-12 5 12m-8.5-4h7",
    "open": "M3 17V6q0-2 2-2h4l3 3h6q2 0 2 2v1M3 18l2-7h17l-2 7q-.5 2-2 2H5q-2 0-2-2Z",
    "save": "M5 3h11l5 5v11q0 2-2 2H5q-2 0-2-2V5q0-2 2-2Zm2 0v6h9V3M7 21v-8h10v8",
    "read": "M20 5v6h-6M4 19v-6h6M5 8a8 8 0 0 1 14 1l1 2M4 13l1 2a8 8 0 0 0 14 1",
    "battery": "M4 6h13a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2ZM22 10v4M5.5 10v4m3-4v4m3-4v4",
    "usb": "M12 19V3m-3 3 3-3 3 3M12 16l-6-4V9m6 4 6-4V7M14 20a2 2 0 1 1-4 0 2 2 0 1 1 4 0ZM17 6h2v2h-2Z",
    "upload": "M4 15v4q0 1 1 1h14q1 0 1-1v-4M7 8l5-5 5 5m-5-5v12",
    "clock": "M21.5 12a9.5 9.5 0 1 1-19 0 9.5 9.5 0 1 1 19 0ZM12 6.5V12l4 2.5",
    "more": "M5 12h.2M12 12h.2M19 12h.2",
    "play": "M6.5 4l13 8-13 8Z",
    "pause": "M8.5 5v14m7-14v14",
    "stop": "M6 6h12v12H6Z",
    "check": "M4 12.5 9.5 18 20 6",
    "close": "M6 6l12 12M6 18 18 6",
    "copy": "M9 8h10q2 0 2 2v9q0 2-2 2H9q-2 0-2-2v-9q0-2 2-2ZM16 5V4q0-1-2-1H5q-2 0-2 2v10q0 1 1 1",
    "paste": "M8 5H6q-2 0-2 2v12q0 2 2 2h12q2 0 2-2V7q0-2-2-2h-2M9 3h6v4H9Zm0 9h6m-6 4h4",
    "undo": "M8 5 3 10l5 5m-4-5h10a6 6 0 0 1 6 6v2",
    "redo": "M16 5l5 5-5 5m4-5H10a6 6 0 0 0-6 6v2",
    "trash": "M3 6h18M9 6V3h6v3M5 6l1 14h12l1-14M10 10v6m4-6v6",
    "up": "M12 20V4m-6 6 6-6 6 6",
    "down": "M12 4v16m-6-6 6 6 6-6",
    "left": "M20 12H4m6-6-6 6 6 6",
    "right": "M4 12h16m-6-6 6 6-6 6",
    "moon": "M10 3A9.2 9.2 0 1 0 21 14 9.2 9.2 0 0 1 10 3Z",
    "sun": "M16.5 12a4.5 4.5 0 1 1-9 0 4.5 4.5 0 1 1 9 0ZM12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5",
    "palette": "M12 3a9 9 0 1 0 0 18c2.4 0 2.5-1.8 1.7-3.2-.8-1.4 0-3 1.6-3H18c2 0 3-1.4 3-3C21 6.8 17.1 3 12 3ZM7 11h.2M10 7.5h.2M15 8.5h.2",
    "rainbow": "M2 17a10 10 0 1 1 20 0M6 17a6 6 0 1 1 12 0m-8 0a2 2 0 1 1 4 0",
    "off": "M12 2v10M6.5 5a8.6 8.6 0 1 0 11 0",
    "flash": "M14 2 4 14h7l-1 8 10-13h-7Z",
    "fade": "M13 18l-3 4 1-8H4l4-5m3-4 3-3-1 7h7l-3 4M3 3l18 18",
    "glint": "M10 4l2.4 5.6L18 12l-5.6 2.4L10 20l-2.4-5.6L2 12l5.6-2.4ZM19 2v5m-2.5-2.5h5m-2.5 12V21m-2-2h4",
    "flutter": "M12 4v16M11 9C-1 0 1 16 8 13c-5 4-3 9 3 4M13 9c12-9 10 7 3 4 5 4 3 9-3 4",
    "kaleidoscope": "M12 3l4 4-4 5-4-5Zm0 9 4 5-4 4-4-4ZM3 12l4-4 5 4-5 4Zm9 0 5-4 4 4-4 4Z",
    "breathe": "M2 12c4 0 5-7 10-7s6 7 10 7c-4 0-5 7-10 7S6 12 2 12Z",
    "outwards": "M8 8l-4 4 4 4m8-8 4 4-4 4M12 4v16",
    "scroll": "M5 10l7-6 7 6M5 19l7-6 7 6",
    "wave": "M2 9q3-5 7 0t7 0 6 0M2 16q3-5 7 0t7 0 6 0",
    "spin": "M20 10a8.2 8.2 0 1 0 0 5m0-11v6h-6",
    "burst": "m12 2 1.8 6.2L20 5l-3.2 6.1L23 13l-6.2 1.6 3.2 6.1-6.2-3.4L12 23l-1.8-5.7L4 21l3.2-6.4L1 13l6.2-1.9L4 5l6.2 3.2Z",
    "beam": "M9 3 5 7l4 4M5 7h14m-4 6 4 4-4 4m4-4H5",
    "ripple": "M16 12a4 4 0 1 1-8 0 4 4 0 1 1 8 0ZM5 6a9 9 0 0 0 0 12M19 6a9 9 0 0 1 0 12",
    "flow": "M6 6l6 6-6 6m7-12 6 6-6 6",
    "pulse": "M2 12h5l3-8 4 16 3-8h5",
    "diagonal": "M5 19 19 5M8 5h11v11",
    "pendulum": "M12 3 6 15m-4-2a11 11 0 0 0 20 0M9 16a3 3 0 1 1-6 0 3 3 0 1 1 6 0Z",
}


@lru_cache(maxsize=256)
def icon(name: str, color: str = "#576475", size: int = 20) -> QIcon:
    stroke = 3.1 if name in {"more", "pause"} else 1.85
    fill = color if name in {"stop", "play"} else "none"
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
        f'<path fill="{fill}" stroke="{color}" stroke-width="{stroke}" '
        f'stroke-linecap="round" stroke-linejoin="round" d="{PATHS[name]}"/></svg>'
    )
    pixmap = QPixmap(size * 2, size * 2)
    pixmap.setDevicePixelRatio(2)
    pixmap.fill(Qt.GlobalColor.transparent)
    with QPainter(pixmap) as painter:
        QSvgRenderer(svg.encode("ascii")).render(painter, QRectF(0, 0, size, size))
    return QIcon(pixmap)
