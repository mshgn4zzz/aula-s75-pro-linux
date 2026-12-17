import ctypes
import fcntl
import os
import struct
from pathlib import Path

from s75.device.usb import UsbError, find_port, supported_model
from s75.i18n import tr
from s75.layout import ROWS

_CODES = [
    [1, *range(59, 69), 87, 88, 111],
    [41, *range(2, 15), 102],
    [*range(15, 28), 43, 107],
    [58, *range(30, 41), 28],
    [42, *range(44, 55), 103],
    [29, 125, 56, 57, 100, None, 97, 105, 108, 106],
]
CODES = {
    i: code
    for row, codes in zip(ROWS, _CODES, strict=True)
    for (_, _, i), code in zip(row, codes, strict=True)
    if code is not None
}
_EVENT = struct.Struct("@llHHi")
_EV_KEY = 1
_EVIOCSMASK = 0x40104593


def _mask(fd, event_type, bits, size):
    buf = ctypes.create_string_buffer(bits.to_bytes(size, "little"), size)
    msg = struct.pack("=IIQ", event_type, size, ctypes.addressof(buf))
    fcntl.ioctl(fd, _EVIOCSMASK, msg)


def _endpoints():
    port = Path(os.fsdecode(find_port())).name
    root = (Path("/sys/class/hidraw") / port / "device").resolve(strict=True).parents[1]
    if (
        (root / "idVendor").read_text().strip().lower() != "0c45"
        or (root / "idProduct").read_text().strip().lower() != "800a"
        or not supported_model((root / "product").read_text().strip())
    ):
        raise UsbError(tr("Couldn’t verify the S75 Pro model."))
    for node in root.glob("*:1.[01]/*/input/input*/event*"):
        if (node.parent / "name").read_text().strip() not in (
            "SONiX AULA-S75Pro",
            "SONiX AULA-S75Pro Keyboard",
        ):
            continue

        bits = int("".join((node.parent / "capabilities/key").read_text().split()), 16)
        if bits & 2 and bits & (1 << 30):
            major, minor = (node / "dev").read_text().split(":")
            yield Path("/dev/input") / node.name, os.makedev(int(major), int(minor))


class KeyPulses:
    def __init__(self):
        self._fds = []
        self._codes = {}
        self._hits = {}

    def _open(self):
        fds = []
        try:
            bits = sum(1 << code for code in self._codes)
            for path, number in _endpoints():
                fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW | os.O_CLOEXEC)
                fds.append(fd)
                if os.fstat(fd).st_rdev != number:
                    raise UsbError(tr("S75 Pro reconnected. Start playback again."))
                _mask(fd, 0, 1 << _EV_KEY, 8)
                _mask(fd, _EV_KEY, bits, 96)
            if not fds:
                raise UsbError(tr("No S75 Pro input device found. Check the USB connection."))
            return fds
        except Exception as exc:
            for fd in fds:
                os.close(fd)
            if isinstance(exc, OSError):
                raise UsbError(
                    tr(
                        "Can’t read key presses. Choose a non-reactive effect or check input permissions."
                    )
                ) from exc
            raise

    def configure(self, keys):
        codes = {CODES[i]: i for i in keys}
        if codes == self._codes:
            return
        self.close()
        if codes:
            self._codes = codes
            try:
                self._fds = self._open()
            except (OSError, UsbError):
                self._codes.clear()
                raise

    def accept(self, data, now):
        for _, _, kind, code, value in _EVENT.iter_unpack(data):
            if kind == _EV_KEY and value == 1 and code in self._codes:
                self._hits[self._codes[code]] = now

    def poll(self, now):
        self._hits = {i: at for i, at in self._hits.items() if now - at <= 2.2}
        for fd in self._fds:
            try:
                data = os.read(fd, 256 * _EVENT.size)
            except BlockingIOError:
                continue
            if not data:
                raise UsbError(tr("S75 Pro disconnected. Playback stopped."))
            self.accept(data, now)
        return self._hits

    def close(self):
        for fd in self._fds:
            os.close(fd)
        self._fds.clear()
        self._hits.clear()
        self._codes.clear()
