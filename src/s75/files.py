import json
import os
import stat
from pathlib import Path
from typing import Any

from PySide6.QtCore import QIODevice, QSaveFile, QStandardPaths

DATA = (
    Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.ConfigLocation))
    / "aula-studio"
)
MAX_BYTES = 1 << 20
Profile = dict[str, Any]


def read_bytes(path: Path) -> bytes:
    with open(
        path, "rb", opener=lambda name, flags: os.open(name, flags | os.O_NONBLOCK)
    ) as file:
        if not stat.S_ISREG(os.fstat(file.fileno()).st_mode):
            raise ValueError("Select a regular JSON file.")
        data = file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("The profile exceeds 1 MiB.")
    return data


def encode(obj: Profile) -> bytes:
    return json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8")


def write_bytes(path: Path, data: bytes) -> None:
    if len(data) > MAX_BYTES:
        raise ValueError("The profile exceeds 1 MiB.")
    path.parent.mkdir(parents=True, exist_ok=True)
    file = QSaveFile(str(path))
    if (
        not file.open(QIODevice.OpenModeFlag.WriteOnly)
        or file.write(data) != len(data)
        or not file.commit()
    ):
        raise OSError(file.errorString())


def write_json(path: Path | str, obj: Profile) -> None:
    write_bytes(Path(path), encode(obj))
