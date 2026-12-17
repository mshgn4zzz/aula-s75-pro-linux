import json
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QLockFile

from s75.files import DATA as DATA
from s75.files import Profile, encode, read_bytes, write_bytes
from s75.files import write_json as write_json
from s75.i18n import tr


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(tr("Duplicate field in this profile."))
        result[key] = value
    return result


def _invalid_constant(_value):
    raise ValueError(tr("Invalid number in this profile."))


def _parse(data: bytes) -> Profile:
    try:
        result = json.loads(
            data.decode("utf-8-sig"),
            object_pairs_hook=_unique,
            parse_constant=_invalid_constant,
        )
    except (RecursionError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(tr("Couldn’t read the JSON. Check your profile file.")) from exc
    if not isinstance(result, dict):
        raise ValueError(tr("Invalid profile format."))
    return result


def read_json(path: Path | str) -> Profile:
    return _parse(read_bytes(Path(path)))


class Draft:
    def __init__(self, path: Path, snapshot: Callable[[], Profile]):
        self.path = path
        self.snapshot = snapshot
        self._disk: bytes | None = None
        self._saved: bytes | None = None
        self._unsafe = False

    def _read(self) -> bytes | None:
        try:
            return read_bytes(self.path)
        except FileNotFoundError:
            return None

    def restore(self, apply: Callable[[Profile], None]) -> None:
        try:
            self._disk = self._read()
            if self._disk is not None:
                apply(_parse(self._disk))
        except (OSError, ValueError, TypeError, KeyError) as exc:
            self._unsafe = True
            raise ValueError(
                tr("Draft unavailable or damaged. Save your changes to a separate file.")
            ) from exc
        finally:
            self._saved = encode(self.snapshot())

    def save(self) -> None:
        data = encode(self.snapshot())
        if self._saved == data:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        guard = QLockFile(f"{self.path}.lock")
        if not guard.tryLock(0):
            raise OSError(tr("Draft busy. Save the profile to a separate file."))
        try:
            if self._unsafe or self._read() != self._disk:
                raise OSError(
                    tr(
                        "Draft changed in another window or damaged. Save the profile to a separate file."
                    )
                )
            write_bytes(self.path, data)
            self._saved = self._disk = data
        finally:
            guard.unlock()
