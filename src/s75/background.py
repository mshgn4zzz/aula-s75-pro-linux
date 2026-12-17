import fcntl
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from s75.desktop import _argument, _xdg_root
from s75.device.gauge import KEY_ROWS
from s75.files import DATA, write_bytes, write_json
from s75.i18n import tr
from s75.rgb.rhythm import Motion
from s75.storage import read_json

SETTINGS = DATA / "background.json"
OWNER = "X-S75-Studio-Background=true"


@dataclass(frozen=True, slots=True)
class Options:
    shortcut: bool = False
    row: str = "function"
    profile: dict | None = None
    wireless: bool = False
    wave: bool = True

    @property
    def active(self) -> bool:
        return self.shortcut or self.profile is not None

    def validate(self) -> None:
        if (
            type(self.shortcut) is not bool
            or type(self.wireless) is not bool
            or type(self.wave) is not bool
            or not isinstance(self.row, str)
            or self.row not in KEY_ROWS
            or (self.profile is not None and not isinstance(self.profile, dict))
            or (self.wireless and self.profile is None)
        ):
            raise ValueError(tr("Invalid background settings."))
        if self.profile is not None:
            Motion(self.profile)


def load() -> Options:
    try:
        values = read_json(SETTINGS)
    except FileNotFoundError:
        return Options()
    if type(values.get("schema")) is not int or values.pop("schema") != 1:
        raise ValueError(tr("Invalid background settings."))
    try:
        result = Options(**values)
    except TypeError as exc:
        raise ValueError(tr("Invalid background settings.")) from exc
    result.validate()
    return result


def store(prefs: Options) -> None:
    prefs.validate()
    write_json(SETTINGS, {"schema": 1, **asdict(prefs)})


def stop_motion() -> None:
    options = load()
    if options.profile is not None:
        store(replace(options, profile=None, wireless=False))


def _entry() -> Path:
    return (
        _xdg_root("XDG_CONFIG_HOME", ".config")
        / "autostart"
        / "s75-studio-background.desktop"
    )


def start_at_login() -> bool:
    path = _entry()
    if path.is_symlink() or (
        path.exists()
        and (not path.is_file() or OWNER not in path.read_text(encoding="utf-8").splitlines())
    ):
        raise OSError(tr("The autostart file belongs to another program. It was left alone."))
    return path.exists()


def set_login(enabled: bool) -> None:
    exists = start_at_login()
    if not enabled:
        if exists:
            _entry().unlink()
        return
    data = f"""[Desktop Entry]
Type=Application
Name=S75 Studio Background
Name[ru]=S75 Studio в фоне
Exec={_argument(Path(sys.executable))} -m s75 --background
Terminal=false
{OWNER}
"""
    write_bytes(_entry(), data.encode("utf-8"))


@contextmanager
def _lock(name: str, *, shared: bool = False, timeout: float = 0.0) -> Iterator[bool]:
    path = _xdg_root("XDG_RUNTIME_DIR", ".cache") / f".s75-{name}.lock"
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    mode = fcntl.LOCK_SH if shared else fcntl.LOCK_EX
    deadline = time.monotonic() + timeout
    with path.open("a") as handle:
        while True:
            try:
                fcntl.flock(handle, mode | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    yield False
                    return
                time.sleep(0.010)
        yield True


@contextmanager
def singleton() -> Iterator[bool]:
    with _lock("background") as owned:
        yield owned


def running() -> bool:
    with singleton() as owned:
        return not owned


def ensure_running() -> None:
    if load().active and not running():
        subprocess.Popen(
            [sys.executable, "-m", "s75", "--background"],
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )


@contextmanager
def foreground() -> Iterator[None]:
    with (
        _lock("request", shared=True, timeout=0.25) as asked,
        _lock("stream", shared=True, timeout=2.0) as free,
    ):
        if not (asked and free):
            raise RuntimeError(tr("Keyboard busy. Try again in a moment."))
        yield


@contextmanager
def available() -> Iterator[Callable[[], bool]]:
    with _lock("stream") as owned:

        def keep() -> bool:
            if not owned:
                return False
            with _lock("request") as free:
                return free

        yield keep
