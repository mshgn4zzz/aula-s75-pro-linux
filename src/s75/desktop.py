import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from s75.files import write_bytes

ROOT = Path(__file__).resolve().parent


def _xdg_root(name: str, fallback: str) -> Path:
    value = Path(os.environ.get(name, ""))
    return value if value.is_absolute() else Path.home() / fallback


def _escape(text: str) -> str:
    if any(ord(c) < 32 for c in text):
        raise ValueError("Desktop entry paths cannot contain control characters.")
    return text.replace("\\", "\\\\")


def _argument(path: Path) -> str:
    text = os.fspath(path)
    if not path.is_absolute() or "=" in text:
        raise ValueError("Use an absolute Python path without '='.")
    quoted = "".join("\\" + c if c in '"$' + chr(96) + "\\" else c for c in text)
    return '"' + _escape(quoted).replace("%", "%%") + '"'


def launcher(python: Path, icon: Path) -> str:
    return f"""[Desktop Entry]
Type=Application
Name=S75 Studio
GenericName=AULA S75 Pro keyboard settings
GenericName[ru]=Настройка клавиатуры AULA S75 Pro
Exec={_argument(python)} -m s75
Icon={_escape(str(icon))}
Terminal=false
Categories=Settings;HardwareSettings;
Keywords=AULA;S75;Pro;RGB;keyboard;TFT;
Keywords[ru]=AULA;S75;Pro;RGB;клавиатура;подсветка;экран;
StartupWMClass=s75-studio
"""


def install_launcher() -> Path:
    directory = _xdg_root("XDG_DATA_HOME", ".local/share") / "applications"
    target = directory / "s75-studio.desktop"
    data = launcher(Path(sys.executable), ROOT / "assets" / "studio.svg")
    write_bytes(target, data.encode("utf-8"))
    return target


def configure_logging() -> None:
    directory = _xdg_root("XDG_STATE_HOME", ".local/state") / "s75-studio"
    handler: logging.Handler
    try:
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        handler = RotatingFileHandler(
            directory / "studio.log", maxBytes=200_000, backupCount=1, encoding="utf-8"
        )
    except OSError:
        handler = logging.StreamHandler()
    logging.basicConfig(
        level=logging.WARNING,
        handlers=[handler],
        format="%(asctime)s %(levelname)s %(message)s",
    )


def udev_rule(kind: str) -> str:
    names = {
        "usb": "70-aula-s75pro.rules",
        "reactive": "70-aula-s75pro-reactive.rules",
        "radio": "70-aula-s75pro-radio.rules",
        "shortcut": "70-aula-s75pro-shortcut.rules",
    }
    return (ROOT / "udev" / names[kind]).read_text(encoding="utf-8")
