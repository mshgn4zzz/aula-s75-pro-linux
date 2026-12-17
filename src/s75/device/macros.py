import struct
from dataclasses import dataclass

from s75.device.bindings import LAYER_OPS, map_block, protected_layer
from s75.device.usb import Controller, UsbError
from s75.i18n import tr
from s75.layout import FN, KEYS, USAGES

EVENTS = {
    "Key down": 0xB0,
    "Key up": 0x30,
    "Mouse down": 0x90,
    "Mouse up": 0x10,
    "Delay": 0x50,
}
SLOTS = 100
TABLE_SIZE = SLOTS * 4
CAPACITY = 0xE00
REPORT = 64


def _validate_step(step) -> None:
    if not isinstance(step, (list, tuple)) or len(step) != 2:
        raise ValueError(tr("Invalid macro event."))
    kind, code = step
    if not isinstance(kind, str) or kind not in EVENTS or type(code) is not int:
        raise ValueError(tr("Invalid macro event."))
    if kind == "Delay":
        if not 10 <= code <= 65535:
            raise ValueError(tr("Set a delay of 10 to 65535 ms."))
        return
    device = kind.split()[0]
    if device == "Key" and code not in USAGES:
        raise ValueError(tr("Unsupported macro key."))
    if device == "Mouse" and code not in (1, 2, 3):
        raise ValueError(tr("Unsupported mouse button."))


def _event(step, held: set[tuple[str, int]]) -> bytes:
    kind, code = step
    if kind == "Delay":
        return struct.pack("<HBB", code, 0, EVENTS[kind])
    device, action = kind.split()
    token = (device, code)
    if action == "down":
        if token in held:
            raise ValueError(tr("Release each key before pressing it again."))
        held.add(token)
    elif token not in held:
        raise ValueError(tr("Add a press before the matching release."))
    else:
        held.remove(token)
    return bytes((0, 0, code, EVENTS[kind]))


def validate_project(macros: dict) -> None:
    if not isinstance(macros, dict) or any(
        type(slot) is not int or slot not in range(SLOTS) or not isinstance(steps, list)
        for slot, steps in macros.items()
    ):
        raise ValueError("Invalid macro library")
    for steps in macros.values():
        for step in steps:
            _validate_step(step)


def encode_macros(macros: dict) -> bytes:
    validate_project(macros)
    data = bytearray(b"\xff" * TABLE_SIZE)
    for slot, steps in sorted(macros.items()):
        if not steps:
            continue
        if len(data) + 8 + 4 * len(steps) > CAPACITY - REPORT:
            raise ValueError(tr("This project exceeds the keyboard’s macro memory."))
        struct.pack_into("<I", data, slot * 4, len(data))
        data.extend(struct.pack("<H6x", len(steps)))
        held: set[tuple[str, int]] = set()
        try:
            for step in steps:
                data.extend(_event(step, held))
            if held:
                raise ValueError(tr("Add a matching release for every press."))
        except ValueError as exc:
            raise ValueError(tr("Slot {slot} · {reason}", slot=slot + 1, reason=exc)) from exc
    data.extend(bytes(-len(data) % REPORT + REPORT))
    data[-2:] = b"\xaa\x55"
    return bytes(data)


def macro_mapping_block(mapping: dict) -> bytes:
    plain = {index: code for index, code in mapping.items() if type(code) is int}
    data = bytearray(map_block(plain))
    for index, binding in mapping.items():
        if type(binding) is int:
            continue
        if (
            type(index) is not int
            or index not in KEYS
            or index == FN
            or not isinstance(binding, dict)
            or binding.keys() != {"macro", "mode", "loops"}
        ):
            raise ValueError("Invalid macro key")
        slot, mode, loops = binding["macro"], binding["mode"], binding["loops"]
        if (
            any(type(v) is not int for v in (slot, mode, loops))
            or slot not in range(SLOTS)
            or mode not in range(5)
            or not 1 <= loops <= 255
        ):
            raise ValueError("Invalid macro binding")
        offset = index * 4
        data[offset : offset + 4] = bytes((6, slot, mode, loops))
    return bytes(data)


@dataclass(frozen=True, slots=True)
class MacroUpload:
    library: bytes
    layer: bytes | None
    fn: bool

    @classmethod
    def prepare(cls, library: dict, mapping: dict | None = None, fn: bool = False):
        data = encode_macros(library)
        layer = None
        if mapping is not None:
            layer = macro_mapping_block(mapping)
            if any(
                isinstance(v, dict) and not library.get(v["macro"]) for v in mapping.values()
            ):
                raise ValueError(tr("A key is bound to an empty slot."))
        return cls(data, layer, fn)

    def send(self) -> None:
        layer = protected_layer(self.layer, self.fn) if self.layer is not None else None
        with Controller() as controller:
            controller.write(0x15, self.library, apply=False)
            if layer is not None:
                try:
                    controller.write(LAYER_OPS[self.fn], layer)
                except (OSError, UsbError) as exc:
                    raise UsbError(
                        tr("Macros written. The keyboard did not confirm the layer update.")
                    ) from exc
