import time
from dataclasses import dataclass

from s75.device.bindings import BLOCK_BYTES, static_packets
from s75.device.usb import Controller, UsbError, lighting, valid_light_block
from s75.i18n import tr
from s75.layout import Frame
from s75.rgb.profiles import rgb, validate


@dataclass(frozen=True, slots=True)
class LightUpload:
    keys: bytes | None = None
    pixels: bytes | None = None
    case: int | None = None

    def __post_init__(self):
        if self.keys is None and self.case is None:
            raise ValueError("Choose a lighting zone.")
        if self.keys is not None and not valid_light_block(self.keys):
            raise ValueError("Invalid lighting preset.")
        if self.case is not None and (
            type(self.case) is not int or self.case not in range(32, 37)
        ):
            raise ValueError("Invalid case mode.")
        if self.pixels is not None and (
            self.case is not None
            or not self.keys
            or self.keys[0] != 128
            or len(self.pixels) != BLOCK_BYTES
            or not self.pixels.endswith(b"\xaa\x55")
        ):
            raise ValueError("Invalid per-key lighting data.")

    @classmethod
    def preset(cls, profile: dict, *, include_case: bool = False):
        values = validate(profile)
        if values["schema"] != 1:
            raise ValueError("Custom animations require live USB playback.")
        packet = lighting(
            values["mode"],
            rgb(values["color"]),
            values["rainbow"] or values["mode"] in (6, 8),
            values["brightness"],
            values["speed"],
            values["direction"],
        )
        return cls(keys=packet, case=values["bar"] if include_case else None)

    @classmethod
    def static(cls, colors: Frame, brightness: int):
        return cls(*static_packets(colors, brightness))

    def send(self) -> Frame | None:
        with Controller() as controller:
            if self.case is not None:
                controller.set_case(self.case, keys=self.keys)
            elif self.keys is not None:
                controller.write(0x13, self.keys)
                if self.pixels is not None:
                    try:
                        controller.write(0x23, self.pixels)
                    except (OSError, UsbError) as exc:
                        raise UsbError(
                            tr(
                                "The mode changed, but the keyboard did not confirm the new colors."
                            )
                        ) from exc
            time.sleep(0.16)
            try:
                return controller.colors()
            except (OSError, UsbError):
                return None
