import argparse
import os
import sys

from s75 import __version__


def diagnose() -> int:
    from s75.device.usb import PID, VID, UsbError, find_port

    print(f"S75 Studio {__version__}  ·  AULA S75 Pro  ·  {VID:04x}:{PID:04x}")
    result = 0
    for interface, label in ((3, "Control"), (2, "Display")):
        try:
            path = find_port(interface)
            print(f"{label}  {os.fsdecode(path)}  OK")
        except (UsbError, OSError) as exc:
            print(f"{label}  {exc}")
            result = 1
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="s75-studio", description="Configure an AULA S75 Pro keyboard over USB."
    )
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--version", action="version", version=f"S75 Studio {__version__}")
    actions.add_argument(
        "--diagnose",
        action="store_true",
        help="check USB discovery and permissions without opening a device",
    )
    actions.add_argument(
        "--install-launcher",
        action="store_true",
        help="add S75 Studio to your desktop's application menu",
    )
    actions.add_argument(
        "--udev-rule",
        choices=("usb", "reactive"),
        help="print a Linux udev rule without installing it",
    )
    parser.add_argument(
        "--language", choices=("en", "ru"), help="override language for this run"
    )
    parser.add_argument(
        "--theme", choices=("system", "light", "dark"), help="override theme for this run"
    )
    args = parser.parse_args(argv)
    if args.language:
        os.environ["S75_LANGUAGE"] = args.language
    if args.theme:
        os.environ["S75_THEME"] = args.theme
    if args.diagnose:
        return diagnose()

    from s75.desktop import configure_logging, install_launcher, udev_rule

    try:
        if args.install_launcher:
            print(install_launcher())
            return 0
        if args.udev_rule:
            print(udev_rule(args.udev_rule), end="")
            return 0
    except (OSError, ValueError) as exc:
        parser.error(str(exc))

    from s75.app import Window, create_app

    configure_logging()
    app = create_app()
    window = Window()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
