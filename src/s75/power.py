import os
import select
import shutil
import subprocess
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager


def _release(process: subprocess.Popen[bytes]) -> None:
    try:
        process.communicate(timeout=1)
    except subprocess.TimeoutExpired:
        process.kill()
        process.communicate()


def _sleep_lock() -> ExitStack | None:
    inhibit = shutil.which("systemd-inhibit")
    cat = shutil.which("cat")
    if not inhibit or not cat:
        return None
    with ExitStack() as cleanup:
        try:
            process = subprocess.Popen(
                [
                    inhibit,
                    "--no-ask-password",
                    "--what=sleep",
                    "--mode=block",
                    "--who=S75 Studio",
                    "--why=Writing the S75 Pro display",
                    cat,
                ],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            )
            cleanup.callback(_release, process)
            if process.stdin is None or process.stdout is None:
                return None
            process.stdin.write(b"1")
            process.stdin.flush()
            ready, _, _ = select.select([process.stdout], [], [], 1.2)
            if ready and os.read(process.stdout.fileno(), 1) == b"1":
                return cleanup.pop_all()
        except OSError:
            return None
    return None


@contextmanager
def during_upload() -> Iterator[None]:
    lock = _sleep_lock()
    try:
        yield
    finally:
        if lock is not None:
            lock.close()
