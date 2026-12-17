from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path
from typing import TypeAlias

from PIL import Image, ImageChops, ImageOps, ImageSequence

from s75.device.usb import Controller, UsbError, open_port, tagged
from s75.i18n import tr

SIZE = (135, 240)
CHUNK = 4096
HEADER_SIZE = 256
FRAME_SIZE = SIZE[0] * SIZE[1] * 2
SLOT_SIZE = 0x1000000 - 0x750000
MAX_FRAMES = (SLOT_SIZE - HEADER_SIZE) // FRAME_SIZE
MAX_PIXELS = 32_000_000
IMAGE_FORMATS = ("GIF", "PNG", "JPEG", "WEBP")
DisplayFrame: TypeAlias = tuple[Image.Image, int]

_RED = [value & 248 for value in range(256)]
_GREEN_HIGH = [value >> 5 for value in range(256)]
_GREEN_LOW = [(value & 28) << 3 for value in range(256)]
_BLUE = [value >> 3 for value in range(256)]


def read_image(
    path: str | Path, fit: bool, cancelled: Callable[[], bool] | None = None
) -> tuple[list[DisplayFrame], bool]:
    if not Path(path).is_file():
        raise ValueError(tr("Couldn’t open this file. Choose a different image."))
    frames: list[DisplayFrame] = []
    resize = ImageOps.pad if fit else ImageOps.fit
    with Image.open(path, formats=IMAGE_FORMATS) as image:
        for index, frame in enumerate(ImageSequence.Iterator(image)):
            if cancelled is not None and cancelled():
                return [], False
            if index >= MAX_FRAMES:
                return frames, True
            if frame.width * frame.height > MAX_PIXELS:
                raise ValueError(
                    tr("This image exceeds 32 megapixels. Resize it before importing.")
                )
            frame.load()
            duration = int(frame.info.get("duration") or 100)
            rotated = ImageOps.exif_transpose(frame)
            if rotated.mode == "RGB":
                background = rotated
            else:
                rgba = rotated.convert("RGBA")
                background = Image.new("RGB", rgba.size, "black")
                background.paste(rgba, mask=rgba.getchannel("A"))
            resized = resize(background, SIZE, method=Image.Resampling.LANCZOS)
            frames.append((resized, max(30, min(500, duration))))
    return frames, False


def rgb565_le(frame: Image.Image) -> bytes:
    red, green, blue = frame.split()
    high = ImageChops.add(red.point(_RED), green.point(_GREEN_HIGH))
    low = ImageChops.add(blue.point(_BLUE), green.point(_GREEN_LOW))
    return Image.merge("LA", (low, high)).tobytes()


def encode(frames: Sequence[DisplayFrame], *, chunk: int = CHUNK) -> bytearray:
    if not 1 <= len(frames) <= MAX_FRAMES:
        raise ValueError(tr("Use between 1 and {limit} frames.", limit=MAX_FRAMES))
    if chunk not in (28, CHUNK):
        raise ValueError("Invalid screen report size")
    data = bytearray(b"\xff" * HEADER_SIZE)
    data[0] = len(frames)
    for index, (frame, ms) in enumerate(frames, 1):
        if type(ms) is not int or not 30 <= ms <= 500:
            raise ValueError(tr("Frame duration must be between 30 and 500 ms."))
        if frame.size != SIZE or frame.mode != "RGB":
            raise ValueError(tr("Invalid frame size."))
        data[index] = (ms + 1) // 2
        data.extend(rgb565_le(frame))
    data.extend(b"\xff" * (-len(data) % chunk))
    if len(data) > SLOT_SIZE:
        raise ValueError(tr("Use between 1 and {limit} frames.", limit=MAX_FRAMES))
    return data


def upload(frames: Sequence[DisplayFrame], progress: Callable[[int], None]) -> None:
    data = encode(frames)
    with Controller() as c:
        screen = open_port(2)
        try:
            count = len(data) // CHUNK
            c.cmd(0x18)
            c.cmd(0x72, 1, count)
            for i in range(count):
                packet = data[i * CHUNK : (i + 1) * CHUNK]
                for _ in range(10):
                    if not screen.read(64, 1):
                        break
                if screen.write(b"\0" + packet) != CHUNK + 1:
                    raise UsbError(tr("Transfer interrupted. Reconnect USB and try again."))
                if not screen.read(64, 900):
                    raise UsbError(
                        tr("No reply from the display. Reconnect the keyboard and try again.")
                    )
                progress((i + 1) * 99 // count)
            c.cmd(2)
            progress(100)
        finally:
            screen.close()


def clock_packet(now: datetime) -> bytes:
    return tagged(
        [
            0,
            1,
            0x5A,
            now.year % 100,
            now.month,
            now.day,
            now.hour,
            now.minute,
            now.second,
            0,
            (now.weekday() + 1) % 7,
        ]
    )


def sync() -> str:
    with Controller() as c:
        now = datetime.now()
        c.write(0x28, clock_packet(now), apply=False)
        return now.strftime("%H:%M")
