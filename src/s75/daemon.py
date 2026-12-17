import logging
import signal
import time
from collections.abc import Callable, Iterator
from contextlib import ExitStack, closing, contextmanager
from threading import Event

from s75 import background
from s75.device import radio, usb
from s75.device.trigger import BatteryTrigger
from s75.rgb.rhythm import Motion
from s75.rgb.streaming import Wired, Wireless

LOG = logging.getLogger(__name__)


def connection() -> bytes | radio.Receiver | None:
    try:
        return usb.find_port()
    except usb.UsbError:
        return radio.find_receiver()


@contextmanager
def stream(
    receiver: radio.Receiver | None, motion: Motion | None, row: str
) -> Iterator[Wired | Wireless]:
    if receiver:
        with radio.verified(receiver) as (port, level):
            yield Wireless(port, level, motion, row)
    else:
        with usb.Controller() as port, Wired(port, motion, row) as wired:
            yield wired


def play(
    receiver: radio.Receiver | None,
    prefs: background.Options,
    button: BatteryTrigger,
    current: Callable[[], bool],
) -> None:
    motion = (
        Motion(prefs.profile, wave=prefs.wave)
        if prefs.profile and (not receiver or prefs.wireless)
        else None
    )
    started = time.monotonic()
    delay = 0.0 if motion else 0.45
    output = None
    with ExitStack() as session:
        while current():
            pressed = button.poll(delay)
            if not (pressed or motion):
                session.close()
                output = None
                delay = 0.45
                continue
            if output is None:
                keep = session.enter_context(background.available())
                if not keep():
                    return
                output = session.enter_context(stream(receiver, motion, prefs.row))
            if not keep():
                return
            now = time.monotonic()
            output.show(now - started, pressed)
            interval = (0.18 if receiver else 0.75) if pressed else output.interval
            delay = max(0.0, now + interval - time.monotonic())


def _revision() -> tuple[int, int] | None:
    try:
        data = background.SETTINGS.stat()
    except FileNotFoundError:
        return None
    return data.st_ino, data.st_mtime_ns


def _listen(stop: Event, prefs: background.Options, revision: tuple[int, int] | None) -> None:
    device = connection()
    if device is None:
        stop.wait(0.85)
        return
    peer = device if isinstance(device, radio.Receiver) else None
    if peer and not (prefs.shortcut or prefs.wireless):
        stop.wait(0.85)
        return
    check_device = time.monotonic() + 1.0

    def current() -> bool:
        nonlocal check_device
        if stop.is_set() or revision != _revision():
            return False
        if time.monotonic() >= check_device:
            check_device = time.monotonic() + 1.0
            return device == connection()
        return True

    with closing(BatteryTrigger()) as button:
        if prefs.shortcut:
            try:
                button.open(peer)
            except usb.UsbError:
                if not prefs.profile or (peer and not prefs.wireless):
                    raise
                LOG.warning("Shortcut unavailable. Continuing playback without it.")
        play(peer, prefs, button, current)


def _serve(stop: Event) -> int:
    backoff = 0.2
    while not stop.is_set():
        revision = _revision()
        prefs = background.load()
        if not prefs.active:
            break
        try:
            _listen(stop, prefs, revision)
        except (usb.UsbError, radio.RadioError, OSError) as exc:
            if backoff < 1:
                LOG.warning("Background connection interrupted: %s", exc)
            stop.wait(backoff)
            backoff = min(5.0, backoff * 2)
        else:
            backoff = 0.2
            stop.wait(0.05)
    return 0


def run() -> int:
    with background.singleton() as owned:
        if not owned:
            return 0
        stop = Event()
        saved = {
            sig: signal.signal(sig, lambda *_: stop.set())
            for sig in (signal.SIGINT, signal.SIGTERM)
        }
        try:
            return _serve(stop)
        except (OSError, ValueError) as exc:
            LOG.error("Background worker stopped: %s", exc)
            return 1
        finally:
            for sig, handler in saved.items():
                signal.signal(sig, handler)
