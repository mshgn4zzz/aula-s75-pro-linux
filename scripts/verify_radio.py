import argparse
import time

from s75.background import foreground
from s75.device import radio, usb
from s75.rgb.palette import GARLAND
from s75.rgb.presets import studio_profile
from s75.rgb.rhythm import Motion
from s75.rgb.streaming import Wireless


def main():
    parser = argparse.ArgumentParser(
        description="Read identity and charge through one paired S75 Pro receiver."
    )
    parser.add_argument(
        "--columns", action="store_true", help="send 100 temporary moving column frames"
    )
    args = parser.parse_args()
    with foreground():
        try:
            usb.find_port()
        except usb.UsbError:
            pass
        else:
            parser.error("Unplug USB and select 2.4 GHz on the keyboard.")
        peer = radio.find_receiver()
        if peer is None:
            parser.error("Connect the S75 Pro receiver.")
        with radio.verified(peer) as (port, level):
            print(f"S75 Pro identity matched, battery {level}%")
            if not args.columns:
                return
            profile = studio_profile(GARLAND, ((255, 0, 0), (0, 0, 255)))
            profile["brightness"] = 2
            wave = Motion(profile, wave=True)
            output = Wireless(port, level, wave, "function")
            started = time.monotonic()
            for index in range(100):
                output.show(index * output.interval, False)
                target = started + (index + 1) * output.interval
                time.sleep(max(0, target - time.monotonic()))
            print(f"100 column reports acknowledged in {time.monotonic() - started:.2f} s")


if __name__ == "__main__":
    main()
