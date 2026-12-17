import time

from s75.device.bindings import BLOCK_BYTES, map_block
from s75.device.usb import Controller, UsbError, command
from s75.i18n import tr

BACKSPACE = 103
BATTERY_ACTION = b"\x03\xca\x02\x00"
EMPTY = bytes(4)
SLOT = slice(BACKSPACE * 4, BACKSPACE * 4 + 4)
BLANK_LAYERS = (bytes(BLOCK_BYTES), b"\xff" * BLOCK_BYTES)


def _invalid() -> UsbError:
    return UsbError(tr("Couldn’t verify the Fn layer. Reconnect USB and check the shortcut."))


def read_layer(controller: Controller) -> bytes:
    for delay in (0.035, 0.090):
        time.sleep(delay)
        controller.send(command(0x26, count=9))
        time.sleep(0.020)
        first = controller.receive()
        if first[:4] != b"\x04\x26\0\xff":
            break
    if first[:4] == b"\x04\x26\0\xff":
        raise _invalid()
    pages = [first]
    for _ in range(9):
        time.sleep(0.012)
        pages.append(controller.receive())
    end = controller.cmd(2, delay=0.025)
    if first == b"\x04\x26\0\x01" + bytes(4) + b"\x09" + bytes(55):
        block = b"".join(pages[1:])
        extra = bytes(64) if block == bytes(BLOCK_BYTES) else b"\xff" * 64
    else:
        block, extra = b"".join(pages[:9]), pages[9]
        if extra not in (bytes(64), b"\xff" * 64):
            raise _invalid()
    if len(block) != BLOCK_BYTES or int.from_bytes(end[4:8], "little") != sum(block) + sum(
        extra
    ):
        raise _invalid()
    if block not in BLANK_LAYERS and block[-2:] != b"\xaa\x55":
        raise _invalid()
    return block


def with_shortcut(data: bytes, enabled: bool) -> bytes:
    if data in BLANK_LAYERS:
        if not enabled:
            return data
        data = map_block({})
    if len(data) != BLOCK_BYTES or data[-2:] != b"\xaa\x55":
        raise _invalid()
    if data[SLOT] not in (BATTERY_ACTION, EMPTY):
        raise UsbError(tr("Fn + Backspace has another action. Its binding was kept."))
    updated = bytearray(data)
    updated[SLOT] = BATTERY_ACTION if enabled else EMPTY
    return bytes(updated)


def configure(enabled: bool) -> None:
    with Controller() as port:
        before = read_layer(port)
        data = with_shortcut(before, enabled)
        if before == data:
            return
        if before != read_layer(port):
            raise _invalid()
        end = port.write(0x27, data)
        time.sleep(0.15)
        if int.from_bytes(end[4:8], "little") != sum(data) or read_layer(port) != data:
            raise UsbError(
                tr("The keyboard did not confirm the new Fn layer. Check Fn + Backspace.")
            )
