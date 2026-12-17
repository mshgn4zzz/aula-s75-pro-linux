import fcntl
import os
import struct
import time
from collections.abc import Sized
from dataclasses import dataclass
from itertools import islice
from pathlib import Path

import hidraw as hid

from s75.i18n import tr
from s75.layout import KEYS, RGB, Frame, valid_color

VID, PID = 0x0C45, 0x800A
USAGE_PAGES = {2: 0xFF68, 3: 0xFF13}
WRITE_SIZES = {0x11: 576, 0x13: 64, 0x17: 64, 0x23: 576, 0x27: 576, 0x28: 64}
MODELS = {"AULAS75PRO", "SONIXAULAS75PRO", "S75PRO"}

BATTERY_RANGES = ("0–5%", "6–25%", "26–50%", "51–75%", "76–95%", "96–100%")
ERASED_LIGHT = b"\xff" * 64


def battery_text(level: int | None) -> str:
    if type(level) is int and level in range(len(BATTERY_RANGES)):
        return BATTERY_RANGES[level]
    return tr("Unknown")


class UsbError(RuntimeError):
    pass


@dataclass(frozen=True)
class PreviewResult:
    sent: int
    missed: int
    restored: str


def valid_light_block(data: bytes) -> bool:
    return (
        len(data) == 64
        and data[-2:] == b"\xaa\x55"
        and (data[0] in range(20) or data[0] == 128)
        and not any(data[4:8])
        and not any(data[12:62])
        and data[8] in (0, 1)
        and data[9] <= 5
        and data[10] <= 5
        and data[11] <= 3
    )


def matches_motion(mode: int, frame: Frame) -> bool:
    colors = set(frame.values())
    if mode == 8:
        return all(max(channel) - min(channel) <= 48 for channel in zip(*colors, strict=True))
    if mode == 6:
        return len(colors) >= 3
    return True


def supported_model(product: str | None) -> bool:
    return (
        isinstance(product, str)
        and product.upper().translate(str.maketrans("", "", " -_")) in MODELS
    )


def find_port(interface: int = 3) -> bytes:
    usage = USAGE_PAGES[interface]
    ports: set[bytes] = set()
    inaccessible: set[bytes] = set()
    for descriptor in hid.enumerate(VID, PID):
        path = descriptor.get("path")
        if (
            descriptor.get("interface_number") != interface
            or not supported_model(descriptor.get("product_string"))
            or not isinstance(path, bytes)
            or not path
        ):
            continue
        page = descriptor.get("usage_page")
        if page not in (usage, None, 0):
            continue
        if not os.access(path, os.R_OK | os.W_OK):
            inaccessible.add(path)
        elif page == usage:
            ports.add(path)
    if len(ports | inaccessible) > 1:
        raise UsbError(tr("Connect only one S75 Pro at a time."))
    if inaccessible:
        raise UsbError(tr("USB access denied. Check the udev rule and reconnect the cable."))
    if not ports:
        raise UsbError(tr("Connect the S75 Pro with a data cable and switch to USB mode."))
    return ports.pop()


def open_port(interface: int):
    path = find_port(interface)
    dev = hid.device()
    try:
        dev.open_path(path)
    except OSError as exc:
        raise UsbError(
            tr("Couldn’t open the USB interface. Reconnect the keyboard and try again.")
        ) from exc
    return dev


def command(op: int, b2: int = 0, count: int = 0) -> bytes:
    p = bytearray(64)
    p[:3] = bytes((4, op, b2))
    struct.pack_into("<H", p, 8, count)
    return bytes(p)


def _reply(op, status, count=0):
    p = bytearray(command(op, count=count))
    p[3] = status
    return bytes(p)


def tagged(values) -> bytes:
    if len(values) > 62:
        raise ValueError("Payload exceeds one report")
    p = bytearray(64)
    p[: len(values)] = bytes(values)
    p[62:] = b"\xaa\x55"
    return bytes(p)


def lighting(
    mode: int, color: RGB, colorful: bool, brightness: int, speed: int, direction: int
) -> bytes:
    if (
        any(type(v) is not int for v in (mode, brightness, speed, direction))
        or type(colorful) is not bool
        or mode not in range(20)
        or not valid_color(color)
        or not 0 <= brightness <= 5
        or not 0 <= speed <= 5
        or direction not in range(4)
    ):
        raise ValueError(tr("Invalid lighting option"))
    return tagged([mode, *color, 0, 0, 0, 0, int(colorful), brightness, speed, direction])


class Controller:
    _fast_frames = False
    _live_ack: bytes | None = None

    def compact_frames(self, enabled: bool) -> None:
        self._fast_frames = enabled

    def __enter__(self):
        lock = Path(os.environ.get("XDG_RUNTIME_DIR", Path.home())) / ".aula-studio-usb.lock"
        self.lock = lock.open("a")
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.dev = open_port(3)
        except BlockingIOError as e:
            self.lock.close()
            raise UsbError(tr("Keyboard busy. Try again in a moment.")) from e
        except Exception:
            self.lock.close()
            raise
        return self

    def __exit__(self, *args):
        try:
            self.dev.close()
        finally:
            self.lock.close()

    def send(self, data: bytes) -> None:
        if len(data) != 64:
            raise ValueError(tr("Invalid packet size"))
        if self.dev.send_feature_report(b"\0" + data) != 65:
            raise UsbError(tr("Incomplete USB transfer. Check the cable."))

    def receive(self) -> bytes:
        r = bytes(self.dev.get_feature_report(0, 65))
        if len(r) != 65 or r[0]:
            raise UsbError(tr("Incomplete reply from the keyboard. Reconnect USB."))
        return r[1:]

    def cmd(self, op: int, b2: int = 0, count: int = 0, *, delay: float = 0.035) -> bytes:
        for attempt in range(3):
            time.sleep(delay if not attempt else 0.055)
            self.send(command(op, b2, count))
            time.sleep(delay)
            reply = self.receive()
            if reply[:2] != bytes([4, op]):
                raise UsbError(
                    tr("Unexpected reply to command {op:02X}. Reconnect USB.", op=op)
                )
            if reply[3] == 1:
                return reply
            if reply[3] != 255:
                break
        raise UsbError(
            tr("The keyboard rejected command {op:02X}. Try again in a moment.", op=op)
        )

    def write(self, op: int, data: bytes, b2: int = 0, apply: bool = True) -> bytes:
        supported = (
            512 <= len(data) <= 0xE00 if op == 0x15 else len(data) == WRITE_SIZES.get(op)
        )
        if not supported or len(data) % 64 or data[-2:] != b"\xaa\x55":
            raise ValueError(tr("Incomplete data block"))
        self.cmd(0x19 if op == 0x15 else 0x18)
        try:
            self.cmd(op, b2, len(data) // 64)
            for i in range(0, len(data), 64):
                time.sleep(0.035)
                self.send(data[i : i + 64])
            end = self.cmd(2)
        except Exception as exc:
            raise UsbError(
                tr("Write interrupted. Reconnect the keyboard. {error}", error=exc)
            ) from exc
        if apply:
            time.sleep(0.035)
            self.send(command(0xF0))
        return end

    def battery(self) -> int:
        reply = self.cmd(0xF6, delay=0.018)
        if (
            len(reply) != 64
            or reply[:4] != b"\x04\xf6\0\1"
            or reply[4] >= len(BATTERY_RANGES)
            or any(reply[5:])
        ):
            raise UsbError(tr("The keyboard did not report a battery level."))
        return reply[4]

    def stored_light(self, *, allow_empty: bool = False) -> bytes | None:
        time.sleep(0.018)
        self.send(command(0x12, count=1))
        time.sleep(0.020)
        first = self.receive()
        if first[:4] == b"\x04\x12\x00\xff" and first[-2:] != b"\xaa\x55":
            return None
        time.sleep(0.012)
        second = self.receive()
        end = self.cmd(2, delay=0.018)
        if (
            first[:4] == b"\x04\x12\x00\x01"
            and first[8:10] == b"\x01\0"
            and not any(first[10:])
        ):
            block = second
        elif second == ERASED_LIGHT:
            block = first
        else:
            return None
        if int.from_bytes(end[4:8], "little") != sum(block) + 64 * 255:
            return None
        if block[14:] == b"\xaa\x55" + b"\xff" * 48:
            block = tagged(block[:14])
        if valid_light_block(block) or (allow_empty and block == ERASED_LIGHT):
            return block
        return None

    def set_case(self, mode: int, *, keys: bytes | None = None) -> None:
        if type(mode) is not int or mode not in range(32, 37):
            raise ValueError(tr("Unknown case lighting mode"))
        if keys is not None and not valid_light_block(keys):
            raise ValueError(tr("Check the key lighting settings."))
        before = self.stored_light(allow_empty=True)
        if before is None:
            raise UsbError(
                tr("Couldn’t verify the key lighting profile. Case lighting was left alone.")
            )
        payload = tagged([mode])

        self.write(0x13, payload)
        time.sleep(0.15)
        current = self.stored_light(allow_empty=True)
        if current not in (before, ERASED_LIGHT):
            raise UsbError(
                tr("Key lighting changed or became unavailable. Check the keyboard.")
            )
        target = keys if keys is not None else before
        if keys is not None or current != target:
            result = self.write(0x13, target)
            time.sleep(0.15)
            if (
                int.from_bytes(result[4:8], "little") != sum(target)
                or self.stored_light() != target
            ):
                raise UsbError(
                    tr("Couldn’t verify key lighting after changing the case mode.")
                )

    def colors(self) -> Frame:
        self.cmd(0xF5, count=9, delay=0.012)
        data = bytearray()
        try:
            for _ in range(9):
                time.sleep(0.003)
                data.extend(self.receive())
        finally:
            self.cmd(2, delay=0.012)
        if any(data[i * 4] != i for i in KEYS):
            raise UsbError(tr("Couldn’t read all the colors. Try again."))
        return {i: (data[i * 4 + 1], data[i * 4 + 2], data[i * 4 + 3]) for i in KEYS}

    def _live_status(self, op, count=0):
        self.send(command(op, count=count))
        time.sleep(0.007 if self._fast_frames else 0.010)
        ack = self.receive()
        if ack[:2] != bytes((4, op)) or ack[3] not in (0, 1, 255):
            raise UsbError(
                tr("Unexpected reply to preview command {op:02X}. Check USB.", op=op)
            )
        self._live_ack = ack
        return ack[3]

    def _confirm_compact_end(self, started):
        refused = _reply(2, 255)
        if self._live_ack != refused:
            return False
        time.sleep(0.007)
        check = self.receive()
        if check == refused and time.monotonic() - started < 0.15:
            self.send(command(2))
            time.sleep(0.012)
            check = self.receive()
        return check == _reply(2, 1)

    def live(self, colors: Frame) -> bool:
        if colors.keys() != KEYS.keys() or not all(
            type(key) is int and valid_color(color) for key, color in colors.items()
        ):
            raise ValueError("Expected 80 RGB values")
        frame = b"".join(bytes([i, *colors[i]]) for i in KEYS)
        if not self._fast_frames:
            frame = frame.ljust(512, b"\0")
        started = time.monotonic()
        self._live_ack = None
        count = len(frame) // 64
        header = self._live_status(0x20, count)
        if self._fast_frames and header == 255 and self._live_ack == _reply(0x20, 255, 5):
            time.sleep(0.020)
            header = self._live_status(0x20, count)
        if header != 1:
            return False
        compact = (
            self._fast_frames and len(frame) == 320 and self._live_ack == _reply(0x20, 1, 5)
        )
        self._live_incomplete = True

        time.sleep(0.003)
        for i in range(0, len(frame), 64):
            self.send(frame[i : i + 64])
            time.sleep(0.003)
        time.sleep(0.006 if self._fast_frames else 0.010)
        end = self._live_status(2)
        accepted = end == 1 or (compact and end == 255 and self._confirm_compact_end(started))
        self._live_incomplete = False
        self._live_dirty = True
        return accepted

    def _stream(self, frames, stop, progress, interval=0.083, *, total=None):
        if total is None and isinstance(frames, Sized):
            total = len(frames)
        sent = missed = consecutive = stable = 0
        mixed = can_recover = self._fast_frames
        ok = False
        for i, frame in enumerate(islice(frames, total)):
            if stop.is_set():
                break
            start = time.monotonic()
            ok = self.live(frame)
            if not ok:
                self._fast_frames = False

            if not ok and total is not None and i == total - 1:
                for delay in (0.070, 0.110):
                    if stop.wait(delay):
                        break
                    ok = self.live(frame)
                    if ok:
                        break
            if ok:
                sent += 1
                consecutive = 0
                self._waiting_reset = False
                stable += 1
                if stable >= 24 and total is None:
                    can_recover = mixed
                progress(i)
            else:
                missed += 1
                consecutive += 1
                stable = 0

                self._waiting_reset = True
                if consecutive == 2 and can_recover:
                    can_recover = False
                    if stop.wait(2.10):
                        break
                    continue
                if consecutive >= 5:
                    raise UsbError(
                        tr("Keyboard busy. Playback stopped. Try again in a few seconds.")
                    )

            if total is None or i + 1 < total:
                gap = 0.008 if self._fast_frames else 0.015
                pause = max(gap if ok else 0.055, interval - (time.monotonic() - start))
                if stop.wait(pause):
                    break
        if not stop.is_set() and (not sent or not ok or missed > (sent + missed) // 3):
            raise UsbError(tr("Unstable connection. Playback stopped."))
        return sent, missed

    def _restore_light(self, saved, snapshot):
        static = saved and (saved[0] in (0, 1, 128) or saved[9] == 0)
        if saved and not static:
            current = self.stored_light()
            if current == saved:
                end = self.write(0x13, saved, apply=False)
                if (
                    int.from_bytes(end[4:8], "little") != sum(saved)
                    or self.stored_light() != saved
                ):
                    raise UsbError(
                        tr(
                            "Couldn’t verify the previous effect after playback. Check the keyboard."
                        )
                    )
                return "effect"
            if current is not None:
                return "changed"
        for delay in (0.020, 0.070, 0.110):
            time.sleep(delay)
            if self.live(snapshot):
                return "static" if static else "snapshot"
        raise UsbError(
            tr(
                "Colors couldn’t be restored immediately. The keyboard will end playback itself."
            )
        )

    def preview(self, frames, stop, progress, *, total=None, interval=0.083):
        if stop.is_set() or not frames:
            return PreviewResult(0, 0, "cancelled")
        before = self.colors()
        if stop.is_set():
            return PreviewResult(0, 0, "cancelled")
        saved = self.stored_light()
        if stop.is_set():
            return PreviewResult(0, 0, "cancelled")

        if saved and saved[0] not in (0, 1, 2, 3, 13, 14, 15, 128) and saved[9]:
            latest = self.colors()
            if before == latest or not matches_motion(saved[0], latest):
                saved = None
            before = latest
        if stop.is_set():
            return PreviewResult(0, 0, "cancelled")
        self._live_dirty = self._live_incomplete = self._waiting_reset = False
        self._fast_frames = interval <= 0.050
        restored = "cancelled"
        try:
            sent, missed = self._stream(frames, stop, progress, interval, total=total)
        finally:
            self._fast_frames = False

            if self._waiting_reset and self._live_dirty:
                restored = "timeout"
            elif self._live_dirty and not self._live_incomplete:
                progress(-1)
                restored = self._restore_light(saved, before)
        return PreviewResult(sent, missed, restored)


def read_colors() -> Frame:
    with Controller() as c:
        return c.colors()
