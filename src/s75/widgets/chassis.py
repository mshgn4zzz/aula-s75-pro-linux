from math import cos, pi, sin

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QConicalGradient, QLinearGradient, QPainter, QPen

from s75.geometry import RECTS, H, W

MODIFIERS = {1, 37, 55, 73, 84, 85, 91, 92, 93, 95, 96, 98, 103, 117, 119, 120}
ACCENTS = {1, 85, 99, 100, 101, 102}
FACES = {i: rect.adjusted(2.4, 1, -2.4, -5.7) for i, rect in RECTS.items()}
EDGE = {i: rect.adjusted(2.8, rect.height() - 4.3, -2.8, -1.2) for i, rect in RECTS.items()}
SCREEN = QRectF(881, 212, 56.25, 100)


def gradient(rect: QRectF, *stops: str) -> QLinearGradient:
    paint = QLinearGradient(rect.topLeft(), rect.bottomLeft())
    for i, stop in enumerate(stops):
        paint.setColorAt(i / (len(stops) - 1), QColor(stop))
    return paint


def box(painter, rect, radius, fill, outline=None, stroke=1):
    painter.setBrush(QBrush(fill))
    painter.setPen(QPen(QColor(outline), stroke) if outline else Qt.PenStyle.NoPen)
    painter.drawRoundedRect(rect, radius, radius)


def draw_dial(p: QPainter):
    center = QPointF(909, 46)
    p.setPen(Qt.PenStyle.NoPen)
    for radius, color in [(34, "#424750"), (33, "#0a0c11"), (31, "#08090c")]:
        p.setBrush(QColor(color))
        p.drawEllipse(center, radius, radius)
    rim = QConicalGradient(center, 20)
    shading = ("#454853", "#afb3bf", "#31343c", "#727780", "#282a31", "#9da2ac", "#454853")
    for n, color in enumerate(shading):
        rim.setColorAt(n / (len(shading) - 1), QColor(color))
    p.setBrush(rim)
    p.drawEllipse(center, 29.8, 29.8)
    p.setPen(QPen(QColor(0, 0, 0, 165), 1.0))
    for tick in range(72):
        angle = tick * pi / 36
        offset = QPointF(cos(angle), sin(angle))
        p.drawLine(center + offset * 25, center + offset * 29.8)
    top = QConicalGradient(center, 24)
    for n, color in enumerate(
        ("#393b45", "#565963", "#272a31", "#42454d", "#25272d", "#40434a", "#393b45")
    ):
        top.setColorAt(n / 6, QColor(color))
    p.setPen(QPen(QColor("#191b20"), 1.1))
    p.setBrush(top)
    p.drawEllipse(center, 25.9, 25.9)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor(255, 255, 255, 64), 0.7))
    p.drawEllipse(center, 25, 25)
    p.setPen(QPen(QColor("#f6f7fa"), 2.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawLine(center + QPointF(0, -21), center + QPointF(0, -13))


def draw_display(p: QPainter):
    box(p, SCREEN.adjusted(-3, -3, 3, 3), 6, QColor("#131419"), "#474a53", 0.9)
    box(p, SCREEN, 4, QColor("#0a0b10"))
    for n, (height, color) in enumerate(
        zip(
            (16, 29, 42, 23, 34, 19, 10),
            ("#6ce0e6", "#79c5ff", "#91a8ff", "#a494ff", "#d587eb", "#ff86a6", "#ffa074"),
            strict=True,
        )
    ):
        box(p, QRectF(886.5 + n * 6.6, 280 - height, 4, height), 1.5, QColor(color))
    box(p, QRectF(865, 102, 4, 91), 2, QColor("#a3bbef"))


def draw_cap(p: QPainter, index: int, rect: QRectF):
    if index in ACCENTS:
        shades = ("#555e73", "#41495d")
    elif index in MODIFIERS or 6 <= index <= 9:
        shades = ("#41454d", "#353840")
    else:
        shades = ("#34373e", "#282b32")
    box(p, rect.adjusted(-1.5, -1.5, 1.5, 2.4), 6, QColor("#090a0d"))
    box(p, rect, 5.7, gradient(rect, "#50545e", "#262930", "#14161b"))
    face = FACES[index]
    box(p, face, 4.6, gradient(face, *shades), QColor(255, 255, 255, 30), 0.75)
    p.setPen(QPen(QColor(255, 255, 255, 37), 0.7))
    p.drawLine(face.topLeft() + QPointF(4, 0.3), face.topRight() + QPointF(-4, 0.3))


def chassis(p: QPainter):
    body = QRectF(7, 5, W - 14, H - 20)
    for spread in range(10, 0, -1):
        radius = spread * 0.64
        box(
            p,
            body.adjusted(-radius, 6 - radius, radius, 6 + radius),
            17 + radius,
            QColor(11, 15, 28, 8),
        )
    box(
        p,
        body.adjusted(0, 1, 0, 5),
        16,
        gradient(body, "#15171a", "#353842", "#111216"),
        "#14161b",
    )
    box(p, body, 16, gradient(body, "#5e626b", "#393c46", "#30333a"), "#2b2e35")
    plate = body.adjusted(2, 2, -2, -2)
    box(p, plate, 14, gradient(plate, "#303239", "#1b1d22", "#26282e"), "#121317", 1)
    for index, rect in RECTS.items():
        draw_cap(p, index, rect)
    draw_dial(p)
    draw_display(p)


def side_lights(p: QPainter, mode: int):
    if mode == 36:
        return
    for side in (0, 1):
        x = 6 if not side else W - 9
        for n in range(7):
            hue = {32: n / 7, 33: 0.71, 34: 0.01, 35: 0.87}[mode]
            color = QColor.fromHsvF(hue, 0.80, 1.0)
            for radius, alpha in ((4, 30), (2, 55), (0, 245)):
                color.setAlpha(alpha)
                box(p, QRectF(x - radius, 33 + n * 47, 3 + radius * 2, 44), 2, color)


def selection_ring(p: QPainter, rect: QRectF):
    p.setBrush(Qt.BrushStyle.NoBrush)
    ring = rect.adjusted(-0.45, -0.45, 0.45, 0.45)
    p.setPen(QPen(QColor("#111b38"), 4.8))
    p.drawRoundedRect(ring, 6, 6)
    p.setPen(QPen(QColor("#ffffff"), 2.5))
    p.drawRoundedRect(ring, 6, 6)
    pos = rect.topLeft() + QPointF(7, 10)
    p.setPen(
        QPen(
            QColor("#ffffff"),
            2,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
    )
    p.drawPolyline([pos, pos + QPointF(2.5, 2.5), pos + QPointF(7, -2.5)])


def reactive_mark(p: QPainter, rect: QRectF):
    pos = rect.topRight() + QPointF(-8, 5)
    p.setPen(
        QPen(
            QColor("#f6f7ff"),
            1.6,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
    )
    p.drawPolyline(
        [pos + QPointF(1, 0), pos + QPointF(-2, 4), pos + QPointF(2, 4), pos + QPointF(-1, 8)]
    )
