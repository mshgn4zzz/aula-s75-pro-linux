import fcntl
import os
import re
import stat
import time
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import hidraw as hid

from s75.device.display import clock_packet
from s75.device.lighting import LightUpload
from s75.device.usb import PID, VID
from s75.i18n import tr

RECEIVER_IDS = ((0x05AC, 0x024F), (0x0C45, 0xFEFE))


class RadioError(RuntimeError):
    pass


class NoReply(RadioError):
    pass


@dataclass(frozen=True, slots=True)
class Receiver:
    path: bytes
    vendor: int
    product: int
    inode: int
    device: int


def find_receiver() -> Receiver | None:
    ports = set()
    for vendor, product in RECEIVER_IDS:
        for record in hid.enumerate(vendor, product):
            path = record.get("path")
            if (
                record.get("interface_number") != 3
                or record.get("product_string") != "2.4G Dongle"
                or record.get("usage_page") not in (0xFF60, 0, None)
                or record.get("usage") not in (0x61, 0, None)
                or not isinstance(path, bytes)
                or not re.fullmatch(rb"/dev/hidraw[0-9]+", path)
            ):
                continue
            if not os.access(path, os.R_OK | os.W_OK):
                raise RadioError(
                    tr(
                        "No access to the receiver. Install the radio udev rule and reconnect it."
                    )
                )
            if record.get("usage_page") != 0xFF60 or record.get("usage") != 0x61:
                continue
            info = Path(os.fsdecode(path)).stat(follow_symlinks=False)
            if stat.S_ISCHR(info.st_mode):
                ports.add(Receiver(path, vendor, product, info.st_ino, info.st_rdev))
    if len(ports) > 1:
        raise RadioError(
            tr("Multiple receivers found. Leave only the S75 Pro receiver connected.")
        )
    return ports.pop() if ports else None


@contextmanager
def session(receiver: Receiver) -> Iterator[hid.device]:
    path = Path(os.environ.get("XDG_RUNTIME_DIR", Path.home())) / ".aula-studio-usb.lock"
    try:
        with path.open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if find_receiver() != receiver:
                raise RadioError(tr("Receiver changed. Check the connection and try again."))
            port = hid.device()
            port.open_path(receiver.path)
            try:
                if find_receiver() != receiver:
                    raise RadioError(
                        tr("Receiver changed. Check the connection and try again.")
                    )
                yield port
            finally:
                port.close()
    except BlockingIOError as exc:
        raise RadioError(tr("Keyboard busy. Try again in a moment.")) from exc
    except OSError as exc:
        raise RadioError(tr("Receiver disconnected. Check the 2.4 GHz connection.")) from exc


def report(header: bytes, data: bytes) -> bytes:
    if len(header) != 3 or len(data) > 28:
        raise ValueError("Receiver payload too long")
    body = header + data.ljust(28, b"\0")
    return body + bytes([sum(body) & 255])


def _packet(op: int, data: bytes, index: int = 0) -> bytes:
    return report(bytes((op, len(data), index)), data)


def music_packet(front: int, back: int, heights: Sequence[int], dimmer: int = 100) -> bytes:
    if (
        len(heights) != 15
        or any(type(c) is not int or c not in range(12) for c in (front, back))
        or any(type(h) is not int or h not in range(7) for h in heights)
        or type(dimmer) is not int
        or not 0 <= dimmer <= 100
    ):
        raise ValueError("Invalid column lighting")
    return report(bytes([11, 28, 0]), bytes([front, back, dimmer, *heights]))


def exchange(port: hid.device, packet: bytes, timeout: float = 0.8) -> bytes:
    if len(packet) != 32 or sum(packet[:31]) & 255 != packet[31]:
        raise ValueError("Malformed receiver report")
    if port.write(b"\0" + packet) != 33:
        raise RadioError(tr("Incomplete transfer to the receiver."))
    deadline = time.monotonic() + timeout
    for _ in range(12):
        wait_ms = int(1000 * (deadline - time.monotonic()))
        if wait_ms < 1:
            break
        reply = bytes(port.read(33, wait_ms))
        if not reply:
            break
        if len(reply) == 33 and reply[0] == 0:
            reply = reply[1:]
        if reply[:3] != packet[:3]:
            continue
        if len(reply) != 32 or sum(reply[:31]) & 255 != reply[31]:
            raise RadioError(tr("Invalid reply from the receiver."))
        return reply
    raise NoReply(
        tr("No reply. Switch to 2.4 GHz, tap Shift to wake the keyboard and retry.")
    )


def charge(port: hid.device) -> int:
    answer = exchange(port, _packet(0x20, b"\0"))
    if not 1 <= answer[3] <= 100:
        raise RadioError(tr("The keyboard did not report a battery level."))
    return answer[3]


def read_charge(receiver: Receiver) -> int:
    with session(receiver) as port:
        return charge(port)


def _version(port: hid.device) -> int:
    reply = exchange(port, _packet(2, b"\0"))
    model = b"\x40\x30\x00\x00" + VID.to_bytes(2, "little") + PID.to_bytes(2, "little")
    if reply[3:11] != model:
        raise RadioError(tr("Couldn’t verify the S75 Pro model."))
    return int.from_bytes(reply[11:13], "little")


def read_version(receiver: Receiver) -> int:
    with session(receiver) as port:
        return _version(port)


@contextmanager
def verified(receiver: Receiver) -> Iterator[tuple[hid.device, int]]:
    with session(receiver) as port:
        level = charge(port)
        _version(port)
        yield port, level


def _setting(op: int, block: bytes) -> bytes:
    return _packet(op, block[:14] + b"\xaa\x55")


def sync_clock(receiver: Receiver) -> str:
    with verified(receiver) as (port, _):
        now = datetime.now()
        exchange(port, _setting(0x0C, clock_packet(now)))
    return now.strftime("%H:%M")


def write_light(receiver: Receiver, upload: LightUpload) -> int:
    if (
        upload.case is not None
        or not upload.keys
        or (upload.keys[0] == 128) != bool(upload.pixels)
    ):
        raise ValueError("Expected one effect or a per-key layout")
    mode = _setting(5, upload.keys)
    colors = upload.pixels or b""
    blocks = [
        _packet(0x14, colors[start : start + 28], start // 28)
        for start in range(0, len(colors), 28)
    ]
    with verified(receiver) as (port, level):
        exchange(port, mode)
        for index, block in enumerate(blocks, 1):
            time.sleep(0.002)
            try:
                exchange(port, block)
            except (RadioError, OSError) as exc:
                raise RadioError(
                    tr(
                        "Color transfer interrupted at packet {index}/21. Wake the keyboard and send the layout again.",
                        index=index,
                    )
                ) from exc
        return level
