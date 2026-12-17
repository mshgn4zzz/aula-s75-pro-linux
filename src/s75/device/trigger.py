import ctypes
import fcntl
import os
import select
import struct
from collections.abc import Iterator
from pathlib import Path

from s75.device import radio, usb
from s75.device.reactive import _mask
from s75.i18n import tr

EVENT = struct.Struct("@llHHi")
SHORTCUT_KEY = 0x263
EV_KEY = 1
EVIOCGMASK = 0x80104592


def only_shortcut(fd: int) -> None:
    for event_type, bits, size in ((0, 1 << EV_KEY, 8), (EV_KEY, 1 << SHORTCUT_KEY, 96)):
        _mask(fd, event_type, bits, size)
        buf = ctypes.create_string_buffer(size)
        query = struct.pack("=IIQ", event_type, size, ctypes.addressof(buf))
        fcntl.ioctl(fd, EVIOCGMASK, query)
        if int.from_bytes(buf.raw, "little") != bits:
            raise OSError("Key filter unavailable")


def endpoints(receiver: radio.Receiver | None) -> Iterator[tuple[Path, int]]:
    if receiver:
        if radio.find_receiver() != receiver:
            raise radio.RadioError(
                tr("Receiver changed. Check the connection and try again.")
            )
        path = receiver.path
        expected = (receiver.vendor, receiver.product)
        interfaces = "*:1.2"
        names = {"2.4G Dongle", "2.4G Dongle Keyboard"}
    else:
        path = usb.find_port()
        expected = (usb.VID, usb.PID)
        interfaces = "*:1.1"
        names = {"SONiX AULA-S75Pro Consumer Control"}
    root = (
        (Path("/sys/class/hidraw") / Path(os.fsdecode(path)).name / "device")
        .resolve(strict=True)
        .parents[1]
    )
    ids = tuple(
        int((root / key).read_text().strip(), 16) for key in ("idVendor", "idProduct")
    )
    product = (root / "product").read_text().strip()
    if ids != expected or not (
        product == "2.4G Dongle" if receiver else usb.supported_model(product)
    ):
        raise usb.UsbError(tr("Couldn’t verify the S75 Pro model."))
    for node in root.glob(f"{interfaces}/*/input/input*/event*"):
        if (node.parent / "name").read_text().strip() not in names:
            continue
        words = (node.parent / "capabilities/key").read_text().split()
        keys = sum(
            int(word, 16) << (struct.calcsize("@L") * 8 * n)
            for n, word in enumerate(reversed(words))
        )
        if keys & (1 << SHORTCUT_KEY):
            major, minor = (node / "dev").read_text().split(":")
            yield Path("/dev/input") / node.name, os.makedev(int(major), int(minor))


class BatteryTrigger:
    def __init__(self) -> None:
        self._fds: list[int] = []
        self._held: set[int] = set()

    @property
    def pressed(self) -> bool:
        return bool(self._held)

    def open(self, receiver: radio.Receiver | None) -> None:
        self.close()
        try:
            for path, number in endpoints(receiver):
                fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC | os.O_NOFOLLOW)
                self._fds.append(fd)
                if os.fstat(fd).st_rdev != number:
                    raise OSError("Input device changed")
                only_shortcut(fd)
            if not self._fds:
                raise OSError("Missing shortcut input endpoint")
        except Exception as exc:
            self.close()
            if isinstance(exc, OSError):
                raise usb.UsbError(
                    tr("Cannot listen for Fn + Backspace. Check the shortcut input rule.")
                ) from exc
            raise

    def close(self) -> None:
        self._held.clear()
        for fd in self._fds:
            os.close(fd)
        self._fds.clear()

    def accept(self, fd: int, data: bytes) -> None:
        for _, _, kind, code, value in EVENT.iter_unpack(data):
            if kind == 0 and code == 3:
                self._held.discard(fd)
            if kind == EV_KEY and code == SHORTCUT_KEY:
                if value == 1:
                    self._held.add(fd)
                elif value == 0:
                    self._held.discard(fd)

    def poll(self, timeout: float = 0.0) -> bool:
        ready, _, _ = select.select(self._fds, [], [], timeout)
        for fd in ready:
            try:
                data = os.read(fd, 32 * EVENT.size)
            except BlockingIOError:
                continue
            if not data:
                raise OSError("Input device disconnected")
            self.accept(fd, data)
        return self.pressed
