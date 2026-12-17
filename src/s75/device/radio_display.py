import time
from collections.abc import Callable, Sequence

from s75.device import radio
from s75.device.display import FRAME_SIZE, HEADER_SIZE, MAX_FRAMES, DisplayFrame, encode
from s75.i18n import tr

CHUNK = 28
MAX_BLOCKS = (HEADER_SIZE + MAX_FRAMES * FRAME_SIZE + CHUNK - 1) // CHUNK


def block_count(frames: int) -> int:
    if type(frames) is not int or not 1 <= frames <= MAX_FRAMES:
        raise ValueError(tr("Use between 1 and {limit} frames.", limit=MAX_FRAMES))
    return (HEADER_SIZE + frames * FRAME_SIZE + CHUNK - 1) // CHUNK


def sample_frames(frames: Sequence[DisplayFrame], stride: int) -> list[DisplayFrame]:
    if stride not in (1, 2, 4, 8):
        raise ValueError("Invalid stride")
    subset = []
    pos = 0
    while pos < len(frames):
        frame, duration = frames[pos]
        end = min(pos + stride, len(frames))
        pos += 1
        while pos < end and duration + frames[pos][1] <= 500:
            duration += frames[pos][1]
            pos += 1
        subset.append((frame, duration))
    return subset


def image_block(index: int, data: bytes) -> bytes:
    if type(index) is not int or not 0 <= index < MAX_BLOCKS or len(data) != CHUNK:
        raise ValueError("Invalid screen packet")
    header = bytes([0x80 | (index >> 16), index & 255, (index >> 8) & 255])
    return radio.report(header, data)


def pace() -> None:
    time.sleep(0.002)


def upload(
    receiver: radio.Receiver,
    frames: Sequence[DisplayFrame],
    progress: Callable[[int], None],
) -> int:
    data = encode(frames, chunk=CHUNK)
    count = block_count(len(frames))
    if len(data) != count * CHUNK:
        raise ValueError("Image size changed")
    start = radio.report(b"\x7f\x03\x00", b"\x01" + count.to_bytes(3, "little"))
    with radio.verified(receiver) as (port, level):
        radio.exchange(port, start, timeout=1.5)
        last_percent = 0
        for index in range(count):
            offset = index * CHUNK
            packet = image_block(index, bytes(data[offset : offset + CHUNK]))
            try:
                for attempt in range(3):
                    pace()
                    try:
                        radio.exchange(port, packet, timeout=1.5)
                        break
                    except radio.NoReply:
                        if attempt == 2 or index == count - 1:
                            raise
            except (radio.RadioError, OSError) as exc:
                if index + 1 == count:
                    raise radio.RadioError(
                        tr(
                            "The final reply was lost. Check the keyboard screen before trying again."
                        )
                    ) from exc
                raise radio.RadioError(
                    tr(
                        "Image interrupted at {percent}%. Send it again. If the screen stays blank, use USB.",
                        percent=last_percent,
                    )
                ) from exc
            percent = (index + 1) * 100 // count
            if percent != last_percent:
                progress(percent)
                last_percent = percent
        return level
