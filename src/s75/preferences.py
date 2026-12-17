import json
import os
from pathlib import Path

from s75.files import DATA, read_bytes, write_json

LANGUAGES = {"en": "English", "ru": "Русский"}
THEMES = ("system", "light", "dark")
PATH = DATA / "preferences.json"


def preferences(path: Path = PATH) -> dict[str, str]:
    try:
        values = json.loads(read_bytes(path))
        if not isinstance(values, dict):
            return {}
    except (OSError, ValueError, RecursionError):
        return {}
    return {
        key: values[key]
        for key, choices in (("language", LANGUAGES), ("theme", THEMES))
        if isinstance(values.get(key), str) and values[key] in choices
    }


def remember(**values: str) -> None:
    write_json(PATH, preferences() | values)


def default_language() -> str:
    language = os.environ.get("S75_LANGUAGE") or preferences().get("language")
    if language in LANGUAGES:
        return language
    if (
        (DATA / "lights.json").is_file()
        and (DATA / "studio.log").is_file()
        and not PATH.exists()
    ):
        return "ru"
    for name in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        value = os.environ.get(name)
        if value:
            return (
                "ru"
                if value.lower().split(":")[0].split("_")[0].split(".")[0] == "ru"
                else "en"
            )
    return "en"


def default_theme() -> str:
    choice = os.environ.get("S75_THEME") or preferences().get("theme")
    return choice if choice in THEMES else "system"


LANGUAGE = default_language()
